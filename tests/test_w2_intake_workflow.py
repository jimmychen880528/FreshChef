"""離線驗證 API-021 購買日期、五類及食材／收據共用六欄。"""

import asyncio
import json
from contextlib import nullcontext
from datetime import datetime, timezone
from io import BytesIO
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from fastapi import FastAPI
from PIL import Image

from backend.intake.interface import router as recognition
from backend.main import create_app
from backend.m2.team_recognition import TeamRecognition
from backend.intake.infrastructure.m2_acl import build_service
from backend.intake.infrastructure.category_projection import project_recognition


def result_for(*groups):
    return TeamRecognition().adapt({"status": "ok", "http_status": 200, "finish_reason": "STOP",
                                    "raw": {"ingredients": list(groups)}})


class IntakeWorkflow(TestCase):
    def test_models_and_repeat_upload_without_ledger(self):
        requests = []

        def transport(url, payload, _headers, *, timings=None):
            requests.append((url, payload))
            raw = {"ingredients": [{"candidates": ["雞蛋"]}]}
            return {"modelVersion": "gemini-unpriced-response", "candidates": [
                {"finishReason": "STOP", "content": {"parts": [{"text": json.dumps(raw)}]}}
            ]}

        photo = BytesIO()
        Image.new("RGB", (4, 4), "white").save(photo, "PNG")
        data = photo.getvalue()
        for model, mode in (("gemini-3.1-flash-lite", "food"), ("gemini-3.8-flash", "receipt")):
            with patch.dict("os.environ", {"M2_GEMINI_MODEL": model}):
                recognize = build_service(api_key="offline-fixture", transport=transport)
            self.assertEqual(recognize(data, False, mode).status_code, 400)
            for _ in range(2):
                self.assertEqual(recognize(data, True, mode).status_code, 200)
                self.assertTrue(requests[-1][0].endswith(f"/{model}:generateContent"))
        disabled = build_service(api_key="offline-fixture", model="", transport=transport)
        self.assertEqual(disabled(data, True).status_code, 503)
        self.assertEqual(len(requests), 4)

    def test_category_suggestions(self):
        cases = [
            ("豬肉片", "肉"), ("牛腱", "肉"), ("雞胸肉", "肉"), ("羊腿肉", "肉"),
            ("鴨胸肉", "肉"), ("肉片", "肉"), ("板豆腐", "豆"), ("高麗菜", "蔬菜"),
            ("雞蛋", "蛋"), ("鯖魚", "海鮮"), ("鮪魚罐頭", "海鮮"),
            ("香菇", "蔬菜"), ("乾香菇", "蔬菜"), ("罐裝香菇", "蔬菜"),
            ("新鮮菇類", "蔬菜"), ("蝦", "海鮮"), ("五香豆乾", "豆"),
        ]
        groups = [{"candidates": [name]} for name, _ in cases]
        groups += [{"candidates": [name]} for name in ("芒果", "白米", "牛奶", "牛肉麵", "塑膠盒")]
        adapted = result_for(*groups)
        items, suggestions = project_recognition(adapted.evidence)
        self.assertEqual([item["category"] for item in items], [expected for _, expected in cases])
        self.assertEqual([group[0]["categories"] for group in suggestions], [[expected] for _, expected in cases])
        self.assertEqual(len(adapted.evidence["ingredient_groups"]), len(groups))

    def test_recompute_by_candidate_and_keep_packaging_local(self):
        adapted = result_for({"candidates": ["芒果", "鯖魚"], "product_name": "芒果",
                              "expiry_date": "2026/12/30"})
        items, suggestions = project_recognition(adapted.evidence)
        self.assertEqual(suggestions, [[{"name": "鯖魚", "categories": ["海鮮"]}]])
        self.assertIsNone(items[0]["expiry_date"])
        self.assertEqual(items[0]["alternatives"], [])

    def test_food_and_receipt_share_contract_with_taiwan_purchase_day(self):
        request_clock = [datetime(2026, 12, 18, 15, 59, tzinfo=timezone.utc)]
        app = FastAPI()
        app.include_router(recognition.router)
        app.state.m2_food = lambda image, consent, mode: result_for(
            {"candidates": ["雞胸肉", "豬肉片"], "expiry_date": "2026/12/30", "storage_method": "冷藏"}
        )
        dependency = next(route for route in recognition.router.routes if route.name == "recognize")
        app.dependency_overrides[dependency.dependant.dependencies[0].call] = lambda: None
        saved_evidence = []

        def session():
            return nullcontext((SimpleNamespace(add=lambda row: saved_evidence.append(row.result_json)),
                                SimpleNamespace(id=1), None))

        async def request(mode):
            path = "/api/v1/ingredients/recognize"
            image = BytesIO()
            Image.new("RGB", (4, 4), "white").save(image, "PNG")
            payload = (b'--W2\r\nContent-Disposition: form-data; name="file"; filename="fixture.png"\r\n'
                       b"Content-Type: image/png\r\n\r\n" + image.getvalue() + b"\r\n")
            payload += b'--W2\r\nContent-Disposition: form-data; name="consent"\r\n\r\n1\r\n'
            payload += b"--W2--\r\n"
            events = []

            async def receive():
                request_clock[0] = datetime(2026, 12, 18, 16, 1, tzinfo=timezone.utc)
                return {"type": "http.request", "body": payload, "more_body": False}

            async def send(event):
                events.append(event)

            await app({"type": "http", "method": "POST", "scheme": "http", "path": path, "root_path": "",
                       "query_string": f"mode={mode}".encode(), "headers": [(b"content-type",
                       b"multipart/form-data; boundary=W2")], "http_version": "1.1"}, receive, send)
            self.assertEqual(events[0]["status"], 200)
            return json.loads(events[1]["body"])["data"]

        with patch.object(recognition, "datetime") as clock, patch.object(
            recognition, "authorized", side_effect=lambda _: session()
        ):
            clock.now.side_effect = lambda tz: request_clock[0].astimezone(tz)
            data = asyncio.run(request("food"))
            self.assertEqual(data["purchase_date"], "2026-12-18")
            self.assertEqual(set(data["items"][0]), {
                "name", "alternatives", "category", "expiry_date", "storage_method", "shelf_life"
            })
            self.assertEqual(data["items"][0]["expiry_date"], "2026-12-30")
            self.assertEqual(data["category_suggestions"][0][1]["categories"], ["肉"])
            self.assertEqual(data["items"][0]["storage_method"], "冷藏")
            self.assertEqual(saved_evidence[-1]["ingredient_groups"][0]["packaging_evidence"]["storage_method"], "冷藏")
            request_clock[0] = datetime(2026, 12, 18, 15, 59, tzinfo=timezone.utc)
            receipt = asyncio.run(request("receipt"))
            self.assertEqual(receipt, data)
            self.assertNotIn("confidence", receipt["items"][0])

    def test_openapi_keeps_storage_method_and_excludes_confidence(self):
        schema = create_app().openapi()
        item = schema["components"]["schemas"]["FoodRecognition"]["properties"]["items"]["items"]
        names = {"name", "alternatives", "category", "expiry_date", "storage_method", "shelf_life"}
        self.assertEqual(set(item["properties"]), names)
        self.assertEqual(set(item["required"]), names)
