"""真正 PostgreSQL 採買驗收：只允許隔離測試資料庫，不呼叫外部 AI。"""
import os,secrets

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from backend.main import create_app
from backend.kernel.db import database_url, transaction
from backend.pricing.infrastructure import live_markets as shopping_live

pytestmark=pytest.mark.skipif(os.getenv("FRESHCHEF_PG_TEST")!="1",reason="須明確啟用獨立 PostgreSQL 驗收")

def test_m7_workflow(monkeypatch):
    url=database_url()
    assert (url.host,url.port,url.database,url.username)==("127.0.0.1",5434,"freshchef_test","freshchef_test")
    monkeypatch.setenv("JWT_SECRET_KEY",secrets.token_hex(32))
    tag=secrets.token_hex(8);pw=secrets.token_urlsafe(18)
    emails=[f"shop-{i}-{tag}@example.invalid" for i in range(2)]
    client=TestClient(create_app())
    def call(method,path,status=200,data=None,token=None):
        r=client.request(method,"/api/v1"+path,json=data,headers={"Authorization":"Bearer "+token} if token else {})
        assert r.status_code==status,(method,path,r.status_code,r.text)
        assert r.json()["success"]==(status<400)
        return r.json().get("data")
    monkeypatch.setattr(shopping_live,"fetch",lambda store,name:[])
    path="/shopping/items"
    try:
        tokens=[]
        for email in emails:
            call("POST","/auth/register",201,{"email":email,"password":pw,"display_name":"M7"})
            tokens.append(call("POST","/auth/login",data={"email":email,"password":pw})["access_token"])
        u,v=tokens
        egg=dict(name="雞蛋",quantity=1,unit="盒")
        rows=call("POST","/shopping/repurchase",data=egg,token=u)
        assert call("POST","/shopping/repurchase",data=egg,token=u)==rows
        ident=rows[0]["id"]
        url=f"{path}/{ident}"
        call("GET",url+"/live-prices",404,token=v)
        prices=call("GET",url+"/live-prices",token=u)
        assert not prices["selected"] and len(prices["rows"])==5
        card=dict(name="雞蛋",item_id=ident,storage="refrigerated",
                  purchase_date="2026-12-15",expiry_date="2027-01-05",expiry_source="estimated")
        endpoint="/shopping/restock"
        call("POST",endpoint,400,dict(items=[card]),u)
        call("PATCH",url,data={"checked":True},token=u)
        assert not call("GET","/ingredients",token=u)
        call("POST",endpoint,404,dict(items=[card]),v)
        other=call("POST",path,201,dict(egg,name="牛番茄"),u)
        stale=dict(card,item_id=other["id"],name="牛番茄")
        call("POST",endpoint,400,dict(items=[card,stale]),u)
        assert not call("GET","/ingredients",token=u)
        assert len(call("GET",path,token=u))==2
        assert call("POST",endpoint,201,dict(items=[card],remove_pending=[other["id"]]),u)["created"]==1
        call("POST",endpoint,404,dict(items=[card]),u)
        assert not call("GET",path,token=u)
        assert call("GET","/ingredients",token=u)[0]["stock_status"]=="remaining"
        assert not call("GET","/ingredients",token=v)
        assert len(call("POST","/shopping/repurchase",data=egg,token=u))==1
    finally:
        with transaction() as s:
            for email in emails:
                uid=s.scalar(text("SELECT id FROM users WHERE email=:e"),{"e":email})
                if uid is None:continue
                for table in ("shopping_items","recipe_ingredients","recipes","notifications","ingredients","user_sessions","password_resets","family_settings"):
                    s.execute(text(f"DELETE FROM {table} WHERE user_id=:uid"),{"uid":uid})
                s.execute(text("DELETE FROM users WHERE id=:uid"),{"uid":uid})
