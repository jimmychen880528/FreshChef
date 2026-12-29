"""API-021：嚴格驗證單張影像，外部 AI 僅回候選，絕不自動入庫。"""
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from typing import Literal
from fastapi import APIRouter,Request
from starlette.datastructures import UploadFile
from starlette.concurrency import run_in_threadpool
from ...kernel.deps import Member
from ...kernel.errors import fail
from ...kernel.security import invalid
from ...identity.api import authorized
from ..infrastructure.models import OCRRecord
from ...inventory import api as inventory
from .schemas import PhotoIntakeBatch
from ...kernel.clock import today_tw
from ...kernel.envelope import ok
from ..infrastructure.category_projection import project_recognition
from ..infrastructure.image_rules import MAX_FILE
from ...m2.team_recognition import TeamRecognitionResult, process_food
from ..infrastructure.quota import reserve

router=APIRouter(prefix="/api/v1")
try:
    TAIPEI = ZoneInfo("Asia/Taipei")
except ZoneInfoNotFoundError:
    # 僅用於現在的日期，沒有時區資料的 Windows 仍採台灣現行 UTC+8。
    TAIPEI = timezone(timedelta(hours=8))

def save_food_evidence(claims, evidence):
    # 外送期間可能登出；存證前重新檢查會員，並且只寫辨識紀錄。
    with authorized(claims) as (session, user, _):
        session.add(OCRRecord(user_id=user.id, result_json=evidence, status="success"))


QUOTA_EXCEEDED = TeamRecognitionResult(429, {"success": False, "error": {
    "code": "M2_QUOTA_EXCEEDED", "message": "今日照片辨識次數已達上限，請明天再試"}})


def within_quota(claims):
    # Commit the reservation before the external call; never hold the lock during Gemini I/O.
    with authorized(claims) as (session, user, _):
        return reserve(session, user.id, datetime.now(TAIPEI).date())


def process(claims, raw, mode, service, consent, purchase_date):
    with authorized(claims): pass

    def recognize_image(_, image):
        # Only a configured provider with consent actually calls Gemini, so only that path is billed.
        if consent and getattr(service, "billable", False) and not within_quota(claims):
            return QUOTA_EXCEEDED
        result = service(image, consent, mode)
        if result.status_code == 200:
            items, suggestions = project_recognition(result.evidence)
            result.body["data"].update(items=items, purchase_date=purchase_date, category_suggestions=suggestions)
        return result

    return process_food(claims, raw, recognize_food=recognize_image, save_evidence=save_food_evidence)


@router.post("/ingredients/recognize",operation_id="post_ingredients_recognize")
async def recognize(request:Request,claims:Member,mode:Literal["food","receipt"]="food"):
    # 辨識開始時設定可編輯的購買日期預設，不讀取或推測交易日期。
    purchase_date = datetime.now(TAIPEI).date().isoformat()
    if request.headers.get("content-type","").split(";")[0].strip().lower()!="multipart/form-data":
        invalid("請使用 multipart/form-data")
    length=request.headers.get("content-length")
    if length is not None:
        try: size=int(length)
        except ValueError: invalid("Content-Length 不合法")
        if size>MAX_FILE+65536: fail(413,"FILE_TOO_LARGE","影像檔案最多 5 MiB")
    # 限制 chunked 及 multipart 總量，再交由 Starlette 解析；不信任 Content-Length。
    payload=bytearray()
    async for chunk in request.stream():
        if len(payload)+len(chunk)>MAX_FILE+65536: fail(413,"FILE_TOO_LARGE","影像檔案最多 5 MiB")
        payload.extend(chunk)
    async def receive():
        return {"type":"http.request","body":bytes(payload),"more_body":False}
    bounded=Request(request.scope,receive)
    async with bounded.form(max_files=1,max_fields=1) as form:
        files=form.getlist("file")
        if len(files)!=1 or not isinstance(files[0],UploadFile): invalid("請上傳單一 file")
        if set(form) - {"file", "consent"}:
            invalid("圖片表單含未支援欄位")
        consent = form.getlist("consent") == ["1"]
        raw=await files[0].read(MAX_FILE+1)
    return await run_in_threadpool(process, claims, raw, mode, request.app.state.m2_food, consent,
                                   purchase_date)


# Each confirmed photo page is one transaction; errors roll back the whole page.
@router.post("/ingredients/photo-intake", status_code=201, operation_id="post_ingredients_photo_intake")
def photo_intake(data: PhotoIntakeBatch, claims: Member):
    with authorized(claims) as (s, u, _):
        result = []
        for item in data.items:
            values = item.model_dump()
            estimate_missing = values.pop("estimate_expiry")
            values["review_pending"] = True
            values["expiry_source"] = "label" if item.expiry_date and estimate_missing is not False else "unknown"
            # 新確認頁的 M3 日期由伺服器重算，沿用庫存既有 estimated 標記。
            if estimate_missing is None:
                estimate_missing = bool(values.get("shelf_life"))
            batch = inventory.add_batch(s, u.id, values, estimate_missing=estimate_missing)
            result.append(inventory.present(s, u.id, [batch], today_tw())[0])
        return ok(result)
