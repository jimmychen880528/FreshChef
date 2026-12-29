"""隔離 PostgreSQL：同義詞（庫存「鮮奶／米飯／蛋」滿足食譜「牛奶／白飯／雞蛋」）與過敏「蛋」排除蛋炒飯。只允許 5434/freshchef_test。

測試自己插入兩筆 catalog（標題帶亂數標籤），結束時刪除。
"""
import os,secrets,uuid
from datetime import timedelta
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text,insert,delete
from backend.main import create_app
from backend.kernel.db import database_url, transaction
from backend.kernel.clock import today_tw
from backend.models import RecipeCatalog

pytestmark=pytest.mark.skipif(os.getenv("FRESHCHEF_PG_TEST")!="1",reason="須明確啟用獨立 PostgreSQL 驗收")

def test_synonyms_and_allergy(monkeypatch):
    url=database_url()
    assert (url.host,url.port,url.database,url.username)==("127.0.0.1",5434,"freshchef_test","freshchef_test")
    monkeypatch.setenv("JWT_SECRET_KEY",secrets.token_hex(32));monkeypatch.setenv("AI_ENABLED","0")
    tag=secrets.token_hex(6);pw=secrets.token_urlsafe(18)
    email=f"syn-{tag}@example.invalid";source=f"test-{tag}"
    client=TestClient(create_app());today=today_tw()
    def call(method,path,status=200,data=None,token=None):
        r=client.request(method,"/api/v1"+path,json=data,headers={"Authorization":"Bearer "+token} if token else {})
        assert r.status_code==status,(method,path,r.status_code,r.text)
        return r.json().get("data")
    def entry(n,title,names):
        return dict(source=source,external_id=str(n),source_url="https://example.org/"+tag,source_license="test",
                    title=title,cuisine_tag="測試",tags=[],steps=["加熱煮熟"],required_kitchenware=[],
                    ingredients=[{"name":x,"quantity":1,"unit":"份"} for x in names],servings=2,minutes=None,difficulty="easy")
    with transaction() as s:
        s.execute(insert(RecipeCatalog),[entry(1,f"蛋炒飯-{tag}",["雞蛋","白飯","牛奶","鹽"]),
                                         entry(2,f"牛奶燉飯-{tag}",["牛奶","白飯","鹽"])])
    try:
        call("POST","/auth/register",201,{"email":email,"password":pw,"display_name":"驗收"})
        u=call("POST","/auth/login",data={"email":email,"password":pw})["access_token"]
        def stock(name):
            return call("POST","/ingredients",201,{"name":name,"storage":"refrigerated",
                        "expiry_date":(today+timedelta(days=1)).isoformat(),"expiry_source":"label"},u)["id"]
        milk,rice,egg=stock("鮮奶"),stock("米飯"),stock("蛋")
        mine=lambda recipes:{r["title"].rsplit("-",1)[0]:r for r in recipes if r["title"].endswith(tag)}
        data={"servings":2,"count":5}

        got=mine(call("POST","/recipes/recommendations",data=data,token=u))
        assert set(got)=={"蛋炒飯","牛奶燉飯"}
        risotto=got["牛奶燉飯"]
        assert risotto["missing_ingredients"]==[]
        assert [(i["ingredient_id"],i["name"]) for i in risotto["ingredients"][:2]]==[(milk,"鮮奶"),(rice,"米飯")]
        assert got["蛋炒飯"]["missing_ingredients"]==[] and got["蛋炒飯"]["ingredients"][0]["ingredient_id"]==egg

        # 家庭成員對「蛋」過敏：蛋炒飯（食材「雞蛋」與標題都含蛋）被排除，牛奶燉飯保留。
        member=call("POST","/family/members",201,{"name":"過敏測試","allergens":["蛋"]},u)
        assert set(mine(call("POST","/recipes/recommendations",data=data,token=u)))=={"牛奶燉飯"}

        # 完成料理：庫存「鮮奶／米飯」可以被扣在食譜「牛奶／白飯」上。
        payload={"request_id":str(uuid.uuid4()),"consumptions":[{"ingredient_id":milk,"stock_status":"depleted"},
                                                                {"ingredient_id":rice,"stock_status":"remaining"}]}
        result=call("POST",f"/recipes/{risotto['id']}/complete",data=payload,token=u)
        assert sorted((r["id"],r["stock_status"]) for r in result["updated_ingredients"])==sorted([(milk,"depleted"),(rice,"remaining")])
        call("DELETE",f"/family/members/{member['id']}",token=u)
    finally:
        with transaction() as s:
            s.execute(delete(RecipeCatalog).where(RecipeCatalog.source==source))
            uid=s.scalar(text("SELECT id FROM users WHERE email=:e"),{"e":email})
            if uid is not None:
                for stmt in (
                    "DELETE FROM ingredient_usage_logs WHERE user_id=:uid",
                    "DELETE FROM cooking_history WHERE user_id=:uid",
                    "DELETE FROM recipe_kitchenware WHERE recipe_id IN (SELECT id FROM recipes WHERE user_id=:uid)",
                    "DELETE FROM recipe_steps WHERE recipe_id IN (SELECT id FROM recipes WHERE user_id=:uid)",
                    "DELETE FROM recipe_ingredients WHERE user_id=:uid",
                    "DELETE FROM recipes WHERE user_id=:uid",
                    "DELETE FROM recipe_recommendations WHERE user_id=:uid",
                    "DELETE FROM notifications WHERE user_id=:uid",
                    "DELETE FROM ingredient_categories WHERE ingredient_id IN (SELECT id FROM ingredients WHERE user_id=:uid)",
                    "DELETE FROM ingredients WHERE user_id=:uid",
                    "DELETE FROM user_kitchenware WHERE user_id=:uid",
                    "DELETE FROM member_food_restrictions WHERE member_id IN (SELECT id FROM family_members WHERE user_id=:uid)",
                    "DELETE FROM family_members WHERE user_id=:uid",
                    "DELETE FROM user_sessions WHERE user_id=:uid",
                    "DELETE FROM password_resets WHERE user_id=:uid",
                    "DELETE FROM family_settings WHERE user_id=:uid",
                    "DELETE FROM users WHERE id=:uid"):
                    s.execute(text(stmt),{"uid":uid})
