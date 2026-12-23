"""API-021：嚴格驗證單張影像，外部 AI 僅回候選，絕不自動入庫。"""
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from typing import Literal
from fastapi import APIRouter,Request
from starlette.datastructures import UploadFile
from starlette.concurrency import run_in_threadpool
from .ingredients import Member
from .security import authorized,fail,invalid
from .models import OCRRecord
from .recognition_categories import project_recognition
from .recognition_rules import MAX_FILE
from .m2.team_recognition import process_food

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


def process(claims, raw, mode, service, consent, purchase_date):
    with authorized(claims): pass

    def recognize_image(_, image):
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
