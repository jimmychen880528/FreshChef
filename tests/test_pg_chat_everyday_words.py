"""POST /recipes/chat（不開 AI）讀口語（2027-01-01 口語盤點 #17、#19、#20、#25、#27、#28、#30、#31）：
只有電鍋 → 只推薦用得到的廚具都在裡面的菜；不想洗太多鍋子 → 一鍋到底的排前面；錯字問「你是說…嗎？」；
過敏的錯字照原字留著、另外加上改好的字；時間上限延續到下一句；可以缺料、有小孩、三菜一湯、快過期的寫在「我理解為」。"""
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


def test_everyday_words(monkeypatch):
    url = database_url()
    assert (url.host, url.port, url.database, url.username) == ("127.0.0.1", 5434, "freshchef_test", "freshchef_test")
    monkeypatch.setenv("JWT_SECRET_KEY", secrets.token_hex(32)); monkeypatch.setenv("AI_ENABLED", "0")
    tag = secrets.token_hex(8); email = f"everyday-{tag}@example.invalid"; pw = secrets.token_urlsafe(18); source = f"test-{tag}"
    app = create_app(); client = TestClient(app)
    for dep in (get_llm_client, get_idea_llm, get_dish_finder, get_recipe_source, get_web_recipe_source):
        app.dependency_overrides[dep] = lambda: None
    word = "龘" + tag[:4]  # 只有這次插入的菜有的字，關鍵字只會找到它們

    def entry(n, title, tools, minutes=None, foods=("豆腐",)):
        return dict(source=source, external_id=str(n), source_url="https://example.org/" + tag, source_license="test",
                    title=title, cuisine_tag="台式", tags=[], steps=["煮熟"], required_kitchenware=list(tools), servings=2,
                    minutes=minutes, difficulty="easy", ingredients=[{"name": f, "quantity": 1, "unit": "份"} for f in foods])
    with transaction() as s:
        s.execute(insert(RecipeCatalog), [
            entry(1, f"{word}電鍋菜", ["電鍋"]), entry(2, f"{word}炒鍋菜", ["炒鍋"]), entry(3, f"{word}兩鍋菜", ["炒鍋", "湯鍋"]),
            entry(4, f"{word}涼拌菜", []), entry(5, f"{word}微波菜", ["微波爐"]), entry(6, f"{word}慢菜", ["湯鍋"], 60),
            entry(7, f"{word}快菜", ["湯鍋"], 10), entry(8, f"{word}蛋菜", ["湯鍋"], None, ("雞蛋",)),
        ])

    def call(method, path, status=200, data=None, token=None):
        r = client.request(method, "/api/v1" + path, json=data, headers={"Authorization": "Bearer " + token} if token else {})
        assert r.status_code == status, (method, path, r.status_code, r.text)
        return r.json().get("data")

    def ask(message, history=(), count=10, diets=()):
        return call("POST", "/recipes/chat", token=u, data={
            "servings": 2, "count": count, "message": message, "history": list(history), "diets": list(diets)})

    def titles(out):
        return [r["title"].removeprefix(word) for r in out["recipes"] if r["title"].startswith(word)]
    try:
        call("POST", "/auth/register", 201, {"email": email, "password": pw, "display_name": "驗收"})
        u = call("POST", "/auth/login", data={"email": email, "password": pw})["access_token"]
        # #19：只有電鍋 → 只列需要的廚具都在裡面的菜（沒標廚具的照舊），說明寫「只用電鍋」；下一句延續
        out = ask(f"只有電鍋，想吃{word}")
        assert set(titles(out)) == {"電鍋菜", "涼拌菜"} and "只用電鍋" in out["understood"]
        assert all(set(r["required_kitchenware"]) <= {"電鍋"} for r in out["recipes"])
        out = ask(f"想吃{word}", ["家裡只有電鍋跟微波爐"])
        assert set(titles(out)) == {"電鍋菜", "涼拌菜", "微波菜"} and "只用電鍋、微波爐" in out["understood"]
        out = ask(f"想吃{word}", ["只有電鍋", "算了"])
        assert "炒鍋菜" in titles(out) and "只用" not in out["understood"]
        out = ask(f"想吃{word}", ["只有電鍋", "借到炒鍋了"])  # 有了別的廚具：不用等「算了」
        assert "炒鍋菜" in titles(out) and "只用" not in out["understood"]
        # #20：宿舍只有快煮鍋 → 當成湯鍋；不想洗太多鍋子 → 一鍋到底的排前面，不是菜名
        out = ask(f"宿舍只有快煮鍋，想吃{word}")
        assert set(titles(out)) == {"涼拌菜", "慢菜", "快菜", "蛋菜"} and "只用快煮鍋" in out["understood"]
        out = ask(f"不想洗太多鍋子，想吃{word}")
        assert titles(out)[-1] == "兩鍋菜" and "一鍋到底" in out["understood"] and "洗" not in out["understood"]
        # #17：懶得煮 → 20 分鐘內；「剩 15 分鐘」→「要熱的」時間上限照樣守住；說「算了」就不延續
        out = ask(f"懶得煮，想吃{word}")
        assert "慢菜" not in titles(out) and "快菜" in titles(out) and "20 分鐘內" in out["understood"]
        assert "懶得" not in out["understood"]
        out = ask(f"想吃{word}", ["懶得煮"])  # 模糊的 20 分鐘只算那一句
        assert "慢菜" in titles(out) and "分鐘" not in out["understood"]
        out = ask("要熱的", ["剩 15 分鐘"])
        assert out["recipes"] and all((r.get("minutes") or 0) <= 15 for r in out["recipes"])
        out = ask(f"算了，想吃{word}", ["剩 15 分鐘"])
        assert "慢菜" in titles(out)
        # #25：錯字照改並問「你是說…嗎？」；過敏的錯字照原字留著、另外加上改好的字（雞蛋），一樣擋掉
        out = ask("想吃雞旦")
        assert out["note"].startswith("你是說「雞蛋」嗎？") and "雞蛋" in out["understood"]
        out = ask(f"我對雞旦過敏，想吃{word}")
        assert "allergy:雞蛋" in out["diets"] and "蛋菜" not in titles(out) and not out["note"].startswith("你是說")
        # #27：缺一點材料也可以 → 可以缺少食材，不是菜名
        out = ask(f"缺一點材料也可以，想吃{word}")
        assert "可以缺少食材" in out["understood"] and "缺" not in out["understood"].replace("可以缺少食材", "")
        # #28：小孩要吃的 → 我理解為寫出「不要辣」；#30：三菜一湯 → 4 道；#31：快過期的先用掉、宵夜吃啥不變成關鍵字
        assert "不要辣" in ask("小孩要吃的")["understood"]
        out = ask("煮三菜一湯")
        assert out["applied"] == {"count": 4} and "三菜一" not in out["understood"] and len(out["recipes"]) <= 4
        assert ask("快過期的先用掉")["understood"] == "先用快到期的食材"
        assert ask("宵夜吃啥")["understood"] == ""
    finally:
        with transaction() as s:
            s.execute(delete(RecipeCatalog).where(RecipeCatalog.source == source))
            uid = s.scalar(text("SELECT id FROM users WHERE email=:e"), {"e": email})
            if uid is not None:
                for stmt in CLEANUP: s.execute(text(stmt), {"uid": uid})
