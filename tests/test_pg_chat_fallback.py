"""POST /recipes/chat（不開 AI）：說了 5 個不要又有小孩（程式再加「辣」）不會 500；想吃的找不到、改給一般推薦時，時間上限與不開火照樣守住。"""
import os, secrets
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text, insert, delete
from backend.main import create_app
from backend.kernel.db import database_url, transaction
from backend.models import RecipeCatalog
from backend.integrations.llm.client import get_llm_client
from backend.recipes.infrastructure.dish_finder import get_dish_finder, get_idea_llm
from backend.recipes.infrastructure.mealdb_source import get_recipe_source
from backend.recipes.infrastructure.web_recipes import get_web_recipe_source
from tests.test_pg_recipe_chat import CLEANUP

pytestmark = pytest.mark.skipif(os.getenv("FRESHCHEF_PG_TEST") != "1", reason="須明確啟用獨立 PostgreSQL 驗收")


def test_many_avoids_and_general_fallback_keep_every_limit(monkeypatch):
    url = database_url()
    assert (url.host, url.port, url.database, url.username) == ("127.0.0.1", 5434, "freshchef_test", "freshchef_test")
    monkeypatch.setenv("JWT_SECRET_KEY", secrets.token_hex(32)); monkeypatch.setenv("AI_ENABLED", "0")
    tag = secrets.token_hex(8); email = f"fallback-{tag}@example.invalid"; pw = secrets.token_urlsafe(18); source = f"test-{tag}"
    app = create_app(); client = TestClient(app)
    for dep in (get_llm_client, get_idea_llm, get_dish_finder, get_recipe_source, get_web_recipe_source):
        app.dependency_overrides[dep] = lambda: None

    def entry(n, title, minutes, *foods):
        return dict(source=source, external_id=str(n), source_url="https://example.org/" + tag, source_license="test", title=title,
                    cuisine_tag="台式", tags=[], steps=["煮熟"], required_kitchenware=[], servings=2, minutes=minutes, difficulty="easy",
                    ingredients=[{"name": f, "quantity": 1, "unit": "份"} for f in foods])
    with transaction() as s:
        s.execute(insert(RecipeCatalog), [entry(1, "涼拌豆腐", 5, "豆腐"), entry(2, "紅燒豆腐", 90, "豆腐"), entry(3, "麻婆豆腐", 20, "豆腐", "辣椒")])

    def call(method, path, status=200, data=None, token=None):
        r = client.request(method, "/api/v1" + path, json=data, headers={"Authorization": "Bearer " + token} if token else {})
        assert r.status_code == status, (method, path, r.status_code, r.text)
        return r.json().get("data")

    def ask(message, history=(), count=10):
        return call("POST", "/recipes/chat", data={"servings": 2, "count": count, "message": message, "history": list(history)}, token=u)
    try:
        call("POST", "/auth/register", 201, {"email": email, "password": pw, "display_name": "驗收"})
        u = call("POST", "/auth/login", data={"email": email, "password": pw})["access_token"]
        # 5 個不要＋有小孩（加上辣）＝6 個：不是 500，6 個都擋
        out = ask("不要雞肉、不要牛肉、不要蝦、不要蛋、不要香菜，家裡有3歲小孩")
        names = lambda r: r["title"] + "、".join(i["name"] for i in r["ingredients"])
        assert not any(w in names(r) for r in out["recipes"] for w in ("雞肉", "牛肉", "蝦", "蛋", "香菜", "辣"))
        # 一句話說了 6 個不要，第 6 個也要擋
        out = ask("不要雞肉、不要牛肉、不要蝦、不要蛋、不要香菜、不要辣椒，想吃豆腐")
        assert "麻婆豆腐" not in {r["title"] for r in out["recipes"]} and "不要辣椒" in out["understood"]
        # 想吃的找不到 → 一般推薦：30 分鐘的上限照樣有效
        out = ask("想吃龘靐齉，30分鐘內")
        assert "一般推薦" in out["note"] and out["recipes"]
        assert all(r["minutes"] is None or r["minutes"] <= 30 for r in out["recipes"]) and "紅燒豆腐" not in {r["title"] for r in out["recipes"]}
        # 瓦斯沒了之後想吃的找不到 → 一般推薦也只給涼拌、沙拉
        out = ask("想吃龘靐齉", history=["瓦斯剛好沒了"])
        assert all("涼拌" in r["title"] or "沙拉" in r["title"] for r in out["recipes"])
    finally:
        with transaction() as s:
            s.execute(delete(RecipeCatalog).where(RecipeCatalog.source == source))
            uid = s.scalar(text("SELECT id FROM users WHERE email=:e"), {"e": email})
            if uid is not None:
                for stmt in CLEANUP: s.execute(text(stmt), {"uid": uid})
