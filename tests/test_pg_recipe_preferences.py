"""隔離 PG 驗收：會員隔離、星等修改、日記、同一道跨快照與週餐同步。
先 upgrade head 並 seed 隔離測試庫（5434/freshchef_test）；不匯入整個目錄也可測。
"""
import os
import secrets
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from backend.kernel.db import transaction, database_url
from backend.main import create_app
from backend.models import RecipeCatalog

pytestmark=pytest.mark.skipif(os.getenv("FRESHCHEF_PG_TEST")!="1",reason="須明確啟用隔離 PostgreSQL 驗收")


def test_rating_round_trip(monkeypatch):
    url=database_url()
    assert (url.host,url.port,url.database,url.username)==("127.0.0.1",5434,"freshchef_test","freshchef_test")
    monkeypatch.setenv("JWT_SECRET_KEY",secrets.token_hex(32))
    monkeypatch.setenv("AI_ENABLED","0")
    tag=secrets.token_hex(8)
    emails=[f"rating-{i}-{tag}@example.invalid" for i in range(2)]
    source="rating-test-"+tag
    with transaction() as s:
        r=RecipeCatalog(source=source,external_id="one",source_url="https://example.invalid",source_license="test",
            title="驗收高麗菜"+tag,cuisine_tag="台式",tags=[],ingredients=[{"name":"高麗菜","quantity":100,"unit":"克"}],
            steps=["炒熟"],required_kitchenware=["炒鍋"],servings=1,minutes=10,difficulty="easy")
        s.add(r);s.flush();catalog_id=r.id
    client=TestClient(create_app())
    def call(method,path,data=None,token=None,status=200):
        res=client.request(method,"/api/v1"+path,json=data,headers={"Authorization":"Bearer "+token} if token else {})
        assert res.status_code==status,res.text
        return res.json().get("data")
    try:
        tokens=[]
        pw=secrets.token_urlsafe(18)
        for email in emails:
            call("POST","/auth/register",{"email":email,"display_name":"測試","password":pw},status=201)
            tokens.append(call("POST","/auth/login",{"email":email,"password":pw})["access_token"])
        u,v=tokens
        endpoint=f"/recipe-catalog/{catalog_id}/rating"
        call("PUT",endpoint,{"stars":6},u,400)
        result=call("PUT",endpoint,{"stars":5},u)
        rid=result["recipe_id"]
        assert call("GET",f"/recipes/{rid}",token=u)["rating"]==5
        call("PUT",f"/recipes/{rid}/rating",{"stars":1},v,404)
        assert call("GET","/recipes/history",token=v)==[]
        h=call("GET","/recipes/history",token=u)
        assert len(h)==1 and h[0]["rating"]==5 and not h[0]["cooked"]
        assert call("PUT",f"/recipes/{rid}/rating",{"stars":2},u)["recipe_id"]==rid
        assert call("PUT",endpoint,{"stars":4},u)["recipe_id"]==rid
        assert call("GET","/recipes/history",token=u)[0]["rating"]==4
        row=call("GET","/recipe-catalog?q="+tag,token=u)[0]
        assert row["rating"]==4 and row["id"]==catalog_id
        assert call("GET","/recipe-catalog?q="+tag,token=v)[0]["rating"] is None
        # M4 正式依賴已連接 M5 的真實會員偏好，不再使用空資料替身。
        from backend.recipes.application.preferences import get_preference_reader
        from backend.recipes.application.candidates import preferences_for
        with transaction() as s:
            uid=s.scalar(text("SELECT id FROM users WHERE email=:e"),{"e":emails[0]})
            other=s.scalar(text("SELECT id FROM users WHERE email=:e"),{"e":emails[1]})
            reader=get_preference_reader()
            prefs=preferences_for(s,uid,{"apply_preferences":True},reader)
            assert prefs.star({"preference_key":result["preference_key"]})==4
            assert preferences_for(s,uid,{"apply_preferences":False},reader) is None
            assert reader.load(s,other).empty
        tools=call("GET","/kitchenware",token=u)
        pan=next(t for t in tools if t["name"]=="炒鍋")
        call("PUT",f"/kitchenware/{pan['id']}/ownership",{"owned":True},u)
        preview=call("POST","/meal-plans/preference-preview",{"people":2},u)
        assert len(preview)==7 and preview[0]["catalog_id"]==catalog_id and preview[0]["rating"]==4
        plan=call("POST","/meal-plans",{"budget":1500,"people":2},u,201)
        day=next(d for d in plan["days"] if d["preference_key"]==result["preference_key"])
        rate_path=f"/meal-plans/{plan['id']}/days/{day['day']}/rating"
        call("PUT",rate_path,{"stars":1},v,404)
        assert call("PUT",rate_path,{"stars":3},u)["recipe_id"]==rid
        assert call("GET",f"/recipes/{rid}",token=u)["rating"]==3
    finally:
        with transaction() as s:
            for email in emails:
                uid=s.scalar(text("SELECT id FROM users WHERE email=:e"),{"e":email})
                if uid is None:continue
                for t in ("recipe_ratings","recipe_ingredients","cooking_history","recipes","recipe_recommendations","weekly_meal_plans",
                          "shopping_items","notifications","user_kitchenware","user_sessions","password_resets","family_settings"):
                    if t=="recipe_ingredients":
                        s.execute(text("DELETE FROM recipe_steps WHERE recipe_id IN (SELECT id FROM recipes WHERE user_id=:u)"),{"u":uid})
                        s.execute(text("DELETE FROM recipe_kitchenware WHERE recipe_id IN (SELECT id FROM recipes WHERE user_id=:u)"),{"u":uid})
                    s.execute(text(f"DELETE FROM {t} WHERE user_id=:u"),{"u":uid})
                s.execute(text("DELETE FROM users WHERE id=:u"),{"u":uid})
            s.execute(text("DELETE FROM recipe_catalog WHERE source=:s"),{"s":source})
