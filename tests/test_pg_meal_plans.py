"""隔離 PG 完整週晚餐流程；合成 seed，不用外部 AI，不接觸正式資料。"""
import os,secrets
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from backend.kernel.db import database_url, transaction
from backend.main import create_app

pytestmark=pytest.mark.skipif(os.getenv("FRESHCHEF_PG_TEST")!="1",reason="須明確啟用獨立 PostgreSQL 驗收")

def test_weekly_plan_workflow(monkeypatch):
    url=database_url()
    assert (url.host,url.port,url.database,url.username)==("127.0.0.1",5434,"freshchef_test","freshchef_test")
    monkeypatch.setenv("JWT_SECRET_KEY",secrets.token_hex(32))
    tag=secrets.token_hex(8);pw=secrets.token_urlsafe(18)
    emails=[f"plan-{i}-{tag}@example.invalid" for i in range(2)]
    client=TestClient(create_app())
    def call(method,path,status=200,data=None,token=None):
        r=client.request(method,"/api/v1"+path,json=data,headers={"Authorization":"Bearer "+token} if token else {})
        assert r.status_code==status,(method,path,r.status_code,r.text)
        assert r.json()["success"]==(status<400)
        return r.json().get("data")
    try:
        tokens=[]
        for email in emails:
            call("POST","/auth/register",201,{"email":email,"password":pw,"display_name":"驗收"})
            tokens.append(call("POST","/auth/login",data={"email":email,"password":pw})["access_token"])
        u,v=tokens
        path="/meal-plans";request={"budget":1500,"people":2}
        call("POST",path,422,request,u)
        tools=call("GET","/kitchenware",token=u)
        for x in tools:
            if x["name"] in ("炒鍋","電鍋"):
                call("PUT",f"/kitchenware/{x['id']}/ownership",data={"owned":True},token=u)
        call("POST",path,400,{"budget":1.001,"people":2},u)
        call("POST",path,422,{"budget":1,"people":2},u)
        # 只用有據的既有合成 seed；至少有全套報價才可計畫。
        call("POST","/ingredients",201,{"name":"雞蛋","storage":"refrigerated"},u)
        first = verify_w2(client, call, u, v, request, monkeypatch, emails[0])
        for _ in range(29):
            call("POST", path, 201, request, u)
        assert call("GET", f"{path}/{first}", token=u)["id"] == first
        before=call("GET","/ingredients",token=u)
        p=call("POST",path,201,request,u)
        ident=p["id"];route=f"{path}/{ident}"
        history = call("GET", path, token=u)
        assert len(history) == 30 and history[0]["id"] == ident
        assert history == sorted(history, key=lambda row: (row["created_at"], row["id"]), reverse=True)
        assert call("GET", path, token=v) == []
        call("GET", f"{path}/{first}", 404, token=u)
        with transaction() as s:
            assert s.scalar(text("SELECT count(*) FROM weekly_meal_plans WHERE user_id=(SELECT id FROM users WHERE email=:email)"), {"email": emails[0]}) == 30
            assert s.scalar(text("SELECT count(*) FROM weekly_meal_plan_days WHERE plan_id=:id"), {"id": first}) == 0
        assert p["scope"]=="dinner" and p["people"]==2 and len(p["days"])==7 and p["purchases"]
        assert p["estimated_total"]<=1500
        assert call("GET",route,token=u)==p
        call("GET",route,404,token=v)
        x=p["purchases"][0]
        item={k:x[k] for k in ("name","quantity","unit")}
        body={"items":[item]}
        call("POST",route+"/shopping",404,body,v)
        call("POST",route+"/shopping",400,{"items":[item,{"name":"無關測試項目","quantity":1,"unit":"顆"}]},u)
        assert call("GET","/shopping/items",token=u)==[]
        merged=call("POST",route+"/shopping",data=body,token=u)
        assert len(merged)==1
        assert call("POST",route+"/shopping",data=body,token=u)==merged
        assert call("GET","/ingredients",token=u)==before
        assert call("GET","/shopping/items",token=v)==[]
        verify_egg_allergy(call, u, request, monkeypatch)
        # 改變家庭限制及廚具不影響已儲存快照；新計畫則應拒絕無可行條件。
        call("POST","/family/members",201,{"name":"測試","allergens":["鹽"]},u)
        call("POST",path,422,request,u)
        assert call("GET",route,token=u)==p
    finally:
        with transaction() as s:
            for email in emails:
                uid=s.scalar(text("SELECT id FROM users WHERE email=:e"),{"e":email})
                if uid is None:continue
                s.execute(text("DELETE FROM member_food_restrictions WHERE member_id IN (SELECT id FROM family_members WHERE user_id=:uid)"),{"uid":uid})
                s.execute(text("DELETE FROM ingredient_categories WHERE ingredient_id IN (SELECT id FROM ingredients WHERE user_id=:uid)"),{"uid":uid})
                for child in ("recipe_steps","recipe_kitchenware"):
                    s.execute(text(f"DELETE FROM {child} WHERE recipe_id IN (SELECT id FROM recipes WHERE user_id=:uid)"),{"uid":uid})
                for table in ("recipe_ratings","recipe_ingredients","recipes","family_members","weekly_meal_plans","shopping_items","notifications","ingredients","user_kitchenware","user_sessions","password_resets","family_settings"):
                    s.execute(text(f"DELETE FROM {table} WHERE user_id=:uid"),{"uid":uid})
                s.execute(text("DELETE FROM users WHERE id=:uid"),{"uid":uid})

def verify_egg_allergy(call, token, request, monkeypatch):
    from datetime import date, timedelta
    from backend.meal_planning.domain import planner as meal_plan_rules
    from backend.meal_planning.interface import draft_router as weekly

    start = date.today() + timedelta(days=7-date.today().weekday())
    data = dict(request, week_start=start.isoformat())
    safe = [(f"米飯{i}", "炒鍋", [("白米", 90, "克")], ["將白米煮熟。"]) for i in range(7)]
    unsafe = [
        ("炒飯", "炒鍋", [("白米", 90, "克"), ("雞蛋", 1, "顆")], ["炒熟。"]),
        ("拌飯", "炒鍋", [("白米", 90, "克")], ["拌入雞蛋後煮熟。"]),
    ]
    with monkeypatch.context() as patch:
        patch.setattr(weekly, "load_catalog", lambda *args: [])
        patch.setattr(meal_plan_rules, "POOL", safe[:5] + unsafe)
        def draft():
            result = call("POST", "/meal-plans/draft", data=data, token=token)
            return {k: result[k] for k in ("signature", "snapshot")}

        original = draft()
        call("POST", "/family/members", 201, {"name":"測試過敏","allergens":["雞蛋"]}, token)
        call("POST", "/meal-plans/confirm", 422, original, token)
        patch.setattr(meal_plan_rules, "POOL", safe + unsafe)
        ident = call("POST", "/meal-plans/confirm", 201, draft(), token)["id"]
        days = call("GET", f"/meal-plans/{ident}", token=token)["days"]
        assert {day["title"] for day in days} == {row[0] for row in safe}
        assert all("肉品及蛋務必煮熟" in day["steps"][-1] for day in days)


def verify_w2(client, call, u, v, request, monkeypatch, email):
    from datetime import date, timedelta
    monkeypatch.setenv("OLLAMA_MODEL", "")
    monkeypatch.setenv("M6_LOCAL_DEMO", "1")
    # A clean integration DB has no M4 catalog. Load the actual bundled rows for this test.
    from backend.meal_planning.interface import draft_router as weekly
    from scripts.import_curated_recipes import DEFAULT
    import json
    load = weekly.load_catalog
    def fixtures(session, offers, demo):
        rows = load(session, offers, demo)
        if rows:
            return rows
        return [dict(r, tools=r["required_kitchenware"], url=r["source_url"],
                     license=r["source_license"], id=i, demo=demo)
                for i, r in enumerate(json.loads(DEFAULT.read_text(encoding="utf8"))["recipes"], 1)]
    monkeypatch.setattr(weekly, "load_catalog", fixtures)
    start = date.today() + timedelta(days=7-date.today().weekday())
    week = start.isoformat()
    route = "/meal-plans/week/" + week
    draft = "/meal-plans/draft"
    confirm = "/meal-plans/confirm"
    data = dict(request, week_start=week)
    call("POST", draft, 400, {"week_start": week, "people": 2}, u)
    with transaction() as s:
        uid = s.scalar(text("SELECT id FROM users WHERE email=:email"), {"email": email})
        s.execute(text("UPDATE ingredients SET name='地瓜', expiry_date=:day WHERE user_id=:uid"),
                  {"day": start, "uid": uid})
    response = client.post("/api/v1"+draft, json=dict(data, budget=100),
                           headers={"Authorization": "Bearer "+u})
    assert response.status_code == 422 and "預算不足，最低需 NT$" in response.text
    result = call("POST", draft, data=data, token=u)
    days = result["plan"]["days"]
    assert len(days) == 7 and "地瓜" in days[0]["fresh"]
    assert call("GET", route, token=u)["id"] is None
    with transaction() as s:
        assert not s.scalar(text("SELECT count(*) FROM weekly_meal_plans WHERE user_id=:uid"), {"uid": uid})
    body = {k: result[k] for k in ("signature", "snapshot")}
    swap = "/meal-plans/swap"
    call("POST", swap, 400, dict(body, day=3), v)
    call("POST", swap, 400, dict(body, day=8), u)
    changed = call("POST", swap, 200, dict(body, day=3), u)
    revised = changed["plan"]
    assert len({d["title"] for d in days}) == 7
    assert any(d.get("recipe_id") for d in days)
    assert len({d["title"] for d in revised["days"]}) == 7
    assert revised["days"][2]["title"] != days[2]["title"]
    assert revised["days"][:2]+revised["days"][3:] == days[:2]+days[3:]
    assert sum(x["total"] for x in revised["purchases"]) == pytest.approx(revised["estimated_total"])
    assert revised["estimated_total"] <= request["budget"]
    assert call("GET", route, token=u)["id"] is None
    body = {k: changed[k] for k in ("signature", "snapshot")}
    days = revised["days"]
    call("POST", confirm, 400, body, v)
    call("POST", confirm, 400, dict(body, snapshot=body["snapshot"]+" "), u)
    from sqlalchemy import event
    from backend.models import WeeklyMealDay

    def reject_detail(mapper, connection, target):
        if target.day == 4:
            raise RuntimeError("simulated daily insert failure")

    event.listen(WeeklyMealDay, "before_insert", reject_detail)
    try:
        with TestClient(create_app(), raise_server_exceptions=False) as failing:
            response = failing.post("/api/v1"+confirm, json=body,
                                    headers={"Authorization": "Bearer "+u})
            assert response.status_code == 500
    finally:
        event.remove(WeeklyMealDay, "before_insert", reject_detail)
    assert call("GET", route, token=u)["id"] is None
    ident = call("POST", confirm, 201, body, u)["id"]
    assert call("POST", confirm, 201, body, u)["id"] == ident
    assert call("GET", route, token=u)["id"] == ident
    assert call("GET", route, token=v)["id"] is None
    assert call("GET", f"/meal-plans/{ident}", token=u)["days"] == days
    with transaction() as s:
        assert s.scalar(text("SELECT count(*) FROM weekly_meal_plan_days WHERE plan_id=:id"), {"id": ident}) == 7
    rating = f"/meal-plans/{ident}/days/1/rating"
    call("PUT", rating, 404, {"stars":5}, v)
    voted = call("PUT", rating, 200, {"stars":5}, u)
    assert voted["preference_key"] == days[0]["preference_key"]
    assert call("GET", f"/meal-plans/{ident}", token=u)["days"][0]["rating"] == 5
    assert not call("POST", draft, data=data, token=u)["preference_available"]
    preferred = call("POST", draft, data=dict(data, preferences=True), token=u)
    assert preferred["preference_available"]
    assert any(d["rating"] == 5 for d in preferred["plan"]["days"])
    again = call("POST", swap, data=dict(day=3, snapshot=preferred["snapshot"], signature=preferred["signature"]), token=u)
    assert again["preference_available"] and again["plan"]["estimated_total"] <= data["budget"]
    return ident
