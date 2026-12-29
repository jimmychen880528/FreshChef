"""主管決定（2026-12-16）：有任何飲食限制（過敏、忌口、不喜歡）時完全不查 TheMealDB，只用自家食譜資料庫。"""
import os,secrets
from datetime import timedelta
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from backend.main import create_app
from backend.kernel.db import database_url, transaction
from backend.kernel.clock import today_tw
from backend.kernel.clock import FixedClock, get_clock
from backend.integrations.llm.client import get_llm_client
from backend.recipes.infrastructure.mealdb_source import get_recipe_source

pytestmark=pytest.mark.skipif(os.getenv("FRESHCHEF_PG_TEST")!="1",reason="須明確啟用獨立 PostgreSQL 驗收")

CLEANUP=("DELETE FROM recipe_kitchenware WHERE recipe_id IN (SELECT id FROM recipes WHERE user_id=:uid)",
         "DELETE FROM recipe_steps WHERE recipe_id IN (SELECT id FROM recipes WHERE user_id=:uid)",
         "DELETE FROM recipe_ingredients WHERE user_id=:uid","DELETE FROM recipes WHERE user_id=:uid",
         "DELETE FROM recipe_recommendations WHERE user_id=:uid","DELETE FROM notifications WHERE user_id=:uid",
         "DELETE FROM member_food_restrictions WHERE member_id IN (SELECT id FROM family_members WHERE user_id=:uid)",
         "DELETE FROM family_members WHERE user_id=:uid",
         "DELETE FROM ingredient_categories WHERE ingredient_id IN (SELECT id FROM ingredients WHERE user_id=:uid)",
         "DELETE FROM ingredients WHERE user_id=:uid","DELETE FROM user_sessions WHERE user_id=:uid",
         "DELETE FROM family_settings WHERE user_id=:uid","DELETE FROM users WHERE id=:uid")

class CountingSource:
    """假的 TheMealDB：只記錄有沒有被查，不連網路。"""
    def __init__(self):self.calls=[]
    def search(self,names):
        self.calls.append(list(names));return []

def test_restrictions_skip_external_recipes(monkeypatch):
    url=database_url()
    assert (url.host,url.port,url.database,url.username)==("127.0.0.1",5434,"freshchef_test","freshchef_test")
    monkeypatch.setenv("JWT_SECRET_KEY",secrets.token_hex(32));monkeypatch.setenv("AI_ENABLED","0")
    tag=secrets.token_hex(8);email=f"dislike-{tag}@example.invalid";pw=secrets.token_urlsafe(18)
    app=create_app();client=TestClient(app);today=today_tw();source=CountingSource()
    app.dependency_overrides[get_clock]=lambda:FixedClock(today)
    app.dependency_overrides[get_llm_client]=lambda:None
    app.dependency_overrides[get_recipe_source]=lambda:source
    def call(method,path,status=200,data=None,token=None):
        r=client.request(method,"/api/v1"+path,json=data,headers={"Authorization":"Bearer "+token} if token else {})
        assert r.status_code==status,(method,path,r.status_code,r.text)
        return r.json().get("data")
    def searched(data):
        before=len(source.calls);call("POST","/recipes/recommendations",data=data,token=u)
        return len(source.calls)>before
    try:
        call("POST","/auth/register",201,{"email":email,"password":pw,"display_name":"驗收"})
        u=call("POST","/auth/login",data={"email":email,"password":pw})["access_token"]
        call("POST","/ingredients",201,{"name":"雞蛋","storage":"refrigerated","expiry_source":"label",
             "expiry_date":(today+timedelta(days=2)).isoformat()},u)
        data={"servings":2,"count":3}
        assert searched(data)                                   # 沒有任何限制：照常查外部
        free=call("POST","/family/members",201,{"name":"沒限制"},u)["id"]
        assert searched(data)                                   # 成員沒填任何限制：照常查
        allergic=call("POST","/family/members",201,{"name":"過敏","allergens":["花生"]},u)["id"]
        assert not searched(data)                               # 只有過敏：不查
        assert searched({**data,"member_ids":[free]})           # 只為沒有限制的成員推薦：照常查
        assert not searched({**data,"member_ids":[allergic]})
        call("DELETE",f"/family/members/{allergic}",token=u);assert searched(data)
        pork=call("POST","/family/members",201,{"name":"豬肉過敏","allergens":["豬肉"]},u)["id"]
        assert not searched(data)                               # 自由輸入、不在 11 類的過敏（Bacon 擋不到）：不查
        call("DELETE",f"/family/members/{pork}",token=u)
        picky=call("POST","/family/members",201,{"name":"挑食","dislikes":["苦瓜"]},u)["id"]
        assert not searched(data)                               # 不喜歡：不查
        assert not searched({**data,"exclude_dislikes":False})  # 不排除時也不查（英文名對不到，連提醒都做不到）
        call("DELETE",f"/family/members/{picky}",token=u)
        call("POST","/family/members",201,{"name":"忌口","avoid_foods":["豬肉"]},u)
        assert not searched(data)                               # 忌口（avoid_foods）也一樣不查
    finally:
        with transaction() as s:
            uid=s.scalar(text("SELECT id FROM users WHERE email=:e"),{"e":email})
            if uid is not None:
                for stmt in CLEANUP: s.execute(text(stmt),{"uid":uid})
