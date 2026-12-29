"""Real database regression for W2 photo confirmation; isolated test DB only."""
import os,secrets
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from backend.kernel.db import database_url, transaction
from backend.main import create_app

pytestmark=pytest.mark.skipif(os.getenv("FRESHCHEF_PG_TEST")!="1",reason="須明確啟用 PostgreSQL 獨立驗收")

def test_photo_intake_persistence_atomicity_and_member_isolation(monkeypatch):
    url=database_url()
    assert (url.host,url.port,url.database,url.username)==("127.0.0.1",5434,"freshchef_test","freshchef_test")
    monkeypatch.setenv("JWT_SECRET_KEY",secrets.token_hex(32))
    tag=secrets.token_hex(8); pw=secrets.token_urlsafe(20)
    emails=[f"photo-{tag}-{i}@example.invalid" for i in range(2)]
    client=TestClient(create_app())
    def call(method,path,status=200,data=None,token=None):
        r=client.request(method,"/api/v1"+path,json=data,headers={"Authorization":"Bearer "+token} if token else {})
        assert r.status_code==status,(method,path,r.status_code,r.text)
        return r.json().get("data")
    try:
        users=[]
        for email in emails:
            call("POST","/auth/register",201,{"email":email,"password":pw,"display_name":"照片驗收"})
            users.append(call("POST","/auth/login",data={"email":email,"password":pw})["access_token"])
        user,other=users
        candidates=[{"name":"雞蛋","purchase_date":"2026-12-22","storage":None},
                    {"name":"高麗菜","purchase_date":"2026-12-22","storage":"refrigerated","shelf_life":"5 天"}]
        assert call("GET","/ingredients",token=user)==[]
        # The second item references an invalid category; the first must also roll back.
        call("POST","/ingredients/photo-intake",400,{"items":[candidates[0],{**candidates[1],"category_ids":[2**62]}]},user)
        assert call("GET","/ingredients",token=user)==[]
        rows=call("POST","/ingredients/photo-intake",201,{"items":candidates},user)
        assert len(rows)==2 and all(x["review_pending"] for x in rows)
        assert rows[0]["expiry_date"] is None and rows[0]["storage"] is None
        assert rows[1]["shelf_life"]=="5 天" and rows[1]["expiry_source"]=="estimated"
        ident=rows[0]["id"]
        assert call("GET","/ingredients",token=other)==[]
        call("GET",f"/ingredients/{ident}",404,token=other)
        call("PATCH",f"/ingredients/{ident}",404,{"review_pending":False},other)
        assert call("GET",f"/ingredients/{ident}",token=user)["review_pending"] is True
        changed=call("PATCH",f"/ingredients/{ident}",data={"name":"已核對雞蛋","review_pending":False},token=user)
        assert changed["name"]=="已核對雞蛋" and changed["review_pending"] is False
        assert call("GET",f"/ingredients/{ident}",token=user)["review_pending"] is False
        manual=call("POST","/ingredients",201,{"name":"手動食材","storage":"refrigerated"},user)
        assert manual["review_pending"] is False
    finally:
        with transaction() as s:
            for email in emails:
                uid=s.scalar(text("SELECT id FROM users WHERE email=:email"),{"email":email})
                if uid is None: continue
                for stmt in ("DELETE FROM ingredient_categories WHERE ingredient_id IN (SELECT id FROM ingredients WHERE user_id=:uid)",
                             "DELETE FROM ingredients WHERE user_id=:uid",
                             "DELETE FROM user_sessions WHERE user_id=:uid",
                             "DELETE FROM family_settings WHERE user_id=:uid",
                             "DELETE FROM users WHERE id=:uid"):
                    s.execute(text(stmt),{"uid":uid})
