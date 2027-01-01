"""隔離 PostgreSQL（只允許 5434/freshchef_test）：鮪魚罐頭代替鮪魚、甜椒代替青椒 → 對話自動算進來並說明、理由與提醒、完成料理扣得到；忌口兩邊都擋。"""
import os,secrets,uuid
from datetime import timedelta
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text,insert,delete
from backend.main import create_app
from backend.kernel.db import database_url, transaction
from backend.kernel.clock import today_tw
from backend.models import RecipeCatalog
from backend.kernel.clock import FixedClock, get_clock
from backend.integrations.llm.client import get_llm_client
from backend.recipes.infrastructure.mealdb_source import get_recipe_source
from backend.recipes.infrastructure.web_recipes import get_web_recipe_source

pytestmark=pytest.mark.skipif(os.getenv("FRESHCHEF_PG_TEST")!="1",reason="須明確啟用獨立 PostgreSQL 驗收")

CLEANUP=("DELETE FROM ingredient_usage_logs WHERE user_id=:uid","DELETE FROM cooking_history WHERE user_id=:uid",
         "DELETE FROM recipe_kitchenware WHERE recipe_id IN (SELECT id FROM recipes WHERE user_id=:uid)",
         "DELETE FROM recipe_steps WHERE recipe_id IN (SELECT id FROM recipes WHERE user_id=:uid)",
         "DELETE FROM recipe_ingredients WHERE user_id=:uid","DELETE FROM recipes WHERE user_id=:uid",
         "DELETE FROM recipe_recommendations WHERE user_id=:uid","DELETE FROM notifications WHERE user_id=:uid",
         "DELETE FROM member_food_restrictions WHERE member_id IN (SELECT id FROM family_members WHERE user_id=:uid)",
         "DELETE FROM family_members WHERE user_id=:uid",
         "DELETE FROM ingredient_categories WHERE ingredient_id IN (SELECT id FROM ingredients WHERE user_id=:uid)",
         "DELETE FROM ingredients WHERE user_id=:uid","DELETE FROM user_sessions WHERE user_id=:uid",
         "DELETE FROM family_settings WHERE user_id=:uid","DELETE FROM users WHERE id=:uid")

def test_substitutes(monkeypatch):
    url=database_url()
    assert (url.host,url.port,url.database,url.username)==("127.0.0.1",5434,"freshchef_test","freshchef_test")
    monkeypatch.setenv("JWT_SECRET_KEY",secrets.token_hex(32));monkeypatch.setenv("AI_ENABLED","0")
    tag=secrets.token_hex(6);pw=secrets.token_urlsafe(18);email=f"subst-{tag}@example.invalid";source=f"test-{tag}"
    app=create_app();client=TestClient(app);today=today_tw()
    app.dependency_overrides[get_clock]=lambda:FixedClock(today)
    for dep in (get_llm_client,get_recipe_source,get_web_recipe_source): app.dependency_overrides[dep]=lambda:None
    def entry(n,name):
        return dict(source=source,external_id=str(n),source_url="https://example.org/"+tag,source_license="test",
                    title=f"{name}料理-{tag}",cuisine_tag="測試",tags=[],steps=[f"{name}炒熟"],required_kitchenware=[],servings=2,
                    minutes=10,difficulty="easy",ingredients=[{"name":name,"quantity":1,"unit":"份"}])
    with transaction() as s: s.execute(insert(RecipeCatalog),[entry(1,"鮪魚"),entry(2,"青椒")])
    token=[]
    def call(method,path,status=200,data=None):
        r=client.request(method,"/api/v1"+path,json=data,headers={"Authorization":"Bearer "+token[0]} if token else {})
        assert r.status_code==status,(method,path,r.status_code,r.text)
        return r.json().get("data")
    try:
        call("POST","/auth/register",201,{"email":email,"password":pw,"display_name":"驗收"})
        token.append(call("POST","/auth/login",data={"email":email,"password":pw})["access_token"])
        expiry=(today+timedelta(days=5)).isoformat()
        ids={n:call("POST","/ingredients",201,{"name":n,"storage":"refrigerated","expiry_source":"label","expiry_date":expiry})["id"]
             for n in ("鮪魚罐頭","甜椒","雞蛋")}
        def dish(out,name): return next(r for r in out if r["title"]==f"{name}料理-{tag}")

        # 對話：勾雞蛋、說「我想煮鮪魚」→ 鮪魚罐頭是這次的主食材（不改表單），note 說明是代替
        out=call("POST","/recipes/chat",data={"servings":2,"count":10,"message":"我想煮鮪魚","ingredient_ids":[ids["雞蛋"]]})
        assert "ingredient_ids" not in out["applied"]
        assert out["note"].endswith("以你說的鮪魚為主（用冰箱的鮪魚罐頭）")
        r=dish(out["recipes"],"鮪魚")
        food=r["ingredients"][0]
        assert (food["name"],food["ingredient_id"],food["available"])==("鮪魚",ids["鮪魚罐頭"],True) and "in_stock_unselected" not in food
        assert r["missing_ingredients"]==[] and r["reason"].startswith("食材齊全；鮪魚用鮪魚罐頭代替")
        assert "可用鮪魚罐頭代替鮪魚，份量與味道請自行調整。" in r["warnings"]
        assert call("GET",f"/recipes/{r['id']}")["warnings"]==r["warnings"]   # 詳細頁也看得到（存在 warnings）

        # 完成料理：用鮪魚罐頭完成「鮪魚」的食譜
        done=call("POST",f"/recipes/{r['id']}/complete",data={"request_id":str(uuid.uuid4()),
                  "consumptions":[{"ingredient_id":ids["鮪魚罐頭"],"stock_status":"remaining"}]})
        assert [x["id"] for x in done["updated_ingredients"]]==[ids["鮪魚罐頭"]]

        # 一般推薦（全部庫存）：甜椒代替青椒
        r=dish(call("POST","/recipes/recommendations",data={"servings":2,"count":10}),"青椒")
        assert r["ingredients"][0]["ingredient_id"]==ids["甜椒"] and "青椒用甜椒代替" in r["reason"]

        # 忌口：對鮪魚罐頭過敏 → 鮪魚的菜也不出現；對青椒過敏 → 甜椒不會拿來代替（菜也不出現）
        call("POST","/family/members",201,{"name":"過敏","allergens":["鮪魚罐頭","青椒"]})
        titles={x["title"] for x in call("POST","/recipes/recommendations",data={"servings":2,"count":10})}
        assert f"鮪魚料理-{tag}" not in titles and f"青椒料理-{tag}" not in titles
    finally:
        with transaction() as s:
            s.execute(delete(RecipeCatalog).where(RecipeCatalog.source==source))
            uid=s.scalar(text("SELECT id FROM users WHERE email=:e"),{"e":email})
            if uid is not None:
                for stmt in CLEANUP: s.execute(text(stmt),{"uid":uid})
