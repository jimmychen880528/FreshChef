"""單機整合驗收用合成傳輸，禁止連線至任何供應商。"""
import base64
from io import BytesIO
import json
from pathlib import Path
from os import environ
from tempfile import TemporaryDirectory
from urllib.error import HTTPError

from PIL import Image

from backend import ai_provider
from backend.main import create_app
from backend.m2_host import build_service
from backend.m2_usage import LocalUsageLedger

_TEMP = TemporaryDirectory(prefix="freshchef-w2-offline-")


def fake_transport(url, payload, headers, *, timings=None):
    # 測試用純色圖指定失敗分支。此函式只解碼 Core 準備好的 JPEG。
    encoded = payload["contents"][0]["parts"][1]["inlineData"]["data"]
    with Image.open(BytesIO(base64.b64decode(encoded))) as image:
        red, green, blue = image.getpixel((0, 0))
    if red > 200 and green < 40:
        reason = BytesIO(b'{"error":{"details":[{"reason":"API_KEY_INVALID"}]}}')
        raise HTTPError(url, 400, "fixture auth", None, reason)
    if green > 200 and red < 40:
        raise TimeoutError("fixture timeout")
    if blue > 200 and red < 40:
        raise HTTPError(url, 429, "fixture quota", None, None)

    raw = {"ingredients": [
        {"candidates": ["雞蛋", "鴨蛋"], "product_name": "合成蛋盒", "weight": "300 g",
         "expiry_date": "2026/12/30", "storage_method": "冷藏", "shelf_life": "5 天"},
        {"candidates": ["板豆腐"], "shelf_life": "4 天"},
    ]}
    return {"modelVersion": "gemini-3.6-flash", "usageMetadata": {
        "promptTokenCount": 100, "candidatesTokenCount": 30, "totalTokenCount": 130},
        "candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": json.dumps(raw)}]}}]}


def fake_legacy(_prompt, context, *, image=None):
    assert context == {"mode": "receipt"} and image
    return {"items":[{"name":"鮮奶","confidence":0.7,"alternatives":[],"expiry_date":None}]},"offline-fixture"


ai_provider.generate = fake_legacy
app = create_app(m2_service=build_service(api_key="synthetic-non-key", transport=fake_transport,
    ledger=LocalUsageLedger(Path(_TEMP.name) / "usage.sqlite3")))


@app.get("/api/v1/w2-offline-fixture", include_in_schema=False)
def offline_fixture():
    return {"offline_fixture": True}
