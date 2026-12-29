"""Batch 14｜營運端點，獨立於原 60 項 API 契約，不新增或異動 DB schema。"""
from __future__ import annotations

from functools import lru_cache
from threading import Lock
import time

import os
from alembic.config import Config
from alembic.script import ScriptDirectory
from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from sqlalchemy import create_engine, text
from sqlalchemy.pool import NullPool
from ..kernel.paths import REPO_ROOT
from ..kernel.db import database_url
from ..kernel.security import Claims, require
from ..identity.api import authorized
from ..integrations.llm import openai_compat as ai_provider
from ..integrations.mail import smtp as mail_provider

router = APIRouter(prefix="/api/v1", include_in_schema=False)
ALEMBIC_INI = REPO_ROOT / "alembic.ini"
PROBE_TTL_SECONDS = 5


@lru_cache(maxsize=1)
def expected_revisions():
    """從 alembic/versions 讀取 head，新增 migration 時不需同步修改此檔。"""
    return tuple(sorted(ScriptDirectory.from_config(Config(str(ALEMBIC_INI))).get_heads()))


def probe_database():
    """獨立短逾時只讀 probe；不佔用業務 pool，不跑 migrations。"""
    engine = None
    try:
        engine = create_engine(database_url(), poolclass=NullPool, hide_parameters=True,
                               connect_args={"connect_timeout": 2,
                                             "options": "-c timezone=UTC -c statement_timeout=1500 -c lock_timeout=1000"})
        with engine.connect() as conn:
            if conn.scalar(text("SELECT 1")) != 1:
                return "unavailable"
            if conn.scalar(text("SELECT to_regclass('public.alembic_version')")) is None:
                return "schema_mismatch"
            versions = list(conn.scalars(text("SELECT version_num FROM public.alembic_version")))
            return "ready" if tuple(sorted(versions)) == expected_revisions() else "schema_mismatch"
    except Exception:
        return "unavailable"
    finally:
        if engine is not None:
            engine.dispose()


class DatabaseProbe:
    """快取五秒、最多一個 probe；並行到達不等待或再開連線。"""
    def __init__(self):
        self._lock = Lock()
        self._state = None
        self._checked = None

    def check(self):
        if not self._lock.acquire(blocking=False):
            return {"status": "checking", "age_seconds": None}
        try:
            now = time.monotonic()
            if self._checked is None or now-self._checked >= PROBE_TTL_SECONDS:
                self._state = probe_database()
                self._checked = time.monotonic()
            return {"status": self._state, "age_seconds": round(time.monotonic()-self._checked,2)}
        finally:
            self._lock.release()


def ok(data):
    return {"success": True, "data": data}


def ready_response(request):
    result = request.app.state.database_probe.check()
    if result["status"] != "ready":
        return JSONResponse({"success":False,"error":{"code":"DATABASE_UNAVAILABLE",
                                    "message":"資料庫暫時無法連線"}}, status_code=503)
    return ok({"status":"ok","database":"connected","version":"1.3.5"})


@router.get("/health")
def health(request: Request):
    # 保留既有 /health 成功與失敗信封。
    return ready_response(request)


@router.get("/health/live")
def live():
    # 僅代表 HTTP 程序能回應，不等於 DB、AI、SMTP 可用。
    return ok({"status":"alive"})


@router.get("/health/ready")
def ready(request: Request):
    return ready_response(request)


def service_config():
    # 純本機驗證。不寄信、不發 AI 請求，不回傳 host、模型、key 或帳號。
    result = {}
    for service, vision in (("ai_text",False),("ai_vision",True)):
        if os.getenv("AI_ENABLED") != "1":
            result[service] = "disabled"
            continue
        try:
            ai_provider.model_config(vision)
            ai_provider.request_settings()
            result[service] = "configured"
        except Exception:
            result[service] = "invalid"
    try:
        mail_provider.smtp_config()
        result["smtp"] = "configured"
    except Exception:
        result["smtp"] = "invalid"
    return result


@router.get("/admin/system-status")
def system_status(request: Request, claims: Claims=Depends(require("admin"))):
    # DB session 必須仍有效；DB 停機時後台無法登入或讀此頁，不能繞過授權。
    with authorized(claims):
        pass
    snapshot = request.app.state.monitor.snapshot()
    snapshot["database"] = request.app.state.database_probe.check()
    snapshot["configuration"] = service_config()
    return ok(snapshot)
