"""實際 PostgreSQL 整批替換、稽核原子性與並行驗收。僅限獨立測試 DB、不可平行跑 pytest。"""
import os,json,secrets
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from datetime import datetime,timezone
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select,insert,delete,text
from werkzeug.security import generate_password_hash
from backend.main import create_app
from backend.kernel.db import database_url, engine, transaction
from backend.models import Admin,AdminLog,PriceComparison
from backend.pricing.domain.admin_rules import fingerprint
from backend.pricing.interface import router as prices

pytestmark=pytest.mark.skipif(os.getenv("FRESHCHEF_PG_TEST")!="1",reason="須明確啟用獨立 PostgreSQL 驗收")

def test_admin_prices_workflow(monkeypatch):
    url=database_url()
    assert (url.host,url.port,url.database,url.username)==("127.0.0.1",5434,"freshchef_test","freshchef_test")
    assert engine().url==url
    monkeypatch.setenv("JWT_SECRET_KEY",secrets.token_hex(32))
    tag=secrets.token_hex(8);pw=secrets.token_urlsafe(20)
    names=[f"price-{i}-{tag}" for i in range(2)]
    email=f"price-{tag}@example.invalid"
    source=f"https://example.invalid/test-price/{tag}"
    path="/admin/price-offers"
    original=None
    client=TestClient(create_app(),raise_server_exceptions=False)
    table=PriceComparison.__table__
    base={"store":"全聯","product_name":"測試蛋-"+tag,"price":12.34,"currency":"TWD",
          "package_quantity":2.0,"unit":"顆","source_type":"demo","source_url":None,
          "observed_at":None,"availability":"unknown"}
    def call(method,p,status=200,data=None,token=None,c=client):
        r=c.request(method,"/api/v1"+p,json=data,headers={"Authorization":"Bearer "+token} if token else {})
        assert r.status_code==status,(method,p,r.status_code,r.text)
        assert r.json()["success"]==(status<400)
        return r.json().get("data")
    def demo(rows):return [r for r in rows if r["source_type"]=="demo"]
    def verified(rows):return [r for r in rows if r["source_type"]=="verified"]
    def snapshot_verified():
        with transaction() as s:
            return [dict(r) for r in s.execute(select(table).where(table.c.source_type=="verified").order_by(table.c.id)).mappings()]
    def logs(action):
        with transaction() as s:
            q=select(AdminLog.detail).where(AdminLog.actor.in_(names),AdminLog.action==action,AdminLog.result=="success").order_by(AdminLog.id)
            return [json.loads(d) if d else {} for d in s.scalars(q)]
    action="replace_demo_price_offers"
    try:
        with transaction() as s:
            s.execute(text("LOCK TABLE price_comparisons IN SHARE ROW EXCLUSIVE MODE"))
            original=[dict(r) for r in s.execute(select(table).where(table.c.source_type=="demo")).mappings()]
            s.add_all([Admin(username=n,password_hash=generate_password_hash(pw)) for n in names])
            s.add(PriceComparison(**{**base,"source_type":"verified","source_url":source,"observed_at":datetime.now(timezone.utc)}))
        call("POST","/auth/register",201,{"email":email,"password":pw,"display_name":"驗收"})
        u=call("POST","/auth/login",data={"email":email,"password":pw})["access_token"]
        a,b=[call("POST","/admin/login",data={"username":n,"password":pw})["access_token"] for n in names]
        for tok,status in [(None,401),(u,403)]:
            call("GET",path,status,token=tok)
            call("PUT",path,status,{"offers":[base]},tok)
        before=call("GET",path,token=a)
        vs=snapshot_verified()
        assert before==call("GET","/shopping/prices")
        assert any(r["source_url"]==source for r in verified(before))
        assert logs("list_price_offers")
        for body in ({"offers":[base,base]},{"offers":[{**base,"source_type":"verified"}]},
                     {"offers":[{k:v for k,v in base.items() if k!="source_url"}]},
                     {"offers":[{**base,"price":1.001}]},
                     {"offers":[{**base,"product_name":f"{tag}-{i}"} for i in range(501)]}):
            call("PUT",path,400,body,a)
        assert call("GET",path,token=a)==before
        assert logs(action)==[]
        sent=[base,{**base,"product_name":"測試米-"+tag,"unit":"袋"}]
        saved=call("PUT",path,data={"offers":sent},token=a)
        assert fingerprint(saved)==fingerprint(sent)
        actual=call("GET","/shopping/prices")
        assert demo(actual)==saved and verified(actual)==verified(before)
        assert snapshot_verified()==vs
        assert logs(action)==[{"before_count":len(demo(before)),"after_count":2,
            "before_sha256":fingerprint(demo(before)),"after_sha256":fingerprint(saved)}]
        # 在 DELETE 與 INSERT flush 之後故意讓稽核失敗，整批交易應回滾。
        real_audit=prices.audit
        def broken(s,*args,**kwargs):
            if args[2]==action:raise RuntimeError("test rollback after flush")
            return real_audit(s,*args,**kwargs)
        with monkeypatch.context() as m:
            m.setattr(prices,"audit",broken)
            call("PUT",path,500,{"offers":[]},a)
        assert call("GET",path,token=a)==actual
        assert snapshot_verified()==vs and len(logs(action))==1
        assert call("PUT",path,data={"offers":[]},token=a)==[]
        assert call("GET","/shopping/prices")==verified(before)
        # 不同管理員同時從空清單開始，最後只可能有一份完整替換。
        barrier=Barrier(2)
        packs=[[{**base,"product_name":"甲-"+tag}],[{**base,"product_name":"乙-"+tag},{**base,"product_name":"丙-"+tag}]]
        def worker(pair):
            tok,rows=pair
            with TestClient(create_app(),raise_server_exceptions=False) as cc:
                barrier.wait(timeout=10)
                return call("PUT",path,data={"offers":rows},token=tok,c=cc)
        with ThreadPoolExecutor(max_workers=2) as ex:
            results=list(ex.map(worker,zip((a,b),packs)))
        assert [fingerprint(r) for r in results]==[fingerprint(r) for r in packs]
        final=demo(call("GET",path,token=a))
        assert fingerprint(final) in [fingerprint(p) for p in packs]
        audit_rows=logs(action)
        assert len(audit_rows)==4
        assert audit_rows[2]["before_sha256"]==fingerprint([])
        assert audit_rows[3]["before_sha256"]==audit_rows[2]["after_sha256"]
        assert audit_rows[3]["after_sha256"]==fingerprint(final)
        assert snapshot_verified()==vs
    finally:
        # 還原原有測試展示價完整列（含 ID），序號不回捲；絕不操作真實開發 DB。
        with transaction() as s:
            if original is not None:
                s.execute(text("LOCK TABLE price_comparisons IN SHARE ROW EXCLUSIVE MODE"))
                s.execute(delete(table).where(table.c.source_type=="demo"))
                if original:s.execute(insert(table),original)
            s.execute(delete(table).where(table.c.source_type=="verified",table.c.source_url==source))
            for name in names:
                aid=s.scalar(text("SELECT id FROM admins WHERE username=:n"),{"n":name})
                s.execute(text("DELETE FROM admin_logs WHERE actor=:n"),{"n":name})
                if aid is not None:
                    s.execute(text("DELETE FROM admin_sessions WHERE admin_id=:id"),{"id":aid})
                    s.execute(text("DELETE FROM admins WHERE id=:id"),{"id":aid})
            uid=s.scalar(text("SELECT id FROM users WHERE email=:e"),{"e":email})
            if uid is not None:
                for t in ("user_sessions","family_settings"):
                    s.execute(text(f"DELETE FROM {t} WHERE user_id=:id"),{"id":uid})
                s.execute(text("DELETE FROM users WHERE id=:id"),{"id":uid})
        client.close()
