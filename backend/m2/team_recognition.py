"""團隊 API-021 入口及 M2 無分數食材投影，收據由宿主委派。"""

import warnings
from collections.abc import Callable
from dataclasses import dataclass, field
from io import BytesIO
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import JSONResponse
from PIL import Image
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile
from starlette.formparsers import MultiPartException, MultiPartParser
from starlette.requests import ClientDisconnect

from .gemini_e_core import Ledger, Transport, infer
from .intake_adapter import IntakeAdapter
from .intake_names import UNKNOWN_NAME, candidate_classification, candidate_reference_name
from .intake_projection import public_item

PATH = "/api/v1/ingredients/recognize"
MAX_FILE = 5 * 1024 * 1024
MAX_REQUEST = MAX_FILE + 65536
MAX_PIXELS = 20_000_000


@dataclass(frozen=True)
class CatalogMatch:
    # 由呼叫方經正式主檔唯一比對取得。分類詞表與本機候選主檔不產生 ID。
    catalog_id: int
    category_ids: tuple[int, ...] = ()

    def __post_init__(self):
        if any(type(value) is not int or not 0 < value < 2**63 for value in (self.catalog_id, *self.category_ids)):
            raise ValueError("主檔與分類 ID 必須為正整數。")


@dataclass(frozen=True)
class TeamRecognitionResult:
    status_code: int
    body: dict
    evidence: dict | None = None


def _failure(status_code, code, message, evidence=None):
    return TeamRecognitionResult(status_code, {"success": False, "error": {"code": code, "message": message}}, evidence)


def _unavailable(evidence=None):
    return _failure(503, "SERVICE_UNAVAILABLE", "AI 服務尚未設定或暫時無法使用", evidence)


def _success(items, evidence):
    return TeamRecognitionResult(200, {"success": True, "data": {"items": items}}, evidence)


def _valid_name(name):
    if not 1 <= len(name) <= 80 or "\x00" in name:
        return False
    try:
        name.encode("utf-8")
    except UnicodeError:
        return False
    return True


class TeamRecognition:
    def __init__(self, intake_adapter=None):
        self.adapter = intake_adapter or IntakeAdapter()

    def adapt(self, report, *, lookup_catalog=None):
        recognition = self.adapter.adapt_record(report, variant="E")
        if recognition["error"]:
            return _unavailable()
        self.adapter.add_display_names(recognition)

        groups = recognition["ingredient_groups"]
        evidence = {"status": recognition["status"], "request_id": report.get("request_id"),
                    "ingredient_groups": groups, "team_items": [], "compatibility_issues": []}
        if not groups:
            return _success([], evidence)

        # 先完整保留辨識證據，再判斷公開信封是否能承載。每組各自維持候選順序。
        issues = evidence["compatibility_issues"]
        if len(groups) > 100:
            issues.append("too_many_items")
        for group in groups:
            for candidate in group["candidates"]:
                display_name = candidate["display_name"] or UNKNOWN_NAME
                valid_name = _valid_name(display_name)
                if not valid_name:
                    issues.append("invalid_candidate_name")
                classification = candidate_classification(candidate)
                candidate["classification"] = classification
                # 只用確定的品名或原名精確查詢。粗分類和已知歧義一律等候人工確認。
                lookup_name = candidate_reference_name(candidate)
                can_lookup = (lookup_name is not None and valid_name and candidate["mapping_status"] != "ambiguous"
                              and (classification["name"] is not None or classification["category"] is None))
                match = lookup_catalog(lookup_name) if lookup_catalog is not None and can_lookup else None
                candidate["catalog_id"] = match.catalog_id if match is not None else None
                candidate["category_ids"] = list(match.category_ids) if match is not None else []
            # 原始證據維持每個順位，只有公開投影會合併同名。
            evidence["team_items"].append(public_item(group))
        evidence["compatibility_issues"] = list(dict.fromkeys(issues))
        if issues:
            return _unavailable(evidence)
        return _success(evidence["team_items"], evidence)

    def recognize_food(self, source, *, authorize, ledger, transport, api_key, lookup_catalog=None):
        report = infer(source, authorize=authorize, ledger=ledger, transport=transport, api_key=api_key)
        return self.adapt(report, lookup_catalog=lookup_catalog)


@dataclass(frozen=True)
class FoodRecognitionService:
    """宿主注入服務端設定。預設停用且不讀取程序環境。"""

    enabled: bool = False
    authorize: Callable[[Any, str], bool] | None = None
    ledger: Ledger | None = None
    transport: Transport | None = None
    api_key: str | None = field(default=None, repr=False)
    lookup_catalog: Callable[[str], CatalogMatch | None] | None = None

    def __call__(self, member, source):
        # 所有必要接點到齊才進核心，查核需綁定會員與原始圖檔。
        if (self.enabled is not True or not self.api_key or not self.api_key.strip()
                or not callable(self.authorize) or not callable(self.transport)
                or not callable(getattr(self.ledger, "reserve", None))
                or not callable(getattr(self.ledger, "settle", None))):
            return _unavailable()
        return _recognition.recognize_food(
            source, authorize=lambda digest: self.authorize(member, digest), ledger=self.ledger,
            transport=self.transport, api_key=self.api_key, lookup_catalog=self.lookup_catalog,
        )


_recognition = TeamRecognition()


class _UploadTooLarge(MultiPartException):
    pass


async def _read_file(request):
    # 先限制 multipart 總量，再限制檔案大小。即使無 Content-Length 也採同一上限。
    async def bounded_stream():
        received = 0
        async for chunk in request.stream():
            received += len(chunk)
            if received > MAX_REQUEST:
                raise _UploadTooLarge("影像檔案最多 5 MiB")
            yield chunk

    parser = MultiPartParser(request.headers, bounded_stream(), max_files=1, max_fields=0)
    form = await parser.parse()
    try:
        files = form.getlist("file")
        if len(files) != 1 or not isinstance(files[0], UploadFile):
            raise MultiPartException("請上傳單一 file")
        return await files[0].read(MAX_FILE + 1)
    finally:
        await form.close()


def _validate_image(source):
    if len(source) > MAX_FILE:
        return _failure(413, "FILE_TOO_LARGE", "影像檔案最多 5 MiB")
    if not source:
        return _failure(400, "VALIDATION_ERROR", "影像檔案不可為空")
    # 只驗證，不在團隊入口重新編碼。授權與核心仍收到原始位元組。
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(BytesIO(source)) as photo:
                if photo.format not in ("JPEG", "PNG") or getattr(photo, "n_frames", 1) != 1:
                    return _failure(415, "UNSUPPORTED_MEDIA_TYPE", "僅支援靜態 JPEG/PNG")
                if photo.width * photo.height > MAX_PIXELS:
                    return _failure(413, "FILE_TOO_LARGE", "像素過大")
                photo.load()
    except (Image.DecompressionBombWarning, Image.DecompressionBombError):
        return _failure(413, "FILE_TOO_LARGE", "像素過大")
    except (OSError, ValueError, SyntaxError):
        return _failure(415, "UNSUPPORTED_MEDIA_TYPE", "影像格式無效")
    return None


def process_food(member, source, *, recognize_food, save_evidence):
    """供既有 API-021 的 food 分支直接呼叫。宿主必須先查核有效會員。"""
    # 驗證團隊影像上限並保留原始資料供外送授權及凍結前處理。
    result = _validate_image(source)
    if result is None:
        result = recognize_food(member, source)
        if result.evidence is not None:
            save_evidence(member, result.evidence)
    return JSONResponse(result.body, status_code=result.status_code)


def create_router(*, require_member, check_member, recognize_food, recognize_receipt, save_evidence):
    """與團隊相同的路徑。認證、工作流程及會員證據儲存使用團隊提供的實作。"""
    router = APIRouter()

    def run(member, source, mode):
        # 團隊查核有效會話後才可讀取證據或呼叫模型。收據交回原流程。
        check_member(member)
        if mode == "receipt":
            return recognize_receipt(member, source)
        return process_food(member, source, recognize_food=recognize_food, save_evidence=save_evidence)

    @router.post(PATH, operation_id="post_ingredients_recognize", openapi_extra={"requestBody": {
        "required": True, "content": {"multipart/form-data": {"schema": {
            "type": "object", "required": ["file"], "properties": {"file": {"type": "string", "format": "binary"}},
        }}},
    }})
    async def recognize(request: Request,
                        mode: Annotated[str, Query(json_schema_extra={"enum": ["food", "receipt"]})] = "food",
                        member=Depends(require_member)):
        if mode not in ("food", "receipt"):
            result = _failure(400, "VALIDATION_ERROR", "輸入資料錯誤")
            return JSONResponse(result.body, status_code=result.status_code)
        content_type = request.headers.get("content-type", "").partition(";")[0].strip().lower()
        if content_type != "multipart/form-data":
            result = _failure(400, "VALIDATION_ERROR", "請使用 multipart/form-data")
            return JSONResponse(result.body, status_code=result.status_code)
        try:
            if int(request.headers.get("content-length", "0")) > MAX_REQUEST:
                raise _UploadTooLarge("影像檔案最多 5 MiB")
            source = await _read_file(request)
        except _UploadTooLarge as error:
            result = _failure(413, "FILE_TOO_LARGE", error.message)
        except (ValueError, MultiPartException, ClientDisconnect):
            result = _failure(400, "VALIDATION_ERROR", "請上傳單一 file")
        else:
            return await run_in_threadpool(run, member, source, mode)
        return JSONResponse(result.body, status_code=result.status_code)

    return router
