"""隔離 PostgreSQL 端到端工作流；只允許 5434/freshchef_test，清理本次建立資料。"""
import os,secrets
from datetime import timedelta
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select,text
from werkzeug.security import generate_password_hash
from backend.main import create_app
from backend.db import transaction,database_url
from backend.models import Admin
from backend.inventory_rules import today_tw

pytestmark=pytest.mark.skipif(os.getenv("FRESHCHEF_PG_TEST")!="1",reason="須明確啟用 PostgreSQL 獨立驗收")

def test_inventory_workflow(monkeypatch):
    url=database_url()
    assert (url.host,url.port,url.database,url.username)==("127.0.0.1",5434,"freshchef_test","freshchef_test")
    monkeypatch.setenv("JWT_SECRET_KEY",secrets.token_hex(32))
    tag=secrets.token_hex(8);pw=secrets.token_urlsafe(18)
    emails=[f"inv-{i}-{tag}@example.invalid" for i in range(2)]
    name="batch02-"+tag
    client=TestClient(create_app())
    def call(method,path,status=200,data=None,token=None):
        r=client.request(method,"/api/v1"+path,json=data,headers={"Authorization":"Bearer "+token} if token else {})
        assert r.status_code==status,(method,path,r.status_code,r.text)
        assert r.json()["success"]==(status<400)
        return r.json().get("data")
    try:
        with transaction() as s: s.add(Admin(username=name,password_hash=generate_password_hash(pw)))
        tokens=[]
        for email in emails:
            call("POST","/auth/register",201,{"email":email,"password":pw,"display_name":"驗收"})
            tokens.append(call("POST","/auth/login",data={"email":email,"password":pw})["access_token"])
        a=call("POST","/admin/login",data={"username":name,"password":pw})["access_token"];u,v=tokens
        call("GET","/admin/categories",403,token=u)
        call("GET","/ingredients",403,token=a)
        cat=call("POST","/admin/categories",201,{"name":name},a)
        cid=cat["id"]
        call("POST","/admin/categories",409,{"name":name},a)
        tool=call("POST","/admin/tools",201,{"name":name},a);tid=tool["id"]
        assert any(x["id"]==cid for x in call("GET","/ingredients/categories",token=u))
        expiry=(today_tw()+timedelta(days=1)).isoformat()
        payload={"name":"測試食材","storage":"refrigerated","category_ids":[cid],"expiry_date":expiry}
        item=call("POST","/ingredients",201,payload,u);iid=item["id"]
        assert item["category_ids"]==[cid] and item["status"]=="expiring"
        assert (item["expiry_level"],item["days_left"],item["expiry_level_label"])==("soon",1,"3 天內到期")
        call("GET",f"/ingredients/{iid}",404,token=v)
        call("PATCH",f"/ingredients/{iid}",404,{"name":"他人資料"},v)
        call("DELETE",f"/ingredients/{iid}",404,token=v)
        assert call("GET","/ingredients",token=v)==[]
        assert call("GET","/dashboard?days=1",token=u)["expiring_count"]==1
        assert [x["id"] for x in call("GET","/ingredients/expiring?days=1",token=u)]==[iid]
        assert [x["id"] for x in call("GET",f"/ingredients?category_id={cid}&storage=refrigerated",token=u)]==[iid]
        assert call("PATCH",f"/ingredients/{iid}",data={"storage":"frozen"},token=u)["expiry_date"]==expiry
        call("PATCH",f"/ingredients/{iid}",400,{},u)
        call("DELETE",f"/admin/categories/{cid}",token=a)
        assert not any(x["id"]==cid for x in call("GET","/ingredients/categories",token=u))
        assert call("GET",f"/ingredients/{iid}",token=u)["category_ids"]==[cid]
        call("POST","/ingredients",400,payload,u)
        first=call("POST",f"/ingredients/{iid}/consume",data={"stock_status":"depleted"},token=u)
        second=call("POST",f"/ingredients/{iid}/consume",data={"stock_status":"depleted"},token=u)
        assert first==second
        call("POST",f"/ingredients/{iid}/consume",409,{"stock_status":"remaining"},u)
        call("PATCH",f"/ingredients/{iid}",400,{"stock_status":"remaining"},u)
        assert call("GET","/ingredients",token=u)==[]
        assert len(call("GET","/ingredients?include_depleted=true",token=u))==1
        assert call("GET","/dashboard?days=1",token=u)["ingredient_count"]==0
        call("PUT",f"/kitchenware/{tid}/ownership",data={"owned":True},token=u)
        call("PUT",f"/kitchenware/{tid}/ownership",data={"owned":True},token=u)
        assert any(x["id"]==tid for x in call("GET","/kitchenware?owned=true",token=u))
        assert not any(x["id"]==tid for x in call("GET","/kitchenware?owned=true",token=v))
        call("DELETE",f"/admin/tools/{tid}",token=a)
        call("PUT",f"/kitchenware/{tid}/ownership",404,{"owned":False},u)
        call("PATCH",f"/admin/tools/{tid}",data={"active":True},token=a)
        assert any(x["id"]==tid for x in call("GET","/kitchenware?owned=true",token=u))
        assert call("POST","/ingredients/estimate-expiry",data={"name":"蛋","storage":"refrigerated","purchase_date":today_tw().isoformat()},token=u)["estimated_date"] is None
        call("DELETE",f"/ingredients/{iid}",token=u)
        call("GET",f"/ingredients/{iid}",404,token=u)
        with transaction() as s:
            assert s.scalar(text("SELECT count(*) FROM ingredient_usage_logs WHERE ingredient_id=:id"),{"id":iid})==1
    finally:
        with transaction() as s:
            for email in emails:
                uid=s.scalar(text("SELECT id FROM users WHERE email=:email"),{"email":email})
                if uid is None: continue
                for stmt in (
                    "DELETE FROM ingredient_usage_logs WHERE user_id=:uid",
                    "DELETE FROM ingredient_categories WHERE ingredient_id IN (SELECT id FROM ingredients WHERE user_id=:uid)",
                    "DELETE FROM ingredients WHERE user_id=:uid",
                    "DELETE FROM user_kitchenware WHERE user_id=:uid",
                    "DELETE FROM password_resets WHERE user_id=:uid",
                    "DELETE FROM user_sessions WHERE user_id=:uid",
                    "DELETE FROM family_settings WHERE user_id=:uid",
                    "DELETE FROM users WHERE id=:uid"):
                    s.execute(text(stmt),{"uid":uid})
            for table in ("food_categories","kitchenware_catalog"):
                s.execute(text("DELETE FROM "+table+" WHERE name=:name"),{"name":name})
            for stmt in (
                "DELETE FROM admin_logs WHERE admin_id IN (SELECT id FROM admins WHERE username=:name)",
                "DELETE FROM admin_sessions WHERE admin_id IN (SELECT id FROM admins WHERE username=:name)",
                "DELETE FROM admins WHERE username=:name"):
                s.execute(text(stmt),{"name":name})


def test_updated_at_tracks_changes_and_remaining_confirmation(monkeypatch):
    """PATCH／consume 有實際變動才更新 updated_at；remaining 再確認只更新時間、不寫 usage log。"""
    url=database_url()
    assert (url.host,url.port,url.database,url.username)==("127.0.0.1",5434,"freshchef_test","freshchef_test")
    monkeypatch.setenv("JWT_SECRET_KEY",secrets.token_hex(32))
    tag=secrets.token_hex(8);pw=secrets.token_urlsafe(18);email=f"inv-ts-{tag}@example.invalid"
    client=TestClient(create_app())
    def call(method,path,status=200,data=None,token=None):
        r=client.request(method,"/api/v1"+path,json=data,headers={"Authorization":"Bearer "+token} if token else {})
        assert r.status_code==status,(method,path,r.status_code,r.text)
        return r.json().get("data")
    def age(iid):
        with transaction() as s:
            s.execute(text("UPDATE ingredients SET updated_at=now()-interval '30 days' WHERE id=:id"),{"id":iid})
        return call("GET",f"/ingredients/{iid}",token=u)["updated_at"]
    def logs(iid):
        with transaction() as s:
            return s.scalar(text("SELECT count(*) FROM ingredient_usage_logs WHERE ingredient_id=:id"),{"id":iid})
    try:
        call("POST","/auth/register",201,{"email":email,"password":pw,"display_name":"驗收"})
        u=call("POST","/auth/login",data={"email":email,"password":pw})["access_token"]
        iid=call("POST","/ingredients",201,{"name":"時間測試","storage":"refrigerated"},u)["id"]
        old=age(iid)
        assert call("PATCH",f"/ingredients/{iid}",data={"storage":"refrigerated"},token=u)["updated_at"]==old
        assert call("PATCH",f"/ingredients/{iid}",data={"stock_status":"remaining"},token=u)["updated_at"]==old
        assert call("PATCH",f"/ingredients/{iid}",data={"notes":"改備註"},token=u)["updated_at"]>old
        old=age(iid)
        confirmed=call("POST",f"/ingredients/{iid}/consume",data={"stock_status":"remaining"},token=u)
        assert confirmed["updated_at"]>old and confirmed["stock_status"]=="remaining" and logs(iid)==0
        old=age(iid)
        depleted=call("POST",f"/ingredients/{iid}/consume",data={"stock_status":"depleted"},token=u)
        assert depleted["updated_at"]>old and logs(iid)==1
        old=age(iid)
        assert call("POST",f"/ingredients/{iid}/consume",data={"stock_status":"depleted"},token=u)["updated_at"]==old
        call("POST",f"/ingredients/{iid}/consume",409,{"stock_status":"remaining"},u)
        assert call("GET",f"/ingredients/{iid}",token=u)["updated_at"]==old and logs(iid)==1
    finally:
        with transaction() as s:
            uid=s.scalar(text("SELECT id FROM users WHERE email=:email"),{"email":email})
            if uid is not None:
                for stmt in (
                    "DELETE FROM ingredient_usage_logs WHERE user_id=:uid",
                    "DELETE FROM ingredient_categories WHERE ingredient_id IN (SELECT id FROM ingredients WHERE user_id=:uid)",
                    "DELETE FROM ingredients WHERE user_id=:uid",
                    "DELETE FROM user_kitchenware WHERE user_id=:uid",
                    "DELETE FROM user_sessions WHERE user_id=:uid",
                    "DELETE FROM password_resets WHERE user_id=:uid",
                    "DELETE FROM family_settings WHERE user_id=:uid",
                    "DELETE FROM users WHERE id=:uid"):
                    s.execute(text(stmt),{"uid":uid})
