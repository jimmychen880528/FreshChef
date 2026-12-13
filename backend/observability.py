"""Batch 14｜最少資訊運行日誌、程序內有限監控、請求關聯 ID。

僅使用伺服器產生的 ID、路由範本、固定枚舉及計數。
不保存原始 URL、query、headers、body、IP、例外文字、使用者身分或外部服務內容。
"""
from __future__ import annotations

from collections import deque
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone
import json
import logging
import math
import re
import secrets
from threading import Lock
import time

from starlette.responses import JSONResponse
from .http_safety import security_headers

EVENTS = logging.getLogger("freshchef.events")
METHODS = {"GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"}
EXCLUDED = frozenset(("/api/v1/health", "/api/v1/health/live",
                      "/api/v1/health/ready", "/api/v1/admin/system-status"))
SERVICES = ("ai_text", "ai_vision", "smtp")
OUTCOMES = ("ok", "unavailable", "failed")
RECENT_LIMIT = 20
SAMPLE_LIMIT = 256
ROUTE_PATTERN = re.compile(r"/[A-Za-z0-9_/{}/.:-]{0,200}\Z")
ID_PATTERN = re.compile(r"[0-9a-f]{32}\Z")
CURRENT: ContextVar[tuple["Monitor", str] | None] = ContextVar("freshchef_request", default=None)


def utc_now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def emit(event):
    # 呼叫端只傳入固定欄位，不接收/序列化任意 request、exception 或 dict。
    EVENTS.info(json.dumps(event, ensure_ascii=True, separators=(",", ":")))


class SafeRuntimeFormatter(logging.Formatter):
    """第三方 runtime log 限定欄位；絕不呼叫 record.getMessage 或 formatException。"""
    def format(self, record):
        component = "uvicorn" if record.name.startswith("uvicorn") else (
            "sqlalchemy" if record.name.startswith("sqlalchemy") else "runtime")
        level = record.levelname if record.levelname in ("DEBUG","INFO","WARNING","ERROR","CRITICAL") else "OTHER"
        return json.dumps({"event":"runtime","at":utc_now(),"component":component,
                           "level":level}, separators=(",", ":"))


class Monitor:
    """單一程序的統計；鎖保護，有限長度 recent/sample，不儲存業務資料。"""
    def __init__(self):
        self._lock = Lock()
        self._started = time.monotonic()
        self._total = 0
        self._elapsed_total = 0.0
        self._stream_failed = 0
        self._classes = {name: 0 for name in ("2xx", "3xx", "4xx", "5xx", "other")}
        self._recent = deque(maxlen=RECENT_LIMIT)
        self._sample = deque(maxlen=SAMPLE_LIMIT)
        self._services = {name: {"ok": 0, "unavailable": 0, "failed": 0,
                                 "last_outcome": None, "last_at": None}
                          for name in SERVICES}

    def request(self, event):
        status = event["status"]
        key = f"{status // 100}xx" if 200 <= status < 600 else "other"
        with self._lock:
            self._total += 1
            self._elapsed_total += event["duration_ms"]
            self._classes[key] += 1
            self._stream_failed += int(event["stream_failed"])
            self._sample.append(event["duration_ms"])
            self._recent.append(dict(event))

    def service(self, name, outcome, duration_ms, request_id):
        if name not in SERVICES or outcome not in OUTCOMES:
            return
        event = {"event": "service", "at": utc_now(), "request_id": request_id,
                 "service": name, "outcome": outcome, "duration_ms": duration_ms}
        with self._lock:
            service = self._services[name]
            service[outcome] += 1
            service["last_outcome"] = outcome
            service["last_at"] = event["at"]
        emit(event)

    def snapshot(self):
        with self._lock:
            sample = sorted(self._sample)
            return {
                "scope": "single_process", "uptime_seconds": int(time.monotonic()-self._started),
                "requests": {"total": self._total, "status_classes": dict(self._classes),
                             "stream_failed": self._stream_failed,
                             "average_ms": round(self._elapsed_total/self._total, 2) if self._total else None,
                             "p95_ms": sample[math.ceil(len(sample)*0.95)-1] if sample else None,
                             "p95_sample_size": len(sample)},
                "recent": [dict(event) for event in reversed(self._recent)],
                "services": {name: dict(values) for name, values in self._services.items()},
            }


@contextmanager
def observe_service(name):
    """從已驗證請求的 context 取 monitor；CLI 不新增服務紀錄。"""
    from .errors import APIError
    started = time.monotonic()
    outcome = "ok"
    try:
        yield
    except APIError:
        outcome = "unavailable"
        raise
    except Exception:
        outcome = "failed"
        raise
    finally:
        active = CURRENT.get()
        if active is not None:
            monitor, rid = active
            monitor.service(name, outcome, round((time.monotonic()-started)*1000,2), rid)


def route_name(scope):
    # FastAPI/Starlette 路由物件的 path 是程式定義的範本；絕不從 scope['path'] 取用。
    value = getattr(scope.get("route"), "path", None)
    return value if isinstance(value,str) and ROUTE_PATTERN.fullmatch(value) else "unmatched"


class ObservabilityMiddleware:
    def __init__(self, app, monitor):
        self.app, self.monitor = app, monitor

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        started = time.monotonic()
        request_id = secrets.token_hex(16)
        scope.setdefault("state", {})["request_id"] = request_id
        ctx = CURRENT.set((self.monitor, request_id))
        status = 0  # 內部記號：未送出 response start，歸入 other，不是 HTTP 狀態碼
        response_started = False
        stream_failed = False
        path = scope.get("path", "")
        is_api = path.startswith("/api/v1/") or path.startswith("/media/")
        measured = is_api and path not in EXCLUDED
        method = scope.get("method")
        method = method if method in METHODS else "OTHER"

        async def tracked_send(message):
            nonlocal status, response_started
            if message["type"] == "http.response.start":
                status = message["status"]
                headers = [(k,v) for k,v in message.get("headers", [])
                           if k.lower() != b"x-request-id"]
                headers.append((b"x-request-id", request_id.encode("ascii")))
                message = {**message, "headers": headers}
                response_started = True
            await send(message)

        try:
            await self.app(scope, receive, tracked_send)
        except Exception:
            # 不輸出 exception 的訊息、repr、stack、SQL 或輸入。
            if response_started:
                stream_failed = True
                # header 已送出，不能再送第二次 response；結束 ASGI response。
                raise RuntimeError("response stream failed") from None
            response = JSONResponse({"success": False, "error": {
                "code": "INTERNAL_ERROR", "message": "伺服器錯誤"}},
                status_code=500, headers=security_headers(path))
            await response(scope, receive, tracked_send)
        finally:
            CURRENT.reset(ctx)
            # 頁面資產/Swagger 不計；成功健康檢查和監控輪詢也不灌入業務分母。
            event = {"event": "request", "at": utc_now(), "request_id": request_id,
                     "method": method, "route": route_name(scope), "status": status,
                     "duration_ms": round((time.monotonic()-started)*1000,2),
                     "stream_failed": stream_failed}
            if measured:
                self.monitor.request(event)
            if measured or status >= 400 or stream_failed or status == 0:
                emit(event)
