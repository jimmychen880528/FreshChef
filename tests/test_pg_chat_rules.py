"""POST /recipes/chat 裡由程式補上的規則（2026-12-31）：只說飲食限制不拒答、有小孩不要辣但照樣請 AI 想菜、不開火要延續、不想去買就只用現有食材（假 LLM，不連網路）。"""
import os, secrets
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text, insert, delete
from backend.main import create_app
from backend.kernel.db import database_url, transaction
from backend.models import RecipeCatalog
from backend.integrations.llm.client import get_llm_client
from backend.recipes.infrastructure.dish_finder import NameFinder, get_dish_finder, get_idea_llm
from backend.recipes.infrastructure.mealdb_source import get_recipe_source
from backend.recipes.infrastructure.web_recipes import get_web_recipe_source
from tests.test_pg_recipe_chat import CLEANUP
from tests.test_pg_recipe_ideas import Llm

pytestmark = pytest.mark.skipif(os.getenv("FRESHCHEF_PG_TEST") != "1", reason="須明確啟用獨立 PostgreSQL 驗收")


def test_rules_added_by_the_program(monkeypatch):
    url = database_url()
    assert (url.host, url.port, url.database, url.username) == ("127.0.0.1", 5434, "freshchef_test", "freshchef_test")
    monkeypatch.setenv("JWT_SECRET_KEY", secrets.token_hex(32)); monkeypatch.setenv("AI_ENABLED", "0")
    tag = secrets.token_hex(8); email = f"rules-{tag}@example.invalid"; pw = secrets.token_urlsafe(18); source = f"test-{tag}"
    app = create_app(); client = TestClient(app); llm = [None]
    app.dependency_overrides[get_llm_client] = lambda: llm[0]
    app.dependency_overrides[get_idea_llm] = lambda: llm[0]
    app.dependency_overrides[get_dish_finder] = lambda: NameFinder()
    app.dependency_overrides[get_recipe_source] = lambda: None
    app.dependency_overrides[get_web_recipe_source] = lambda: None

    def entry(n, title, *foods, steps=("煮熟",)):  # 罕用字菜名，不會和資料庫裡既有的食譜相近
        return dict(source=source, external_id=str(n), source_url="https://example.org/" + tag, source_license="test", title=title,
                    cuisine_tag="台式", tags=[], steps=list(steps), required_kitchenware=[],
                    ingredients=[{"name": f, "quantity": 1, "unit": "份"} for f in foods], servings=2, minutes=10, difficulty="easy")
    with transaction() as s:
        s.execute(insert(RecipeCatalog), [entry(1, "龘靐齉蒸蛋", "雞蛋"), entry(2, "龘靐齉辣炒蛋", "雞蛋", "辣椒"),
                                    entry(3, "龘靐齉炸雞排", "雞胸肉", "麵粉", steps=("裹粉", "下鍋油炸")), entry(4, "龘靐齉白斬雞", "雞胸肉"),
                                    entry(5, "龘靐齉清蒸鱸魚", "鱸魚"), entry(6, "龘靐齉蝦仁炒蛋", "蝦仁", "雞蛋")])

    def call(method, path, status=200, data=None, token=None):
        r = client.request(method, "/api/v1" + path, json=data, headers={"Authorization": "Bearer " + token} if token else {})
        assert r.status_code == status, (method, path, r.status_code, r.text)
        return r.json().get("data")

    def ask(message, wish, thought, history=()):
        llm[0] = Llm(wish, thought)
        out = call("POST", "/recipes/chat", data={"servings": 2, "count": 3, "message": message, "history": list(history)}, token=u)
        return out, {r["title"] for r in out["recipes"]}
    try:
        call("POST", "/auth/register", 201, {"email": email, "password": pw, "display_name": "驗收"})
        u = call("POST", "/auth/login", data={"email": email, "password": pw})["access_token"]
        # n29：只說了飲食限制（AI 也說不是在講食物）：照素食給一般推薦，不是「我只能幫你找食譜」
        out, titles = ask("我弟吃素，但蛋跟牛奶可以", {}, {"food": False})
        assert not out["note"].startswith("我只能幫你找食譜") and out["recipes"] and "素" in out["understood"]
        # 真的離題照樣拒答
        out, titles = ask("幫我寫一封請假信", {}, {"food": False})
        assert titles == set() and out["note"].startswith("我只能幫你找食譜")
        # n27：有小孩 → 不要辣；規則自己加的「辣」不擋 AI 想菜
        out, titles = ask("一歲半的可以跟我們一起吃的", {}, {"dishes": ["龘靐齉蒸蛋", "龘靐齉辣炒蛋"]})
        assert len(llm[0].asked) == 1 and "龘靐齉蒸蛋" in titles and "龘靐齉辣炒蛋" not in titles
        # v12：瓦斯沒了之後問「那有什麼可以做」：照樣只找涼拌（AI 這句沒寫）
        out, _ = ask("那有什麼可以做", {"keywords_zh": ["雞腿"]}, {"dishes": []}, history=["想吃雞腿", "瓦斯剛好沒了"])
        assert "涼拌" in out["understood"]
        # 使用者實測：「但是我不想額外去買食材」→ 只給食材齊全的菜，「AI 理解為」看得出來
        out, _ = ask("但是我不想額外去買食材", {}, {"dishes": []}, history=["想吃溫暖的", "不要酸菜", "不要蜆"])
        assert "只用現有食材" in out["understood"]
        assert all(i["available"] for r in out["recipes"] for i in r["ingredients"])
        # 2027-01-01：「不能吃海鮮但魚可以」只放寬忌口的魚，畫面寫出來；過敏照擋
        out, titles = ask("想吃魚", {"keywords_zh": ["魚"]}, {"dishes": []}, history=["不能吃海鮮但魚可以"])
        assert "龘靐齉清蒸鱸魚" in titles and "不吃海鮮（魚可以）" in out["understood"]
        out, titles = ask("想吃蝦", {"keywords_zh": ["蝦仁"]}, {"dishes": []}, history=["不能吃海鮮但魚可以"])
        assert "龘靐齉蝦仁炒蛋" not in titles
        out, titles = ask("想吃魚", {"keywords_zh": ["魚"]}, {"dishes": []}, history=["對海鮮過敏但魚可以"])
        assert "龘靐齉清蒸鱸魚" not in titles
        # 過敏打錯字：「雞旦」另外擋雞蛋，畫面說明
        out, titles = ask("想吃蛋", {"keywords_zh": ["雞蛋"]}, {"dishes": []}, history=["我對雞旦過敏"])
        assert "龘靐齉蒸蛋" not in titles and "對雞蛋過敏（你打的是「雞旦」）" in out["understood"]
        assert {"allergy:雞旦", "allergy:雞蛋"} <= set(out["diets"])
        # jim #21：在減肥 → 少油少鹽，不給炸雞排
        out, titles = ask("我在減肥，想吃雞", {"keywords_zh": ["雞"]}, {"dishes": []})
        assert "少油少鹽" in out["understood"] and "龘靐齉炸雞排" not in titles and "龘靐齉白斬雞" in titles
        # jim #18：一家五口是 5 人份
        out, _ = ask("我們一家五口，想吃雞", {"keywords_zh": ["雞"]}, {"dishes": []})
        assert out["applied"]["servings"] == 5
        llm[0] = None  # AI 不能用、走一般推薦時也要寫出來
        out = call("POST", "/recipes/chat", data={"servings": 2, "count": 3, "message": "今天好累，不想額外去買食材", "history": []}, token=u)
        assert "只用現有食材" in out["understood"]
        out = call("POST", "/recipes/chat", data={"servings": 2, "count": 3, "message": "我們一家五口", "history": []}, token=u)
        assert out["applied"]["servings"] == 5 and "5 人份" in out["understood"]
    finally:
        with transaction() as s:
            s.execute(delete(RecipeCatalog).where(RecipeCatalog.source == source))
            uid = s.scalar(text("SELECT id FROM users WHERE email=:e"), {"e": email})
            if uid is not None:
                for stmt in CLEANUP: s.execute(text(stmt), {"uid": uid})
