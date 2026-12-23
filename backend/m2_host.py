"""主站注入 M2 設定及傳輸，API 本體保留凍結的模型和投影。"""
import hashlib
import json
import os
from pathlib import Path
from urllib.error import HTTPError

from .m2.gemini_e_core import infer, post_gemini_json
from .m2.team_recognition import CatalogMatch, TeamRecognition, TeamRecognitionResult
from .m2_usage import LocalUsageLedger
from .db import transaction
from .models import FoodCatalog, FoodCatalogCategory, FoodCategory
from .synonyms import canonical
from sqlalchemy import select

_recognition = TeamRecognition()
_FAILURES = {
    "provider_disabled": (503, "SERVICE_UNAVAILABLE", "Gemini 食材辨識尚未啟用"),
    "budget_blocked": (429, "M2_BUDGET_BLOCKED", "帳本已暫停、達到上限或此圖片已送出，請聯絡維運人員"),
    "quota_exceeded": (429, "M2_QUOTA_EXCEEDED", "Gemini 額度不足，請聯絡維運人員"),
    "api_timeout": (504, "M2_TIMEOUT", "Gemini 辨識逾時，請稍後再試"),
    "provider_auth": (503, "M2_PROVIDER_AUTH", "Gemini 服務端憑證或權限有誤，請聯絡維運人員"),
    "ledger_error": (503, "M2_LEDGER_UNAVAILABLE", "用量帳本暫時無法使用"),
    "image_not_approved": (400, "M2_CONSENT_REQUIRED", "請確認這張圖片可傳給 Gemini"),
}


def _host_transport(transport, url, payload, headers, *, timings=None):
    # 上游也可能以 HTTP 400 回傳金鑰錯誤。僅辨認結構化原因，不保留錯誤本文。
    try:
        return transport(url, payload, headers, timings=timings)
    except HTTPError as error:
        if error.code == 400 and error.fp is not None:
            try:
                envelope = json.loads(error.read(8192))
            except (OSError, ValueError):
                envelope = {}
            details = envelope.get("error") if isinstance(envelope, dict) else None
            details = details.get("details") if isinstance(details, dict) else None
            if isinstance(details, list) and any(
                isinstance(item, dict) and item.get("reason") == "API_KEY_INVALID" for item in details
            ):
                error.close()
                raise HTTPError(url, 401, "Gemini credential rejected", None, None) from None
        raise


def build_service(*, api_key=None, transport=post_gemini_json, ledger=None):
    # 僅後端環境提供金鑰；空白關閉。單筆勾選授權綁定當前會員請求與原始位元組。
    key = (os.getenv("GEMINI_API_KEY", "") if api_key is None else api_key).strip()
    if ledger is None:
        ledger = LocalUsageLedger(Path(os.getenv("M2_USAGE_PATH", "instance/m2/usage.sqlite3")))

    def lookup_catalog(name):
        """Resolve known M2 names and aliases against the shared food master."""
        try:
            with transaction() as session:
                row=session.scalar(select(FoodCatalog).where(
                    FoodCatalog.name==canonical(name)).order_by(FoodCatalog.id).limit(1))
                if row is None:
                    return None
                category_ids=tuple(session.scalars(select(FoodCatalogCategory.category_id)
                    .join(FoodCategory,FoodCategory.id==FoodCatalogCategory.category_id)
                    .where(FoodCatalogCategory.catalog_id==row.id,FoodCategory.active.is_(True))
                    .order_by(FoodCatalogCategory.category_id)))
                return CatalogMatch(row.id,category_ids)
        except Exception:
            # Recognition remains available when the optional master lookup is unavailable.
            return None

    def recognize(source, consent):
        if not key:
            status = "provider_disabled"
        elif not consent:
            status = "image_not_approved"
        else:
            approved_digest = hashlib.sha256(source).hexdigest()
            def host_transport(url, payload, headers, *, timings=None):
                return _host_transport(transport, url, payload, headers, timings=timings)

            report = infer(source, authorize=lambda digest: digest == approved_digest,
                           ledger=ledger, transport=host_transport, api_key=key)
            status = report["status"]
            if status != "ledger_error" and report["http_status"] in (401, 403):
                status = "provider_auth"
            if status not in _FAILURES:
                return _recognition.adapt(report,lookup_catalog=lookup_catalog)
        http, code, message = _FAILURES[status]
        return TeamRecognitionResult(http, {"success": False, "error": {"code": code, "message": message}})

    return recognize
