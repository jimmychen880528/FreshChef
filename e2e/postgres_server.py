"""只允許專用 E2E DB；真 FastAPI/ORM/PG + 測試 AI、營養來源替身。

不對外提供此 server，不將替身編入正式 Docker 映像。隔離資料可保留供排錯。
"""
from __future__ import annotations
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
import os
import json
import secrets
import socket
import subprocess
import sys
import time
from threading import Thread
from unittest.mock import patch

from e2e.browser_fixture import NUTRITION_SOURCE, RECIPE_NAME, SAMPLE_NAME, SAMPLE_NUTRIENTS

ROOT = Path(__file__).resolve().parents[1]
TARGET = ("127.0.0.1", 15434, "freshchef_e2e", "freshchef_e2e")


def safe_env(password, avatar_directory):
    if not password or password == "replace_me":
        raise RuntimeError("必須在本次 shell 設定 FRESHCHEF_E2E_DB_PASSWORD")
    # 不採用正式 .env 的任何 DB／外部服務參數。
    return dict(POSTGRES_HOST=TARGET[0], POSTGRES_PORT=str(TARGET[1]), POSTGRES_DB=TARGET[2],
                POSTGRES_USER=TARGET[3], POSTGRES_PASSWORD=password,
                JWT_SECRET_KEY=secrets.token_hex(32), AI_ENABLED="0", AI_BASE_URL="", AI_API_KEY="",
                AI_TEXT_MODEL="", AI_VISION_MODEL="", AI_TIMEOUT_SECONDS="30", AI_MAX_OUTPUT_TOKENS="4096",
                AI_TOKEN_LIMIT_FIELD="max_tokens", AI_JSON_MODE="0",
                OLLAMA_BASE_URL="", OLLAMA_MODEL="", MEALDB_ENABLED="0", WEB_RECIPES_ENABLED="0",
                TAVILY_API_KEY="", GEMINI_API_KEY="", GEMINI_LLM_ENABLED="0",
                SMTP_HOST="", SMTP_FROM="", SMTP_PORT="587", SMTP_SECURITY="starttls", SMTP_USER="", SMTP_PASSWORD="",
                AVATAR_DIRECTORY=str(avatar_directory), AVATAR_PUBLIC_BASE_URL="http://127.0.0.1:8000",
                FRESHCHEF_PG_TEST="0", PYTHON_DOTENV_DISABLED="1")


def assert_target(url, actual=None):
    if (url.host,url.port,url.database,url.username) != TARGET:
        raise RuntimeError("拒絕非獨立 E2E 專用 DB")
    if actual is not None and tuple(actual) != (TARGET[2],TARGET[3]):
        raise RuntimeError("資料庫實際名稱或連線使用者不符；禁止寫入")


@contextmanager
def serve_postgres(dist, username, password, tag):
    with TemporaryDirectory(prefix="freshchef-e2e-avatar-") as folder:
        settings = safe_env(os.environ.get("FRESHCHEF_E2E_DB_PASSWORD"), folder)
        # 清除 libpq 隱含連線設定（如 PGHOSTADDR / PGSERVICE），且禁止載入 .env。
        for key in list(os.environ):
            if key.startswith("PG"):
                os.environ.pop(key)
        os.environ.update(settings)
        # 先覆蓋所有敏感 env 再匯入 backend，避免讀取原本 .env 的連線資料。
        from backend.kernel.db import database_url, engine, transaction
        from sqlalchemy import text
        from backend.models import Admin,FoodNutrition,RecipeCatalog
        from backend.integrations.llm.client import get_llm_client
        from backend.recipes.infrastructure.mealdb_source import get_recipe_source
        from werkzeug.security import generate_password_hash
        from backend.integrations.llm import openai_compat as ai_provider
        from backend.pricing.infrastructure import live_markets as shopping_live
        from backend.nutrition import router as nutrition
        from backend.intake.infrastructure.m2_acl import build_service
        from backend.main import create_app
        from fastapi.staticfiles import StaticFiles
        import uvicorn

        assert_target(database_url())
        engine.cache_clear()
        with engine().connect() as conn:
            assert_target(engine().url,conn.execute(text("SELECT current_database(), current_user")).one())
        # DB 邊界檢查後，才允許執行 migration 和 synthetic seed。
        for cmd in (["-m","alembic","upgrade","head"],["scripts/check_db.py"],["scripts/seed.py"]):
            subprocess.run([sys.executable,*cmd],cwd=ROOT,check=True)

        with transaction() as s:
            s.add(Admin(username=username,password_hash=generate_password_hash(password)))
            s.add(FoodNutrition(id="e2e-"+tag,name=SAMPLE_NAME+"-"+tag,aliases=SAMPLE_NAME,
                                description="合成數值，非真實營養資料",source_url=NUTRITION_SOURCE,
                                source_version="E2E_TEST_ONLY",**SAMPLE_NUTRIENTS))
            # 今日推薦只從食譜資料庫挑菜（不再由 AI 生成食譜），所以放一道合成食譜：有雞蛋、缺番茄、要炒鍋。
            s.add(RecipeCatalog(source="e2e-"+tag,external_id="1",source_url="https://example.invalid/e2e",
                                source_license="E2E_TEST_ONLY",title=RECIPE_NAME,cuisine_tag="台式",tags=[],
                                ingredients=[{"name":"雞蛋","quantity":2,"unit":"顆"},{"name":"番茄","quantity":1,"unit":"顆"}],
                                steps=["合成測試步驟，不作料理指導"],required_kitchenware=["炒鍋"],
                                servings=2,minutes=10,difficulty="easy"))
        # 僅測試進程內替換外部 AI；保留辨識、推薦驗證和所有真實 DB 操作。
        nutrition.SOURCE=NUTRITION_SOURCE
        def model_stub(system,context,image=None):
            # 只有圖片辨識會呼叫 ai_provider；今日推薦改走食譜資料庫。
            assert image is not None, "今日推薦不應再呼叫 ai_provider.generate"
            return {
                "items": [
                    {
                        "name": "雞蛋",
                        "confidence": 0.5,
                        "alternatives": ["鴨蛋"],
                        "expiry_date": None,
                    }
                ]
            }, "e2e-test-double"

        def recognition_stub(url, payload, headers, *, timings=None):
            answer = json.dumps(
                {"ingredients": [{"candidates": ["雞蛋", "鴨蛋"]}]},
                ensure_ascii=False,
            )
            return {
                "candidates": [
                    {
                        "content": {"parts": [{"text": answer}]},
                        "finishReason": "STOP",
                    }
                ],
                "usageMetadata": {},
            }

        ai_provider.generate = model_stub
        ai_provider.configured = lambda vision=False: True

        app = create_app(
            m2_service=build_service(
                api_key="synthetic-e2e-key",
                model="gemini-e2e-fixture",
                transport=recognition_stub,
            )
        )

        # 不連 Ollama、不連 TheMealDB，推薦使用規則排序。
        app.dependency_overrides[get_llm_client] = lambda: None
        app.dependency_overrides[get_recipe_source] = lambda: None
  
          
          
          
        app.mount("/",StaticFiles(directory=str(dist),html=True),name="test-built-web")
        sock=socket.socket()
        sock.bind(("127.0.0.1",0))
        sock.listen(128)
        port=sock.getsockname()[1]
        server=uvicorn.Server(uvicorn.Config(app,host="127.0.0.1",port=port,log_level="warning",access_log=False))
        thread=Thread(target=lambda:server.run(sockets=[sock]),daemon=True)
        thread.start()
        try:
            end=time.monotonic()+15
            while not server.started:
                if not thread.is_alive() or time.monotonic()>end:
                    raise RuntimeError("測試 API 啟動失敗")
                time.sleep(0.1)
            # E2E-10 固定外部賣場回應，仍走實際 API、商品解析及五家比價。
            def store_fixture(store, name):
                if store == "全聯福利中心" and name == "牛番茄":
                    return [shopping_live.parse(name, ("牛番茄", "65", True, "/item"))]
                return []

            with patch.object(shopping_live, "fetch", store_fixture):
                yield f"http://127.0.0.1:{port}"
        finally:
            server.should_exit=True
            thread.join(10)
            sock.close()
            engine().dispose()
