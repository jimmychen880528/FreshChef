"""隔離 PostgreSQL：AI 停用（catalog 模式）時勾選少油少鹽只保留判定為少油少鹽的食譜。只允許 5434/freshchef_test。

測試自己插入兩筆 catalog（食材名稱帶亂數標籤，既有 catalog 不會比對到），結束時刪除。
"""
import os,secrets
from datetime import timedelta
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text,insert,delete
from backend.main import create_app
from backend.kernel.db import database_url, transaction
from backend.kernel.clock import today_tw
from backend.models import RecipeCatalog

pytestmark=pytest.mark.skipif(os.getenv("FRESHCHEF_PG_TEST")!="1",reason="須明確啟用獨立 PostgreSQL 驗收")

def test_low_oil_low_salt_filter(monkeypatch):
    url=database_url()
    assert (url.host,url.port,url.database,url.username)==("127.0.0.1",5434,"freshchef_test","freshchef_test")
    monkeypatch.setenv("JWT_SECRET_KEY",secrets.token_hex(32));monkeypatch.setenv("AI_ENABLED","0")
    tag=secrets.token_hex(6);pw=secrets.token_urlsafe(18)
    email=f"health-{tag}@example.invalid";source=f"test-{tag}";food=f"菇-{tag}"
    client=TestClient(create_app());today=today_tw()
    def call(method,path,status=200,data=None,token=None):
        r=client.request(method,"/api/v1"+path,json=data,headers={"Authorization":"Bearer "+token} if token else {})
        assert r.status_code==status,(method,path,r.status_code,r.text)
        return r.json().get("data")
    def entry(n,title,seasoning,steps=("加熱煮熟",)):
        return dict(source=source,external_id=str(n),source_url="https://example.org/"+tag,source_license="test",
                    title=title,cuisine_tag="測試",tags=[],steps=list(steps),required_kitchenware=[],servings=2,minutes=None,
                    ingredients=[{"name":food,"quantity":200,"unit":"克"},*seasoning],difficulty="easy")
    with transaction() as s:
        s.execute(insert(RecipeCatalog),[
            entry(1,f"清炒菇-{tag}",[{"name":"橄欖油","quantity":10,"unit":"毫升"},{"name":"鹽","quantity":2,"unit":"克"}]),
            entry(2,f"重鹹菇-{tag}",[{"name":"醬油","quantity":4,"unit":"大匙"}]),
            entry(3,f"炸菇-{tag}",[{"name":"鹽","quantity":1,"unit":"克"}],steps=("下鍋油炸至金黃",))])
    try:
        call("POST","/auth/register",201,{"email":email,"password":pw,"display_name":"驗收"})
        u=call("POST","/auth/login",data={"email":email,"password":pw})["access_token"]
        call("POST","/ingredients",201,{"name":food,"storage":"refrigerated",
             "expiry_date":(today+timedelta(days=2)).isoformat(),"expiry_source":"label"},u)
        mine=lambda recipes:sorted(r["title"].rsplit("-",1)[0] for r in recipes if r["title"].endswith(tag))
        data={"servings":2,"count":5}
        assert mine(call("POST","/recipes/recommendations",data=data,token=u))==sorted(["清炒菇","重鹹菇","炸菇"])
        # 重鹹菇：醬油 60 毫升 × 15% ÷ 2 人 ≈ 4.5 克鹽；炸菇：有油炸步驟。
        assert mine(call("POST","/recipes/recommendations",data={**data,"low_oil_low_salt":True},token=u))==["清炒菇"]
        with transaction() as s:
            s.execute(delete(RecipeCatalog).where(RecipeCatalog.source==source,RecipeCatalog.external_id=="1"))
        # 篩完沒有符合的食譜：回傳空清單（200），不是錯誤。
        assert mine(call("POST","/recipes/recommendations",data={**data,"low_oil_low_salt":True},token=u))==[]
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
