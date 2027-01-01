"""隔離 PostgreSQL（只允許 5434/freshchef_test）：勾選的食材是這次的主食材。

冰箱有板豆腐、皮蛋、雞蛋，只勾板豆腐：用到板豆腐的菜全部排前面（皮蛋沒勾也算有）——齊全的皮蛋豆腐第一、缺花椒的麻婆豆腐其次；
沒用到板豆腐的齊全菜只能補在最後並說明。勾兩樣時，同一組裡用到越多種的越前面，但齊全仍然優先。"""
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
from backend.recipes.infrastructure.web_recipes import get_web_recipe_source

pytestmark=pytest.mark.skipif(os.getenv("FRESHCHEF_PG_TEST")!="1",reason="須明確啟用獨立 PostgreSQL 驗收")

CLEANUP=("DELETE FROM recipe_kitchenware WHERE recipe_id IN (SELECT id FROM recipes WHERE user_id=:uid)",
         "DELETE FROM recipe_steps WHERE recipe_id IN (SELECT id FROM recipes WHERE user_id=:uid)",
         "DELETE FROM recipe_ingredients WHERE user_id=:uid","DELETE FROM recipes WHERE user_id=:uid",
         "DELETE FROM recipe_recommendations WHERE user_id=:uid","DELETE FROM notifications WHERE user_id=:uid",
         "DELETE FROM ingredient_categories WHERE ingredient_id IN (SELECT id FROM ingredients WHERE user_id=:uid)",
         "DELETE FROM ingredients WHERE user_id=:uid","DELETE FROM user_sessions WHERE user_id=:uid",
         "DELETE FROM family_settings WHERE user_id=:uid","DELETE FROM users WHERE id=:uid")

def test_ticked_foods_are_main_ingredients(monkeypatch):
    url=database_url()
    assert (url.host,url.port,url.database,url.username)==("127.0.0.1",5434,"freshchef_test","freshchef_test")
    monkeypatch.setenv("JWT_SECRET_KEY",secrets.token_hex(32));monkeypatch.setenv("AI_ENABLED","0")
    tag=secrets.token_hex(6);pw=secrets.token_urlsafe(18);email=f"main-{tag}@example.invalid";source=f"test-{tag}"
    pepper,truffle=f"花椒-{tag}",f"松露-{tag}"   # 帶亂數：不是常備調味料，一定是缺的
    app=create_app();client=TestClient(app);today=today_tw()
    app.dependency_overrides[get_clock]=lambda:FixedClock(today)
    for dep in (get_llm_client,get_recipe_source,get_web_recipe_source): app.dependency_overrides[dep]=lambda:None
    def entry(n,title,names):
        return dict(source=source,external_id=str(n),source_url="https://example.org/"+tag,source_license="test",
                    title=f"{title}-{tag}",cuisine_tag="測試",tags=[],steps=["煮熟"],required_kitchenware=[],servings=2,
                    minutes=10,difficulty="easy",ingredients=[{"name":x,"quantity":1,"unit":"份"} for x in names])
    with transaction() as s:
        s.execute(insert(RecipeCatalog),[entry(1,"皮蛋拌菜",["皮蛋"]),entry(2,"麻婆豆腐",["板豆腐",pepper]),entry(3,"皮蛋豆腐",["板豆腐","皮蛋"])])
    token=[]
    def call(method,path,status=200,data=None):
        r=client.request(method,"/api/v1"+path,json=data,headers={"Authorization":"Bearer "+token[0]} if token else {})
        assert r.status_code==status,(method,path,r.status_code,r.text)
        return r.json().get("data")
    def titles(out): return [r["title"].rsplit("-",1)[0] for r in out if r["title"].endswith(tag)]
    def by(out): return {r["title"].rsplit("-",1)[0]:r for r in out if r["title"].endswith(tag)}
    try:
        call("POST","/auth/register",201,{"email":email,"password":pw,"display_name":"驗收"})
        token.append(call("POST","/auth/login",data={"email":email,"password":pw})["access_token"])
        expiry=(today+timedelta(days=5)).isoformat()
        ids={n:call("POST","/ingredients",201,{"name":n,"storage":"refrigerated","expiry_source":"label","expiry_date":expiry})["id"]
             for n in ("板豆腐","皮蛋","雞蛋")}

        # 只勾板豆腐
        out=call("POST","/recipes/recommendations",data={"servings":2,"count":5,"ingredient_ids":[ids["板豆腐"]]})
        assert titles(out)==["皮蛋豆腐","麻婆豆腐","皮蛋拌菜"]   # 沒用到板豆腐的齊全菜不能排在前面
        d=by(out)
        assert all(i["available"] for i in d["皮蛋豆腐"]["ingredients"]) and d["皮蛋豆腐"]["missing_ingredients"]==[]   # 皮蛋沒勾也算有
        assert d["麻婆豆腐"]["missing_ingredients"]==[pepper]
        filler="用到板豆腐的只有 2 道，其餘為其他推薦"
        assert filler in d["皮蛋拌菜"]["reason"] and filler not in d["皮蛋豆腐"]["reason"]
        # 沒勾＝全部庫存、原本的四組：齊全的兩道在前，缺花椒的在後
        assert titles(call("POST","/recipes/recommendations",data={"servings":2,"count":5}))[-1]=="麻婆豆腐"
        # 主食材的菜夠 count 道：不補其他菜
        assert titles(call("POST","/recipes/recommendations",data={"servings":2,"count":2,"ingredient_ids":[ids["板豆腐"]]}))==["皮蛋豆腐","麻婆豆腐"]

        # 勾板豆腐＋雞蛋：同一組裡用到兩種的排前面；齊全只用一種的，仍在缺料但用兩種的前面
        with transaction() as s:
            s.execute(insert(RecipeCatalog),[entry(4,"豆腐蒸蛋",["板豆腐","雞蛋"]),entry(5,"蛋豆腐羹",["板豆腐","雞蛋",truffle])])
        out=call("POST","/recipes/recommendations",data={"servings":2,"count":5,"ingredient_ids":[ids["板豆腐"],ids["雞蛋"]]})
        assert titles(out)==["豆腐蒸蛋","皮蛋豆腐","蛋豆腐羹","麻婆豆腐","皮蛋拌菜"]

        # 對話：說「我想煮豆腐」→ 板豆腐是主食材（不改表單），皮蛋豆腐齊全排前面
        chat=call("POST","/recipes/chat",data={"servings":2,"count":5,"message":"我想煮豆腐","ingredient_ids":[ids["皮蛋"]]})
        assert "ingredient_ids" not in chat["applied"] and chat["note"].endswith("以你說的豆腐為主（用冰箱的板豆腐）")
        got=titles(chat["recipes"])   # 只說了豆腐：兩道齊全的豆腐菜都只用到一種主食材，先後照原本的組內排序
        assert set(got[:2])=={"豆腐蒸蛋","皮蛋豆腐"} and got[2:4]==["蛋豆腐羹","麻婆豆腐"]
    finally:
        with transaction() as s:
            s.execute(delete(RecipeCatalog).where(RecipeCatalog.source==source))
            uid=s.scalar(text("SELECT id FROM users WHERE email=:e"),{"e":email})
            if uid is not None:
                for stmt in CLEANUP: s.execute(text(stmt),{"uid":uid})
