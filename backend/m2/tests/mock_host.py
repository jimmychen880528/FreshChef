"""純本機 API-021 試用入口，輸入圖片永遠留在本機。"""

from fastapi import Depends, FastAPI, HTTPException
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from ..team_recognition import TeamRecognition, create_router

MOCK_TOKEN = "m2-mock-member"
FOOD = {"ingredients": [
    {"candidates": ["某品牌嫩豆腐 300g", "板豆腐"], "product_name": "測試用商品名稱", "weight": "300g"},
    {"candidates": ["蕹菜", "青江菜", "青菜"], "storage_method": "須冷藏", "shelf_life": "5 天"},
]}
RECEIPT = {"success": True, "data": {"items": [
    {"name": "紅蘿蔔", "alternatives": [], "expiry_date": None, "confidence": 0.75},
]}}


def create_mock_app(*, food=None, receipt=None, save_evidence=None):
    app = FastAPI()
    security = HTTPBearer(auto_error=False)

    # 只有示範憑證，正式 JWT 與會話查核由團隊後端提供。
    def member(credentials: HTTPAuthorizationCredentials | None = Depends(security)):
        if credentials is None or credentials.credentials not in {MOCK_TOKEN, "m2-mock-revoked"}:
            raise HTTPException(401)
        return credentials.credentials

    def check_member(claims):
        if claims == "m2-mock-revoked":
            raise HTTPException(403)

    @app.exception_handler(HTTPException)
    async def error_handler(_request, error):
        return JSONResponse({"success": False, "error": {
            "code": {401: "UNAUTHORIZED", 403: "FORBIDDEN"}.get(error.status_code, "HTTP_ERROR"),
            "message": str(error.detail),
        }}, status_code=error.status_code)

    engine = TeamRecognition()

    # 回覆與收據數字均為合成資料，僅供檢查 JSON 行為。
    app.include_router(create_router(
        require_member=member, check_member=check_member,
        recognize_food=food if food is not None else lambda *_: engine.adapt({"status": "ok", "raw": FOOD}),
        recognize_receipt=receipt if receipt is not None else lambda *_: RECEIPT,
        save_evidence=save_evidence if save_evidence is not None else lambda *_: None,
    ))
    return app


app = create_mock_app()
