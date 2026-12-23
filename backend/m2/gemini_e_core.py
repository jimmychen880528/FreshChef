"""Gemini E 的獨立 W1 推論核心。外送授權、帳本及傳輸由呼叫端注入。"""

import hashlib
import hmac
import json
import re
import re
from base64 import b64encode
from contextlib import contextmanager
from pathlib import Path
from time import perf_counter_ns
from typing import Callable, Protocol
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener
from uuid import uuid4

from .camera_image import LONG_EDGE, prepare_mobile_image


MODEL = "gemini-3.5-flash"
ENDPOINT = f"https://generativelanguage.googleapis.com/v1beta/models/{MODEL}:generateContent"
TIMEOUT_SECONDS = 90
CHANNEL = "verification"
_ASSETS = Path(__file__).with_name("gemini_e_assets")
UNIFIED_INTAKE_PROMPT = (_ASSETS / "unified_intake_prompt.txt").read_text(encoding="utf-8")


def gemini_endpoint(model: str) -> str:
    # 模型可換，網路目的地維持 Google 的固定 HTTPS 路徑。
    if not re.fullmatch(r"gemini-[a-z0-9][a-z0-9.-]{0,79}", model):
        raise ValueError("GEMINI_MODEL 必須為有效的 Gemini 模型名稱")
    return f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
_PROMPT = (_ASSETS / "e_prompt.txt").read_text(encoding="utf-8")
_SCHEMA_TEXT = (_ASSETS / "e_schema.json").read_text(encoding="utf-8")
_SCHEMA = json.loads(_SCHEMA_TEXT)
_PACKAGE_FIELDS = _SCHEMA["properties"]["ingredients"]["items"]["properties"].keys() - {"candidates"}
_PROFILE = {"provider": "gemini", "model": MODEL, "prompt": "gemini-e", "schema": "E",
            "edge": LONG_EDGE, "thinking": "LOW", "tokens": 2048}
_TOKEN_FIELDS = {"input": "promptTokenCount", "output": "candidatesTokenCount",
                 "thinking": "thoughtsTokenCount", "total": "totalTokenCount"}
_HTTP_STATUS = {402: "billing_error", 408: "api_timeout", 429: "quota_exceeded",
                503: "service_unavailable", 504: "api_timeout"}
_SETTLEMENT_FIELDS = ("status", "http_status", "model_version", "finish_reason", "tokens", "error", "api_ms")


class ReservationDenied(Exception):
    """帳本拒絕預留，例如已送過或超出可用預算。"""


class Ledger(Protocol):
    def reserve(self, request_id: str, fingerprint: str, channel: str, *, retry: bool) -> None: ...

    def settle(self, request_id: str, report: dict) -> dict | None: ...


class Transport(Protocol):
    def __call__(self, url: str, payload: dict, headers: dict, *, timings: dict | None = None) -> dict: ...


def authorize_sha256(approved_sha: str) -> Callable[[str], bool]:
    """建立固定原圖授權。正式使用者的授權可由呼叫端換成自己的查核。"""
    if not re.fullmatch(r"[0-9a-fA-F]{64}", approved_sha):
        raise ValueError("須設定已獲外送授權的原檔 SHA-256。")
    expected = approved_sha.lower()
    return lambda source_sha: hmac.compare_digest(expected, source_sha)


@contextmanager
def _measure(timings, stage):
    started = perf_counter_ns()
    try:
        yield
    finally:
        if timings is not None:
            timings[stage] = (perf_counter_ns() - started) / 1_000_000


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        # HTTP 重新導向不可帶金鑰或照片重送。
        return None


def post_gemini_json(url, payload, headers, *, timings=None):
    """原生 HTTP 傳輸，固定 Gemini 網域和方法。"""
    if not re.fullmatch(
        r"https://generativelanguage\.googleapis\.com/v1beta/models/gemini-[a-z0-9][a-z0-9.-]{0,79}:generateContent", url
    ):
        raise ValueError("Gemini E 傳輸網址不符。")
    with _measure(timings, "http_request_encode_ms"):
        request = Request(url, data=json.dumps(payload).encode("utf-8"),
                          headers={"Content-Type": "application/json", **headers})
    with _measure(timings, "http_ms"):
        with build_opener(_NoRedirect).open(request, timeout=TIMEOUT_SECONDS) as response:
            body = response.read()
    with _measure(timings, "http_json_decode_ms"):
        return json.loads(body)


def _build_payload(jpeg, prompt):
    # 傳輸收到本次獨立的 Schema 物件。指紋永遠使用內部凍結的設定。
    return {"contents": [{"parts": [{"text": prompt}, {"inlineData": {
        "mimeType": "image/jpeg", "data": b64encode(jpeg).decode("ascii")}}]}],
        "generationConfig": {"maxOutputTokens": _PROFILE["tokens"],
                             "thinkingConfig": {"thinkingLevel": _PROFILE["thinking"]},
                             "responseMimeType": "application/json", "responseJsonSchema": json.loads(_SCHEMA_TEXT)}}


def _parse_answer(raw):
    # 維持 E 原始群組、候選順序與包裝原文。缺失的包裝欄位由 A09 Adapter 補齊。
    def unique(pairs):
        result = dict(pairs)
        if len(result) != len(pairs):
            raise ValueError("JSON 欄位重複。")
        return result

    payload = json.loads(raw, object_pairs_hook=unique)
    if not isinstance(payload, dict) or set(payload) != {"ingredients"} or not isinstance(payload["ingredients"], list):
        raise ValueError("缺少 E 食材清單。")
    for row in payload["ingredients"]:
        if not isinstance(row, dict) or row.keys() - {"candidates", *_PACKAGE_FIELDS}:
            raise ValueError("E 欄位不符。")
        candidates = row.get("candidates")
        if not isinstance(candidates, list) or not 1 <= len(candidates) <= 3:
            raise ValueError("E 候選數不符。")
        if any(not isinstance(value, str) or not value.strip()
               for value in [*candidates, *(row[k] for k in _PACKAGE_FIELDS if k in row)]):
            raise ValueError("E 欄位文字無效。")
    return payload


def _read_envelope(response, report):
    report["http_status"] = 200
    choice = (response.get("candidates") or [{}])[0]
    usage = response.get("usageMetadata") or {}
    raw = "".join(part.get("text", "") for part in choice.get("content", {}).get("parts", []) if not part.get("thought"))
    finish = choice.get("finishReason") or response.get("promptFeedback", {}).get("blockReason")
    report.update(raw=raw, finish_reason=finish, model_version=response.get("modelVersion"),
                  tokens={key: usage.get(field) for key, field in _TOKEN_FIELDS.items()})
    if finish == "MAX_TOKENS":
        report.update(status="max_tokens", error="模型達到 Token 上限。")
    elif finish not in ("STOP", "stop"):
        report.update(status="invalid_output", error="模型未正常完成。")
    else:
        report["status"] = "invalid_output"
        result = _parse_answer(raw)
        report.update(result=result, json_complete=True, status="ok" if result["ingredients"] else "no_detection")


def _request_answer(transport, endpoint, payload, key, timings, report):
    # 供應商異常仍回可結算的狀態，保留未確認用量，由帳本決定如何處理。
    with _measure(report, "api_ms"):
        try:
            response = transport(endpoint, payload, {"x-goog-api-key": key}, timings=timings)
            with _measure(timings, "answer_parse_ms"):
                _read_envelope(response, report)
        except HTTPError as exc:
            report.update(http_status=exc.code, status=_HTTP_STATUS.get(exc.code, "provider_error"),
                          error=f"Gemini HTTP {exc.code}")
            exc.close()
        except (URLError, TimeoutError) as exc:
            timeout = isinstance(exc, TimeoutError) or isinstance(getattr(exc, "reason", None), TimeoutError)
            report.update(status="api_timeout" if timeout else "provider_error", error="Gemini 連線或讀取失敗。")
        except json.JSONDecodeError:
            if report["status"] == "invalid_output":
                report.update(status="json_parse_error", error="模型回傳的 JSON 無法解析。")
            else:
                report["error"] = "Gemini HTTP 回應無法解析。"
        except Exception:
            report["error"] = "Gemini 回應內容無法驗證。"
    if timings is not None:
        timings["api_ms"] = report["api_ms"]
    report["api_ms"] = round(report["api_ms"])


def _infer(source, authorize, ledger, transport, api_key, request_id, timings, verification_probe, report,
           *, model, prompt, mode, prepare_image):
    if not source.startswith((b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff")):
        report.update(status="input_error", error="請上傳單張 JPEG 或 PNG。")
        return
    source_sha = hashlib.sha256(source).hexdigest()
    try:
        approved = authorize(source_sha) is True
    except Exception:
        approved = False
    if not approved:
        report.update(status="image_not_approved", error="這張照片未獲外送授權。")
        return
    if not api_key or not api_key.strip():
        report.update(status="provider_disabled", error="Gemini API Key 尚未設定。")
        return

    preparation = {}
    try:
        with _measure(preparation, "image_preprocess_ms"):
            jpeg, report["image"] = prepare_image(source)
    except ValueError as exc:
        report.update(status="input_error", error=str(exc))
        return
    finally:
        if timings is not None:
            timings.update(preparation)
    report["preprocess_ms"] = round(preparation["image_preprocess_ms"])
    with _measure(timings, "request_build_ms"):
        payload = _build_payload(jpeg, prompt)
        report["request_id"] = request_id or uuid4().hex
    with _measure(timings, "fingerprint_ms"):
        report["input_sha256"] = hashlib.sha256(jpeg).hexdigest()
        profile = {**_PROFILE, "model": model}
        if mode is not None:
            profile.update(mode=mode, prompt="unified-intake")
        canonical = json.dumps([report["input_sha256"], profile, prompt, _SCHEMA], sort_keys=True).encode("utf-8")
        report["request_fingerprint"] = hashlib.sha256(canonical).hexdigest()

    if ledger is not None:
        # 預留成功前不傳輸。拒絕或連線失敗都終止，不改用其他帳本或重試。
        try:
            with _measure(timings, "reserve_ms"):
                ledger.reserve(report["request_id"], report["request_fingerprint"], CHANNEL, retry=False)
        except ReservationDenied:
            report.update(status="budget_blocked", error="帳本拒絕預留，Gemini 未送出。")
            return
        except Exception:
            report.update(status="ledger_error", error="帳本無法預留，Gemini 未送出。")
            return

        if verification_probe is not None:
            try:
                with _measure(timings, "verification_probe_ms"):
                    verification_probe(report["request_id"])
            except Exception:
                report.update(status="ledger_error", error="預留查驗失敗，Gemini 未送出，帳本待核。")
                return
    report["status"] = "provider_error"
    _request_answer(transport, gemini_endpoint(model), payload, api_key, timings, report)
    if ledger is not None:
        try:
            with _measure(timings, "settle_ms"):
                # 帳本只收到結算欄位，不傳入照片、金鑰或辨識原文。
                report["cost"] = ledger.settle(report["request_id"], {key: report[key] for key in _SETTLEMENT_FIELDS})
        except Exception:
            report.update(status="ledger_error", error="Gemini 已送出，帳本結算待核。")


def infer(source: bytes, *, authorize: Callable[[str], bool], ledger: Ledger | None = None, transport: Transport,
          api_key: str, request_id: str | None = None, timings: dict | None = None,
          verification_probe: Callable[[str], None] | None = None, model: str = MODEL,
          prompt: str = _PROMPT, mode: str | None = None,
          prepare_image=prepare_mobile_image) -> dict:
    """以 W1 verification 通道執行一次指定的傳輸，回傳可交給 A09 Adapter 的辨識紀錄。"""
    gemini_endpoint(model)
    report = dict(status="input_error", error=None, image=None, preprocess_ms=None, api_ms=None, raw=None, result=None,
                  finish_reason=None, http_status=None, model_version=None, tokens=dict.fromkeys(_TOKEN_FIELDS),
                  cost=None, request_id=None, json_complete=False, input_sha256=None, request_fingerprint=None)
    with _measure(report, "backend_ms"):
        _infer(source, authorize, ledger, transport, api_key, request_id, timings, verification_probe, report,
               model=model, prompt=prompt, mode=mode, prepare_image=prepare_image)
    if timings is not None:
        timings["backend_ms"] = report["backend_ms"]
    report["backend_ms"] = round(report["backend_ms"])
    return report
