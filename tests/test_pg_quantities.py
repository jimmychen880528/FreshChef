"""隔離 PostgreSQL（只允許 5434/freshchef_test）：食材數量欄位、食譜依人數換算份量（推薦／對話／詳細／日記／採買）。"""
import os,secrets,uuid
from datetime import timedelta
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text,insert,delete
from backend.main import create_app
from backend.db import database_url,transaction
from backend.inventory_rules import today_tw
from backend.models import RecipeCatalog
from backend.llm_client import get_llm_client
from backend.recipe_sources import get_recipe_source

pytestmark=pytest.mark.skipif(os.getenv("FRESHCHEF_PG_TEST")!="1",reason="須明確啟用獨立 PostgreSQL 驗收")

CLEANUP=("DELETE FROM ingredient_usage_logs WHERE user_id=:uid","DELETE FROM cooking_history WHERE user_id=:uid",
         "DELETE FROM shopping_items WHERE user_id=:uid",
         "DELETE FROM recipe_kitchenware WHERE recipe_id IN (SELECT id FROM recipes WHERE user_id=:uid)",
         "DELETE FROM recipe_steps WHERE recipe_id IN (SELECT id FROM recipes WHERE user_id=:uid)",
         "DELETE FROM recipe_ingredients WHERE user_id=:uid","DELETE FROM recipes WHERE user_id=:uid",
         "DELETE FROM recipe_recommendations WHERE user_id=:uid","DELETE FROM notifications WHERE user_id=:uid",
         "DELETE FROM ingredient_categories WHERE ingredient_id IN (SELECT id FROM ingredients WHERE user_id=:uid)",
         "DELETE FROM ingredients WHERE user_id=:uid","DELETE FROM user_sessions WHERE user_id=:uid",
         "DELETE FROM family_settings WHERE user_id=:uid","DELETE FROM users WHERE id=:uid")

def test_quantities(monkeypatch):
    url=database_url()
    assert (url.host,url.port,url.database,url.username)==("127.0.0.1",5434,"freshchef_test","freshchef_test")
    monkeypatch.setenv("JWT_SECRET_KEY",secrets.token_hex(32));monkeypatch.setenv("AI_ENABLED","0")
    tag=secrets.token_hex(6);pw=secrets.token_urlsafe(18);email=f"qty-{tag}@example.invalid";source=f"test-{tag}"
    egg,tomato,tofu,herb=(f"{x}-{tag}" for x in ("蛋","番茄","豆腐","香菜"))
    app=create_app();client=TestClient(app);today=today_tw()
    app.dependency_overrides[get_llm_client]=lambda:None
    app.dependency_overrides[get_recipe_source]=lambda:None
    def call(method,path,status=200,data=None,token=None):
        r=client.request(method,"/api/v1"+path,json=data,headers={"Authorization":"Bearer "+token} if token else {})
        assert r.status_code==status,(method,path,r.status_code,r.text)
        return r.json().get("data") if status<400 else r.json()
    with transaction() as s:
        s.execute(insert(RecipeCatalog),[dict(source=source,external_id="1",source_url="https://example.org/"+tag,source_license="test",
            title=f"番茄豆腐蛋-{tag}",cuisine_tag="測試",tags=[],steps=["煮熟"],required_kitchenware=[],servings=2,minutes=10,difficulty="easy",
            ingredients=[{"name":egg,"quantity":3,"unit":"顆"},{"name":tomato,"quantity":150,"unit":"克"},
                         {"name":tofu,"quantity":1,"unit":"塊"},{"name":herb,"quantity":1,"unit":"適量"},
                         {"name":"鹽","quantity":1,"unit":"適量"}])])
    try:
        call("POST","/auth/register",201,{"email":email,"password":pw,"display_name":"驗收"})
        u=call("POST","/auth/login",data={"email":email,"password":pw})["access_token"]
        base={"name":egg,"storage":"refrigerated","expiry_source":"label","expiry_date":(today+timedelta(days=2)).isoformat()}

        # 1. 食材數量：選填、JSON 數字、成對驗證（400）、PATCH 清除
        food=call("POST","/ingredients",201,{**base,"quantity":12.5,"unit":"顆"},u)
        assert (food["quantity"],food["unit"])==(12.5,"顆")
        plain=call("POST","/ingredients",201,{**base,"name":"無數量-"+tag},u)
        assert (plain["quantity"],plain["unit"])==(None,None)
        for bad in ({"quantity":2},{"unit":"顆"},{"quantity":0,"unit":"顆"},{"quantity":100001,"unit":"顆"},{"quantity":"2","unit":"顆"}):
            assert call("POST","/ingredients",400,{**base,**bad},u)["error"]["code"]=="VALIDATION_ERROR"
            assert call("PATCH",f"/ingredients/{food['id']}",400,bad,u)["error"]["code"]=="VALIDATION_ERROR"
        assert call("PATCH",f"/ingredients/{food['id']}",400,{"quantity":None},u)["error"]["code"]=="VALIDATION_ERROR"
        got=call("PATCH",f"/ingredients/{plain['id']}",data={"quantity":100000,"unit":"克"},token=u)
        assert (got["quantity"],got["unit"])==(100000,"克")
        assert call("GET",f"/ingredients/{plain['id']}",token=u)["quantity"]==100000
        got=call("PATCH",f"/ingredients/{plain['id']}",data={"quantity":None,"unit":None},token=u)
        assert (got["quantity"],got["unit"])==(None,None)
        listed={r["id"]:r for r in call("GET","/ingredients",token=u)}
        assert (listed[food["id"]]["quantity"],listed[food["id"]]["unit"])==(12.5,"顆") and listed[plain["id"]]["quantity"] is None
        call("DELETE",f"/ingredients/{plain['id']}",token=u)

        # 2. 推薦：原 2 人份 → 4 人份加倍；適量不換算且 quantity 為 null；詳細與推薦相同
        def mine(recipes):
            return next(r for r in recipes if r["title"]==f"番茄豆腐蛋-{tag}")
        def amounts(r):
            return [(i["quantity"],i["unit"]) for i in r["ingredients"]]
        four=mine(call("POST","/recipes/recommendations",data={"servings":4,"count":5},token=u))
        assert (four["servings"],four["base_servings"])==(4,2)
        assert amounts(four)==[(6,"顆"),(300,"克"),(2,"塊"),(None,"適量"),(None,"適量")]
        detail=call("GET",f"/recipes/{four['id']}",token=u)
        assert detail=={k:v for k,v in four.items() if k not in ("reason","source","source_url","ranked_by")}
        three=mine(call("POST","/recipes/recommendations",data={"servings":3,"count":5},token=u))
        assert amounts(three)[:3]==[(4.5,"顆"),(225,"克"),(1.5,"塊")] and three["base_servings"]==2

        # 3. 對話推薦（AI 停用 → 一般推薦）同樣換算
        chat=call("POST","/recipes/chat",data={"servings":4,"count":5,"message":"隨便"},token=u)
        assert amounts(mine(chat["recipes"]))[:3]==[(6,"顆"),(300,"克"),(2,"塊")]

        # 4. 採買：缺料的「適量」由使用者給數量（不可送 null）；換算後的數量可加入
        shop=call("POST","/shopping/from-recipe",data={"recipe_id":four["id"],"items":[
            {"name":tofu,"quantity":2,"unit":"塊"},{"name":herb,"quantity":1,"unit":"適量"}]},token=u)
        assert sorted((i["name"],i["quantity"],i["unit"]) for i in shop)==sorted([(tofu,2.0,"塊"),(herb,1.0,"適量")])
        call("POST","/shopping/from-recipe",400,{"recipe_id":four["id"],"items":[{"name":herb,"quantity":None,"unit":"適量"}]},u)

        # 5. 完成料理不受影響，日記數量與推薦一致
        done=call("POST",f"/recipes/{four['id']}/complete",data={"request_id":str(uuid.uuid4()),
                  "consumptions":[{"ingredient_id":food["id"],"stock_status":"remaining"}]},token=u)
        assert done["updated_ingredients"][0]["quantity"]==12.5
        assert call("GET","/recipes/history",token=u)[0]["ingredients"]==detail["ingredients"]
    finally:
        with transaction() as s:
            s.execute(delete(RecipeCatalog).where(RecipeCatalog.source==source))
            uid=s.scalar(text("SELECT id FROM users WHERE email=:e"),{"e":email})
            if uid is not None:
                for stmt in CLEANUP: s.execute(text(stmt),{"uid":uid})
