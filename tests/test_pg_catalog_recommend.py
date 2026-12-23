"""隔離 PostgreSQL：AI 停用時由 recipe_catalog 推薦 → 四組排序與缺廚具提醒 → 過敏排除 → 完成料理。只允許 5434/freshchef_test。

測試自己插入兩筆 catalog（食材名稱帶亂數標籤，既有 catalog 不會比對到），結束時刪除。
"""
import os,secrets,uuid
from datetime import timedelta
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text,insert,delete
from backend.main import create_app
from backend.db import database_url,transaction
from backend.inventory_rules import today_tw
from backend.models import RecipeCatalog
from backend.recipe_rules import CATALOG_MODEL,CATALOG_NOTE

pytestmark=pytest.mark.skipif(os.getenv("FRESHCHEF_PG_TEST")!="1",reason="須明確啟用獨立 PostgreSQL 驗收")

def test_catalog_recommendation_workflow(monkeypatch):
    url=database_url()
    assert (url.host,url.port,url.database,url.username)==("127.0.0.1",5434,"freshchef_test","freshchef_test")
    monkeypatch.setenv("JWT_SECRET_KEY",secrets.token_hex(32));monkeypatch.setenv("AI_ENABLED","0")
    tag=secrets.token_hex(6);pw=secrets.token_urlsafe(18)
    email=f"catalog-{tag}@example.invalid";source=f"test-{tag}"
    egg,nut=f"蛋-{tag}",f"花生-{tag}"
    client=TestClient(create_app());today=today_tw()
    def call(method,path,status=200,data=None,token=None):
        r=client.request(method,"/api/v1"+path,json=data,headers={"Authorization":"Bearer "+token} if token else {})
        assert r.status_code==status,(method,path,r.status_code,r.text)
        return r.json().get("data")
    def entry(n,title,names,tags,tool="炒鍋"):
        return dict(source=source,external_id=str(n),source_url="https://example.org/"+tag,source_license="test",
                    title=title,cuisine_tag="測試",tags=tags,steps=["加熱煮熟"],required_kitchenware=[tool],
                    ingredients=[{"name":x,"quantity":2,"unit":"顆"} for x in names]+[{"name":"鹽","quantity":1,"unit":"適量"}],
                    servings=2,minutes=None,difficulty="easy")
    with transaction() as s:
        s.execute(insert(RecipeCatalog),[entry(1,f"炒蛋-{tag}",[egg],[]),
                                         entry(2,f"花生蛋-{tag}",[egg,"花生"],["過敏原:花生"]),
                                         entry(3,f"蒸蛋-{tag}",[egg],[],tool="電鍋")])
    try:
        call("POST","/auth/register",201,{"email":email,"password":pw,"display_name":"驗收"})
        u=call("POST","/auth/login",data={"email":email,"password":pw})["access_token"]
        food=call("POST","/ingredients",201,{"name":egg,"storage":"refrigerated",
                  "expiry_date":(today+timedelta(days=2)).isoformat(),"expiry_source":"label"},u)["id"]
        data={"servings":2,"count":5}
        titles=lambda recipes:sorted(r["title"] for r in recipes if r["title"].endswith(tag))
        ordered=lambda recipes:[r["title"].rsplit("-",1)[0] for r in recipes if r["title"].endswith(tag)]
        tools={t["name"]:t["id"] for t in call("GET","/kitchenware",token=u)}

        # 沒有任何廚具：三道都列出（缺廚具不排除）；食材齊全的兩道在前，缺花生的在後。
        recipes=call("POST","/recipes/recommendations",data=data,token=u)
        assert titles(recipes)==sorted([f"炒蛋-{tag}",f"花生蛋-{tag}",f"蒸蛋-{tag}"])
        assert ordered(recipes)[2]=="花生蛋"
        by_title={r["title"].rsplit("-",1)[0]:r for r in recipes if r["title"].endswith(tag)}
        assert by_title["花生蛋"]["missing_ingredients"]==["花生"] and by_title["炒蛋"]["missing_ingredients"]==[]
        mine=by_title["炒蛋"]
        assert mine["missing_kitchenware"]==["炒鍋"] and mine["warnings"][-1]=="需要：炒鍋（你目前沒有）"
        assert "minutes" not in mine and CATALOG_NOTE in mine["warnings"]
        assert mine["ingredients"][0]=={"ingredient_id":food,"name":egg,"quantity":2.0,"unit":"顆","available":True,"in_stock_unselected":False}
        assert mine["ingredients"][1]["ingredient_id"] is None and mine["ingredients"][1]["available"] is True
        # 推薦回應多了 reason／source／source_url（不存資料庫），其餘欄位與 GET /recipes/{id} 相同。
        assert mine["reason"]==f"用掉 2 天後到期的{egg}；食材齊全；需要：炒鍋（你目前沒有）" and mine["source"]==CATALOG_MODEL and mine["source_url"] is None and mine["ranked_by"]=="rule"
        mine={**{k:v for k,v in mine.items() if k not in ("reason","source","source_url","ranked_by","cuisine","preferences")},"ingredients":[{k:v for k,v in i.items() if k!="in_stock_unselected"} for i in mine["ingredients"]]}
        assert call("GET",f"/recipes/{mine['id']}",token=u)==mine
        with transaction() as s:
            models=set(s.scalars(text("SELECT model FROM recipe_recommendations WHERE user_id=(SELECT id FROM users WHERE email=:e)"),{"e":email}))
        assert models=={CATALOG_MODEL}

        # 擁有炒鍋與電鍋，但只勾選電鍋：1) 蒸蛋（食材、廚具都齊全）2) 炒蛋（炒鍋未勾選）3) 花生蛋（缺食材也缺廚具）。
        # primary_ingredient_id 仍被接受但完全忽略（指向不存在的 ID 也不會報錯）。
        for name in ("炒鍋","電鍋"): call("PUT",f"/kitchenware/{tools[name]}/ownership",data={"owned":True},token=u)
        picked=call("POST","/recipes/recommendations",data={**data,"kitchenware_ids":[tools["電鍋"]],"primary_ingredient_id":2**62},token=u)
        assert ordered(picked)==["蒸蛋","炒蛋","花生蛋"]
        fry=next(r for r in picked if r["title"]==f"炒蛋-{tag}")
        assert fry["missing_kitchenware"]==["炒鍋"] and fry["warnings"][-1]=="需要：炒鍋（未勾選）"
        assert next(r for r in picked if r["title"]==f"蒸蛋-{tag}")["missing_kitchenware"]==[]
        assert call("GET",f"/recipes/{fry['id']}",token=u)=={**{k:v for k,v in fry.items() if k not in ("reason","source","source_url","ranked_by","cuisine","preferences")},"ingredients":[{k:v for k,v in i.items() if k!="in_stock_unselected"} for i in fry["ingredients"]]}

        # 過敏排除：成員對花生過敏 →「花生蛋」不再出現（食材與 catalog 過敏原標籤都會比對）。
        member=call("POST","/family/members",201,{"name":"過敏測試","allergens":["花生"]},u)
        assert titles(call("POST","/recipes/recommendations",data=data,token=u))==sorted([f"炒蛋-{tag}",f"蒸蛋-{tag}"])
        assert titles(call("POST","/recipes/recommendations",data={**data,"allow_missing":False},token=u))==sorted([f"炒蛋-{tag}",f"蒸蛋-{tag}"])

        # 接著完成料理：用掉雞蛋，日記出現這道菜。
        payload={"request_id":str(uuid.uuid4()),"consumptions":[{"ingredient_id":food,"stock_status":"depleted"}]}
        result=call("POST",f"/recipes/{mine['id']}/complete",data=payload,token=u)
        assert [(r["id"],r["stock_status"]) for r in result["updated_ingredients"]]==[(food,"depleted")]
        # 已擁有炒鍋，詳細／日記依推薦當時（未勾選）重算 missing_kitchenware，仍與推薦回應一致。
        assert call("GET", "/recipes/history", token=u) == [{**mine, "missing_kitchenware": [], "cooked": True}]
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
