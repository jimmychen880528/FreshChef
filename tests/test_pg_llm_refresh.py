"""D1：LLM 思考期間食材被用完，存下的推薦要用最新庫存（不能沿用舊的 ingredient_id／available）。"""
import os,secrets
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

pytestmark=pytest.mark.skipif(os.getenv("FRESHCHEF_PG_TEST")!="1",reason="須明確啟用獨立 PostgreSQL 驗收")

CLEANUP=("DELETE FROM recipe_kitchenware WHERE recipe_id IN (SELECT id FROM recipes WHERE user_id=:uid)",
         "DELETE FROM recipe_steps WHERE recipe_id IN (SELECT id FROM recipes WHERE user_id=:uid)",
         "DELETE FROM recipe_ingredients WHERE user_id=:uid","DELETE FROM recipes WHERE user_id=:uid",
         "DELETE FROM recipe_recommendations WHERE user_id=:uid","DELETE FROM notifications WHERE user_id=:uid",
         "DELETE FROM ingredient_categories WHERE ingredient_id IN (SELECT id FROM ingredients WHERE user_id=:uid)",
         "DELETE FROM ingredients WHERE user_id=:uid","DELETE FROM user_sessions WHERE user_id=:uid",
         "DELETE FROM family_settings WHERE user_id=:uid","DELETE FROM users WHERE id=:uid")

def test_saved_recipe_uses_inventory_after_llm_wait(monkeypatch):
    url=database_url()
    assert (url.host,url.port,url.database,url.username)==("127.0.0.1",5434,"freshchef_test","freshchef_test")
    monkeypatch.setenv("JWT_SECRET_KEY",secrets.token_hex(32));monkeypatch.setenv("AI_ENABLED","0")
    tag=secrets.token_hex(8);email=f"refresh-{tag}@example.invalid";pw=secrets.token_urlsafe(18)
    app=create_app();client=TestClient(app);today=today_tw();source=f"test-{tag}";dish=f"番茄豆腐-{tag}"
    with transaction() as s:
        s.execute(insert(RecipeCatalog),[dict(source=source,external_id="1",source_url="https://example.org/"+tag,
            source_license="test",title=dish,cuisine_tag="台式",tags=[],steps=["炒熟"],required_kitchenware=[],
            ingredients=[{"name":"板豆腐","quantity":2,"unit":"塊"},{"name":"番茄","quantity":1,"unit":"顆"}],
            servings=2,minutes=10,difficulty="easy")])
    def call(method,path,status=200,data=None,token=None):
        r=client.request(method,"/api/v1"+path,json=data,headers={"Authorization":"Bearer "+token} if token else {})
        assert r.status_code==status,(method,path,r.status_code,r.text)
        return r.json().get("data")
    egg=[None]
    class ConsumingLLM:
        """挑菜時順便把板豆腐標成用完，模擬使用者在等待期間更新庫存。"""
        name="fake-qwen"
        def chat_json(self,system,user):
            with transaction() as s:
                s.execute(text("UPDATE ingredients SET stock_status='depleted' WHERE id=:i"),{"i":egg[0]})
            titles=[c["title"] for c in user["candidates"]]
            return {"picks":[{"index":titles.index(dish),"reason":"用掉板豆腐"}]}
    app.dependency_overrides[get_clock]=lambda:FixedClock(today)
    app.dependency_overrides[get_llm_client]=lambda:ConsumingLLM()
    app.dependency_overrides[get_recipe_source]=lambda:None
    try:
        call("POST","/auth/register",201,{"email":email,"password":pw,"display_name":"驗收"})
        token=call("POST","/auth/login",data={"email":email,"password":pw})["access_token"]
        for name,days in (("板豆腐",1),("番茄",3)):
            ident=call("POST","/ingredients",201,{"name":name,"storage":"refrigerated","expiry_source":"label",
                       "expiry_date":(today+timedelta(days=days)).isoformat()},token)["id"]
            if name=="板豆腐": egg[0]=ident
        out=call("POST","/recipes/recommendations",data={"servings":2,"count":1,"difficulty":"easy"},token=token)
        # 理由用等待後的最新庫存產生（不是 LLM 回的「用掉板豆腐」）
        assert [r["title"] for r in out]==[dish] and out[0]["reason"]=="用掉 3 天後到期的番茄；還缺 1 樣：板豆腐"
        eggs=[i for i in out[0]["ingredients"] if i["name"]=="板豆腐"]
        assert eggs==[{**eggs[0],"ingredient_id":None,"available":False}]
    finally:
        with transaction() as s:
            s.execute(delete(RecipeCatalog).where(RecipeCatalog.source==source))
            uid=s.scalar(text("SELECT id FROM users WHERE email=:e"),{"e":email})
            if uid is not None:
                for stmt in CLEANUP: s.execute(text(stmt),{"uid":uid})
