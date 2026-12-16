"""W1：GET /ingredients/waste-summary 在真的 PostgreSQL 上的行為（隔離 5434，測完清掉自己的資料）。"""
import os,secrets
from datetime import timedelta
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from backend.main import create_app
from backend.db import transaction,database_url
from backend.inventory_rules import today_tw

pytestmark=pytest.mark.skipif(os.getenv("FRESHCHEF_PG_TEST")!="1",reason="須明確啟用 PostgreSQL 獨立驗收")

def test_waste_summary(monkeypatch):
    url=database_url()
    assert (url.host,url.port,url.database,url.username)==("127.0.0.1",5434,"freshchef_test","freshchef_test")
    monkeypatch.setenv("JWT_SECRET_KEY",secrets.token_hex(32))
    tag=secrets.token_hex(8);pw=secrets.token_urlsafe(18)
    emails=[f"waste-{i}-{tag}@example.invalid" for i in range(2)]
    client=TestClient(create_app())
    def call(method,path,status=200,data=None,token=None):
        r=client.request(method,"/api/v1"+path,json=data,headers={"Authorization":"Bearer "+token} if token else {})
        assert r.status_code==status,(method,path,r.status_code,r.text)
        return r.json().get("data")
    try:
        tokens=[]
        for email in emails:
            call("POST","/auth/register",201,{"email":email,"password":pw,"display_name":"驗收"})
            tokens.append(call("POST","/auth/login",data={"email":email,"password":pw})["access_token"])
        u,v=tokens
        today=today_tw()
        def add(name,offset):
            body={"name":name,"storage":"refrigerated","expiry_date":(today+timedelta(days=offset)).isoformat()}
            return call("POST","/ingredients",201,body,u)["id"]
        late=add("牛奶",-2)       # 過期兩天才標示用完 → 可能浪費
        fine=add("雞蛋",5)        # 沒過期就用完 → 正常
        gone=add("豆腐",-1)       # 過期後刪除 → 可能浪費
        add("番茄",-3)            # 已過期但還沒處理 → still_expired
        for iid in (late,fine):
            call("POST",f"/ingredients/{iid}/consume",data={"stock_status":"depleted"},token=u)
        call("DELETE",f"/ingredients/{gone}",token=u)
        # 回歸：雞蛋在到期前（3 天前）就用完，到期後才刪除已用完紀錄 → 結束日以用完日為準，不算浪費。
        with transaction() as s:
            s.execute(text("UPDATE ingredient_usage_logs SET created_at=now()-interval '3 days' WHERE ingredient_id=:id"),{"id":fine})
            s.execute(text("UPDATE ingredients SET expiry_date=:d WHERE id=:id"),{"id":fine,"d":today-timedelta(days=1)})
        call("DELETE",f"/ingredients/{fine}",token=u)

        r=call("GET","/ingredients/waste-summary",token=u)
        assert (r["days"],r["total_ended"],r["wasted"],r["still_expired"])==(30,3,2,1)
        assert r["waste_rate"]==round(2/3,3)
        assert {x["name"] for x in r["top_wasted"]}=={"牛奶","豆腐"}
        # 資料隔離：另一位會員看不到別人的浪費紀錄
        assert call("GET","/ingredients/waste-summary",token=v)["total_ended"]==0
        # 參數檢查：days 只接受 7～365；本專案把格式錯誤統一回 400 VALIDATION_ERROR
        call("GET","/ingredients/waste-summary?days=3",400,token=u)
        call("GET","/ingredients/waste-summary",401)
    finally:
        with transaction() as s:
            for email in emails:
                uid=s.scalar(text("SELECT id FROM users WHERE email=:email"),{"email":email})
                if uid is None: continue
                for stmt in (
                    "DELETE FROM ingredient_usage_logs WHERE user_id=:uid",
                    "DELETE FROM ingredient_categories WHERE ingredient_id IN (SELECT id FROM ingredients WHERE user_id=:uid)",
                    "DELETE FROM notifications WHERE user_id=:uid",
                    "DELETE FROM ingredients WHERE user_id=:uid",
                    "DELETE FROM user_sessions WHERE user_id=:uid",
                    "DELETE FROM family_settings WHERE user_id=:uid",
                    "DELETE FROM users WHERE id=:uid"):
                    s.execute(text(stmt),{"uid":uid})
