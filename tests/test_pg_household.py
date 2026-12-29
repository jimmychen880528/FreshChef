"""真正 PostgreSQL 驗收：只允許隔離 freshchef_test；測試結束清理隨機帳號。"""
import os,secrets
from datetime import timedelta
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from backend.main import create_app
from backend.kernel.db import database_url, transaction
from backend.kernel.clock import today_tw

pytestmark=pytest.mark.skipif(os.getenv("FRESHCHEF_PG_TEST")!="1",reason="須明確啟用 PostgreSQL 獨立驗收")

def test_family_and_notifications(monkeypatch):
    url=database_url()
    assert (url.host,url.port,url.database,url.username)==("127.0.0.1",5434,"freshchef_test","freshchef_test")
    monkeypatch.setenv("JWT_SECRET_KEY",secrets.token_hex(32))
    tag=secrets.token_hex(8);pw=secrets.token_urlsafe(18)
    emails=[f"household-{i}-{tag}@example.invalid" for i in range(2)]
    client=TestClient(create_app())
    today=today_tw()
    # 固定本次測試日，避免剛好跨台灣午夜造成結果不穩定。
    monkeypatch.setattr("backend.notifications.router.today_tw",lambda:today)
    def call(method,path,status=200,data=None,token=None):
        r=client.request(method,"/api/v1"+path,json=data,headers={"Authorization":"Bearer "+token} if token else {})
        assert r.status_code==status,(method,path,r.status_code,r.text)
        body=r.json();assert body["success"]==(status<400)
        return body.get("data")

    try:
        tokens=[]
        for email in emails:
            call("POST","/auth/register",201,{"email":email,"password":pw,"display_name":"驗收"})
            tokens.append(call("POST","/auth/login",data={"email":email,"password":pw})["access_token"])
        u,v=tokens
        assert call("GET","/family/settings",token=u)=={"servings":2}
        for count in (1,12):
            assert call("PUT","/family/settings",data={"servings":count},token=u)=={"servings":count}
        for count in (0,13,"4"):
            call("PUT","/family/settings",400,{"servings":count},u)
        assert call("GET","/family/settings",token=u)=={"servings":12}
        assert call("GET","/family/settings",token=v)=={"servings":2}
        member=call("POST","/family/members",201,{"name":"家人","notes":"測試備註",
                    "allergens":["牛奶","牛奶","花生"],"avoid_foods":["蝦"],"dislikes":["苦瓜"]},u)
        mid=member["id"];path=f"/family/members/{mid}"
        assert member["allergens"]==["牛奶","花生"]
        assert call("GET","/family/members",token=v)==[]
        call("PATCH",path,404,{"name":"他人資料"},v)
        call("DELETE",path,404,token=v)
        call("PATCH",path,400,{},u)
        call("PATCH",path,400,{"allergens":None},u)
        amended=call("PATCH",path,data={"allergens":[]},token=u)
        assert amended=={**member,"allergens":[]}
        assert call("GET","/family/members",token=u)==[amended]
        call("DELETE",path,token=u)
        assert call("GET","/family/members",token=u)==[]
        with transaction() as s:
            assert s.scalar(text("SELECT count(*) FROM member_food_restrictions WHERE member_id=:mid"),{"mid":mid})==0

        def make_item(label,delta,owner=u):
            data={"name":label,"storage":"refrigerated"}
            if delta is not None:
                data.update(expiry_date=(today+timedelta(days=delta)).isoformat(),expiry_source="label")
            return call("POST","/ingredients",201,data,owner)["id"]
        past=make_item("已過期",-1);now=make_item("今天",0);near=make_item("明天",1)
        fourth=make_item("第四日",4);far=make_item("第六日",6)
        unknown=make_item("未知",None);depleted=make_item("用完",0);removed=make_item("刪除",0)
        other=make_item("其他會員",0,v)
        call("POST",f"/ingredients/{depleted}/consume",data={"stock_status":"depleted"},token=u)
        call("DELETE",f"/ingredients/{removed}",token=u)
        def notices(owner=u,days=3,unread=False):
            return {x["ingredient_id"]:x for x in call("GET",f"/notifications?days={days}&unread_only={str(unread).lower()}",token=owner)}
        initial=notices()
        assert set(initial)=={past,now,near}
        assert initial[past]["type"]=="expired" and initial[now]["type"]=="expiring"
        assert all(not x["read"] for x in initial.values())
        assert notices()==initial
        assert set(notices(days=1))=={past,now,near}
        assert set(notices(days=5))=={past,now,near,fourth}
        assert set(notices(v))=={other}
        nid=initial[now]["id"];path=f"/notifications/{nid}"
        call("PATCH",path,404,{"read":True},v)
        call("PATCH",path,400,{"read":"true"},u)
        assert call("PATCH",path,data={"read":True},token=u)=={**initial[now],"read":True}
        assert now not in notices(unread=True)
        assert notices()[now]=={**initial[now],"read":True}
        assert not call("PATCH",path,data={"read":False},token=u)["read"]
        call("POST","/notifications/read-all",token=u)
        assert notices(days=5,unread=True)=={}
        assert not notices(v)[other]["read"]
        # 改效期或用完後，舊通知保留歷史，但不再顯示；新日期是新通知。
        call("PATCH",f"/ingredients/{now}",data={"expiry_date":(today+timedelta(days=3)).isoformat()},token=u)
        fresh=notices()[now]
        assert fresh["id"]!=nid and not fresh["read"]
        call("POST",f"/ingredients/{near}/consume",data={"stock_status":"depleted"},token=u)
        assert near not in notices()
        with transaction() as s:
            assert s.scalar(text('SELECT "read" FROM notifications WHERE id=:id'),{"id":nid}) is True
            assert s.scalar(text("SELECT count(*) FROM notifications WHERE ingredient_id=:id"),{"id":now})==2
        call("GET","/notifications?days=2",400,token=u)
    finally:
        with transaction() as s:
            for email in emails:
                uid=s.scalar(text("SELECT id FROM users WHERE email=:email"),{"email":email})
                if uid is None: continue
                for stmt in (
                    "DELETE FROM notifications WHERE user_id=:uid",
                    "DELETE FROM ingredient_usage_logs WHERE user_id=:uid",
                    "DELETE FROM ingredient_categories WHERE ingredient_id IN (SELECT id FROM ingredients WHERE user_id=:uid)",
                    "DELETE FROM ingredients WHERE user_id=:uid",
                    "DELETE FROM member_food_restrictions WHERE member_id IN (SELECT id FROM family_members WHERE user_id=:uid)",
                    "DELETE FROM family_members WHERE user_id=:uid",
                    "DELETE FROM password_resets WHERE user_id=:uid",
                    "DELETE FROM user_sessions WHERE user_id=:uid",
                    "DELETE FROM family_settings WHERE user_id=:uid",
                    "DELETE FROM users WHERE id=:uid"):
                    s.execute(text(stmt),{"uid":uid})
