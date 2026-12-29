"""真正 PostgreSQL 整合：僅允許獨立 freshchef_test DB，建立隨機帳號並清理。"""
import os,secrets
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select,delete
from werkzeug.security import generate_password_hash
from backend.main import create_app
from backend.kernel.db import transaction, database_url
from backend.models import Admin,AdminLog,AdminSession,User,UserSession,PasswordReset,FamilySettings

pytestmark=pytest.mark.skipif(os.getenv("FRESHCHEF_PG_TEST")!="1",reason="須明確啟用 PostgreSQL 獨立驗收")

def test_identity_workflow(monkeypatch):
    url=database_url()
    assert (url.host,url.port,url.database)==("127.0.0.1",5434,"freshchef_test"),"禁止使用開發/正式資料庫"
    monkeypatch.setenv("JWT_SECRET_KEY",secrets.token_hex(32))
    monkeypatch.setenv("SMTP_HOST","")
    tag=secrets.token_hex(8)
    email=f"test-{tag}@example.invalid";name=f"test-admin-{tag}";pw=secrets.token_urlsafe(18)
    client=TestClient(create_app())
    def call(method,path,status,data=None,token=None):
        r=client.request(method,"/api/v1"+path,json=data,headers={"Authorization":"Bearer "+token} if token else {})
        assert r.status_code==status,(method,path,r.status_code)
        return r.json().get("data")
    try:
        with transaction() as session:
            session.add(Admin(username=name,password_hash=generate_password_hash(pw)))
        register={"email":email,"password":pw,"display_name":"測試"}
        call("POST","/auth/register",201,register)
        call("POST","/auth/register",409,register)
        u=call("POST","/auth/login",200,{"email":email,"password":pw})["access_token"]
        a=call("POST","/admin/login",200,{"username":name,"password":pw})["access_token"]
        call("PATCH","/users/me",200,{"display_name":"新暱稱"},u)
        assert call("GET","/users/me",200,token=u)["display_name"]=="新暱稱"
        call("GET","/health/live",200)
        call("GET","/health/ready",200)
        call("GET","/admin/system-status",401)
        call("GET","/admin/system-status",403,token=u)
        status=call("GET","/admin/system-status",200,token=a)
        assert status["scope"]=="single_process" and status["database"]["status"]=="ready"
        assert status["requests"]["total"]>0 and len(status["recent"])<=20
        call("GET","/admin/members",403,token=u)
        call("GET","/users/me",403,token=a)
        assert any(row["email"]==email for row in call("GET","/admin/members",200,token=a))
        call("POST","/admin/logout",200,token=a)
        call("GET","/admin/logs",401,token=a)
        call("GET","/admin/system-status",401,token=a)
        call("PATCH","/users/me/password",200,{"current_password":pw,"new_password":pw+"x"},u)
        call("GET","/users/me",401,token=u)
    finally:
        with transaction() as session:
            uid=session.scalar(select(User.id).where(User.email==email))
            if uid:
                for model in (PasswordReset,UserSession,FamilySettings):
                    session.execute(delete(model).where(model.user_id==uid))
                session.execute(delete(User).where(User.id==uid))
            aid=session.scalar(select(Admin.id).where(Admin.username==name))
            if aid:
                for model in (AdminLog,AdminSession):
                    session.execute(delete(model).where(model.admin_id==aid))
                session.execute(delete(Admin).where(Admin.id==aid))
