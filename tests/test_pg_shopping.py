"""真正 PostgreSQL 採買驗收：只允許隔離測試資料庫，不呼叫外部 AI。"""
import os,secrets
from decimal import Decimal
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from backend.main import create_app
from backend.kernel.db import database_url, transaction
from backend.models import Recipe,RecipeIngredient

pytestmark=pytest.mark.skipif(os.getenv("FRESHCHEF_PG_TEST")!="1",reason="須明確啟用獨立 PostgreSQL 驗收")

def test_shopping_workflow(monkeypatch):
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
    path="/shopping/items";base={"name":"雞蛋","quantity":3,"unit":"顆"}
    try:
        tokens=[]
        for email in emails:
            call("POST","/auth/register",201,{"email":email,"password":pw,"display_name":"驗收"})
            tokens.append(call("POST","/auth/login",data={"email":email,"password":pw})["access_token"])
        u,v=tokens
        call("POST","/ingredients",201,{"name":"番茄","storage":"refrigerated"},u)
        before=call("GET","/ingredients",token=u)
        assert call("GET",path,token=u)==[]
        a=call("POST",path,201,base,u);b=call("POST",path,201,{**base,"quantity":4},u)
        c=call("POST",path,201,{**base,"quantity":9,"checked":True},u)
        d=call("POST",path,201,{**base,"unit":"盒"},u)
        assert len({a["id"],b["id"],c["id"],d["id"]})==4
        assert call("GET",path,token=v)==[]
        p=path+"/"+str(a["id"])
        call("PATCH",p,404,{"checked":True},v);call("DELETE",p,404,token=v)
        call("PATCH",p,400,{},u);call("POST",path,400,{**base,"quantity":1.0001},u)
        assert call("PATCH",p,data={"quantity":2},token=u)=={**a,"quantity":2}
        with transaction() as s:
            uid=s.scalar(text("SELECT id FROM users WHERE email=:e"),{"e":emails[0]})
            r=Recipe(user_id=uid,title="測試缺料",servings=2,difficulty="easy")
            s.add(r);s.flush();rid=r.id
            s.add_all([RecipeIngredient(user_id=uid,recipe_id=rid,name="雞蛋",quantity=Decimal(6),unit="顆",available=False),
                       RecipeIngredient(user_id=uid,recipe_id=rid,name="番茄",quantity=Decimal(2),unit="顆",available=True)])
        rp="/shopping/from-recipe";body={"recipe_id":rid,"items":[{**base,"quantity":6}]}
        call("POST",rp,404,body,v)
        original=call("GET",path,token=u)
        call("POST",rp,400,{"recipe_id":rid,"items":[*body["items"],{"name":"番茄","unit":"顆","quantity":2}]},u)
        assert call("GET",path,token=u)==original
        merged=call("POST",rp,data=body,token=u)
        assert len(merged)==4
        assert {x["id"]:x["quantity"] for x in merged}=={a["id"]:2,b["id"]:6,c["id"]:9,d["id"]:3}
        assert call("POST",rp,data=body,token=u)==merged
        assert call("POST",rp,data={"recipe_id":rid,"items":[base]},token=u)==merged
        assert call("GET","/dashboard",token=u)["shopping_pending_count"]==3
        call("PATCH",p,data={"checked":True},token=u);call("DELETE",p,token=u)
        assert call("GET","/dashboard",token=u)["shopping_pending_count"]==2
        assert call("GET","/ingredients",token=u)==before
        assert call("GET",path,token=v)==[]
        offers=call("GET","/shopping/prices?keyword=雞蛋&store=全聯")
        assert any(o["product_name"]=="雞蛋" and o["source_type"]=="demo" and o["source_url"] is None and o["observed_at"] is None for o in offers)
        assert all(o["store"]=="全聯" and "雞蛋" in o["product_name"] for o in offers)
        call("GET","/shopping/prices?store=不存在",400)
    finally:
        with transaction() as s:
            for email in emails:
                uid=s.scalar(text("SELECT id FROM users WHERE email=:e"),{"e":email})
                if uid is None:continue
                for table in ("shopping_items","recipe_ingredients","recipes","notifications","ingredients","user_sessions","password_resets","family_settings"):
                    s.execute(text(f"DELETE FROM {table} WHERE user_id=:uid"),{"uid":uid})
                s.execute(text("DELETE FROM users WHERE id=:uid"),{"uid":uid})
