"""Python 3.12 離線交付驗收。所有圖片、會員與辨識回覆皆為合成。"""

import hashlib
import json
import unittest
from contextlib import contextmanager
from io import BytesIO
from pathlib import Path
from unittest.mock import Mock
from urllib.error import HTTPError

from fastapi.testclient import TestClient
from PIL import Image

from ..camera_image import prepare_mobile_image
from ..gemini_e_core import ReservationDenied
from ..team_recognition import MAX_FILE, PATH, CatalogMatch, FoodRecognitionService, TeamRecognition
from .mock_host import FOOD, MOCK_TOKEN, RECEIPT, create_mock_app


def image(fmt="PNG", size=(12, 8), orientation=None, animated=False):
    output = BytesIO()
    alpha = fmt == "PNG"
    frame = Image.new("RGBA" if alpha else "RGB", size, (255, 0, 0, 0) if alpha else "red")
    options = {}
    if orientation is not None:
        exif = Image.Exif()
        exif[274] = orientation
        options["exif"] = exif
    if animated:
        options.update(save_all=True, append_images=[Image.new(frame.mode, size, "blue")], duration=100)
    frame.save(output, fmt, **options)
    return output.getvalue()


def envelope(raw=FOOD):
    text = raw if isinstance(raw, str) else json.dumps(raw, ensure_ascii=False)
    return {"candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": text}]}}]}


class DeliveryTests(unittest.TestCase):
    def setUp(self):
        self.source = image()
        self.headers = {"Authorization": f"Bearer {MOCK_TOKEN}"}
        self.evidence = []
        self.engine = TeamRecognition()

    @contextmanager
    def client(self, **overrides):
        with TestClient(create_mock_app(
            save_evidence=lambda member, evidence: self.evidence.append((member, evidence)), **overrides,
        )) as client:
            yield client

    def upload(self, client, source=None, *, mode=None, headers=None, field="file"):
        params = {} if mode is None else {"mode": mode}
        return client.post(PATH, params=params, headers=self.headers if headers is None else headers,
                           files={field: ("test.png", self.source if source is None else source, "image/png")})

    def make_service(self, *, authorize=None, transport=None, ledger=None):
        # 測試字串只通過本機替代傳輸，無真實供應商憑證。
        return FoodRecognitionService(
            enabled=True, authorize=authorize if authorize is not None else lambda *_: True,
            transport=transport if transport is not None else Mock(return_value=envelope()),
            ledger=ledger if ledger is not None else Mock(), api_key="offline-fixture",
        )

    def test_frozen_assets_and_mapping_load(self):
        root = Path(__file__).resolve().parents[1]
        expected = {
            "e_prompt.txt": "8d4e4647fa02e264dcbfb4f7ee893115ff42be9c42eef672e2f0e27eabbb8864",
            "e_schema.json": "c64ef8e2c93582e10071bb0c93e4076e06240f5a1f81d9018f3f3119ba1bda8f",
        }
        for filename, digest in expected.items():
            self.assertEqual(hashlib.sha256((root / "gemini_e_assets" / filename).read_bytes()).hexdigest(), digest)
        self.assertEqual(len(self.engine.adapter._foods), 53)

    def test_single_route_and_openapi_request(self):
        app = create_mock_app()
        # FastAPI 0.168 保留被掛載的 router，舊版則直接展開路由。
        routes = [child for route in app.routes
                  for child in getattr(getattr(route, "original_router", None), "routes", [route])]
        self.assertEqual(sum(getattr(route, "path", None) == PATH for route in routes), 1)
        operation = app.openapi()["paths"][PATH]["post"]
        self.assertEqual(operation["operationId"], "post_ingredients_recognize")
        self.assertIn("HTTPBearer", operation["security"][0])
        self.assertEqual(operation["requestBody"]["content"]["multipart/form-data"]["schema"]["required"], ["file"])
        self.assertEqual(operation["parameters"][0]["schema"]["enum"], ["food", "receipt"])

    def test_membership_blocks_food_and_receipt(self):
        food, receipt = Mock(), Mock()
        with self.client(food=food, receipt=receipt) as client:
            for mode in ("food", "receipt"):
                self.assertEqual(self.upload(client, mode=mode, headers={}).status_code, 401)
                revoked = {"Authorization": "Bearer m2-mock-revoked"}
                self.assertEqual(self.upload(client, mode=mode, headers=revoked).status_code, 403)
        food.assert_not_called()
        receipt.assert_not_called()

    def test_receipt_delegation(self):
        food = Mock()
        receipt = Mock(return_value=RECEIPT)
        with self.client(food=food, receipt=receipt) as client:
            self.assertEqual(self.upload(client, mode="receipt").json(), RECEIPT)
        food.assert_not_called()
        receipt.assert_called_once_with(MOCK_TOKEN, self.source)
        self.assertEqual(self.evidence, [])

    def test_food_six_fields_and_private_evidence(self):
        with self.client() as client:
            response = self.upload(client)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"success": True, "data": {"items": [
            {"name": "嫩豆腐", "alternatives": ["板豆腐"], "category": "豆製品",
             "expiry_date": None, "storage_method": None, "shelf_life": None},
            {"name": "空心菜", "alternatives": ["青江菜", "青菜"], "category": "蔬菜",
             "expiry_date": None, "storage_method": "須冷藏", "shelf_life": "5 天"},
        ]}})
        member, result = self.evidence[0]
        self.assertEqual(member, MOCK_TOKEN)
        group = result["ingredient_groups"][0]
        self.assertEqual(group["packaging_evidence"]["weight"], "300g")
        self.assertEqual(group["packaging_evidence"]["product_name"], "測試用商品名稱")
        self.assertEqual(group["candidates"][0]["original_name"], "某品牌嫩豆腐 300g")
        self.assertIsNone(group["candidates"][0]["catalog_id"])
        self.assertNotIn('"confidence"', json.dumps(result))

    def test_order_null_empty_alternatives_and_dates(self):
        result = self.engine.adapt({"status": "ok", "raw": {"ingredients": [
            {"candidates": ["歐芹", "巴西里", "香菜"], "expiry_date": "2026-12-23"},
            {"candidates": ["品牌:不明"], "expiry_date": "12/23"},
            {"candidates": ["皇宮菜"]},
            {"candidates": ["去皮雞胸肉", "雞胸肉"]},
        ]}})
        first, unknown, unmapped, repeated = result.body["data"]["items"]
        self.assertEqual((first["name"], first["alternatives"], first["expiry_date"]),
                         ("歐芹", ["巴西里", "香菜"], "2026-12-23"))
        self.assertEqual(unknown, dict(name=None, alternatives=[], category=None,
                                       expiry_date=None, storage_method=None, shelf_life=None))
        self.assertEqual(unmapped["name"], "皇宮菜")
        self.assertEqual(repeated["alternatives"], [])

    def test_tomato_candidates_keep_granularity_and_both_orders(self):
        candidate_lists = [["牛番茄", "番茄"], ["番茄", "牛番茄"]]
        result = self.engine.adapt({"status": "ok", "raw": {"ingredients": [
            {"candidates": candidates, "product_name": "品名：牛番茄"} for candidates in candidate_lists
        ]}})
        self.assertEqual([[row["name"], *row["alternatives"]] for row in result.body["data"]["items"]], candidate_lists)
        for group, names in zip(result.evidence["ingredient_groups"], candidate_lists, strict=True):
            self.assertEqual([row["original_name"] for row in group["candidates"]], names)
            self.assertEqual({row["basic_name"] for row in group["candidates"]}, {"番茄"})
            self.assertEqual(group["packaging_evidence"]["product_name"], "品名：牛番茄")

    def test_garlic_display_and_catalog_mapping(self):
        lookup = Mock(return_value=CatalogMatch(7))
        result = self.engine.adapt({"raw": {"ingredients": [{"candidates": ["蒜頭", "大蒜", "蒜頭"]}]}},
                                   lookup_catalog=lookup)
        item = result.body["data"]["items"][0]
        self.assertEqual((item["name"], item["alternatives"]), ("大蒜", []))
        candidates = result.evidence["ingredient_groups"][0]["candidates"]
        self.assertEqual([row["original_name"] for row in candidates], ["蒜頭", "大蒜", "蒜頭"])
        self.assertEqual({row["basic_name"] for row in candidates}, {"蒜頭"})
        self.assertEqual({row["catalog_id"] for row in candidates}, {7})
        self.assertEqual([call.args[0] for call in lookup.call_args_list], ["蒜頭"] * 3)

    def test_expiry_projection_preserves_original_evidence(self):
        examples = {
            "2026/12/15": "2026-12-15",
            " ２０２６．１２．５　": "2026-12-05",
            "2026-1-5": "2026-01-05",
            "有效日期：西元2026年12月15日": "2026-12-15",
            "民國 113 年 2 月 29 日": "2024-02-29",
            "民國115/12/15": "2026-12-15",
            "20261215": "2026-12-15",
            "2026-02-29": None,
            "2026/12-15": None,
            "有效日期：2026 年 12 月": None,
            "製造日期：2026/12/15": None,
            "2026/12/15 或 2026/12/16": None,
            "12/15/2026": None,
            "115/12/15": None,
            "民國0/12/15": None,
            "5 天": None,
            None: None,
        }
        for raw, expected in examples.items():
            with self.subTest(raw=raw):
                item = {"candidates": ["雞胸肉"], "shelf_life": "5 天"}
                if raw is not None:
                    item["expiry_date"] = raw
                result = self.engine.adapt({"status": "ok", "raw": {"ingredients": [item]}})
                self.assertEqual(result.body["data"]["items"][0]["expiry_date"], expected)
                self.assertEqual(result.evidence["ingredient_groups"][0]["packaging_evidence"]["expiry_date"], raw)

    def test_catalog_lookup_only_affects_internal_evidence(self):
        match = Mock(return_value=CatalogMatch(17, (23,)))
        result = self.engine.adapt({"raw": {"ingredients": [{"candidates": ["紅蘿蔔", "青江菜"]}]}},
                                   lookup_catalog=match)
        match.assert_called_once_with("紅蘿蔔")
        stored = result.evidence["ingredient_groups"][0]["candidates"][0]
        self.assertEqual((stored["catalog_id"], stored["category_ids"]), (17, [23]))
        self.assertNotIn("catalog_id", result.body["data"]["items"][0])

    def test_empty_response(self):
        with self.client(food=self.make_service(transport=Mock(return_value=envelope({"ingredients": []})))) as client:
            response = self.upload(client)
        self.assertEqual(response.json(), {"success": True, "data": {"items": []}})

    def test_multipart_and_mode_errors(self):
        food = Mock()
        with self.client(food=food) as client:
            self.assertEqual(self.upload(client, mode="other").status_code, 400)
            self.assertEqual(self.upload(client, field="image").status_code, 400)
            self.assertEqual(client.post(PATH, headers=self.headers, json={}).status_code, 400)
            parts = [("file", ("a.png", self.source)), ("file", ("b.png", self.source))]
            self.assertEqual(client.post(PATH, headers=self.headers, files=parts).status_code, 400)
        food.assert_not_called()

    def test_file_and_pixel_limits(self):
        food = Mock()
        with self.client(food=food) as client:
            self.assertEqual(self.upload(client, b"x" * (MAX_FILE + 1)).status_code, 413)
            self.assertEqual(self.upload(client, image("JPEG", (5000, 4001))).status_code, 413)
            self.assertEqual(self.upload(client, b"").status_code, 400)
        food.assert_not_called()

    def test_image_type_invalid_and_multiple_frames(self):
        food = Mock()
        with self.client(food=food) as client:
            for payload in (b"bad", image("GIF"), image(animated=True), self.source[:25]):
                with self.subTest(length=len(payload)):
                    self.assertEqual(self.upload(client, payload).status_code, 415)
        food.assert_not_called()

    def test_pillow_image_rotation_alpha_and_size(self):
        jpeg, meta = prepare_mobile_image(image(size=(1600, 800), orientation=6))
        self.assertEqual(meta["input_size"], (768, 1536))
        with Image.open(BytesIO(jpeg)) as decoded:
            self.assertEqual(decoded.mode, "RGB")
            self.assertEqual(decoded.getpixel((0, 0)), (255, 255, 255))
            self.assertNotIn(274, decoded.getexif())

    def test_provider_disabled_or_incomplete(self):
        outbound = Mock()
        for service in (FoodRecognitionService(transport=outbound),
                        FoodRecognitionService(enabled=True, transport=outbound)):
            with self.client(food=service) as client:
                response = self.upload(client)
            self.assertEqual(response.status_code, 503)
            self.assertEqual(response.json()["error"]["code"], "SERVICE_UNAVAILABLE")
        outbound.assert_not_called()
        self.assertEqual(self.evidence, [])

    def test_denied_authorization_or_budget_never_sends(self):
        denied, ledger, outbound = Mock(return_value=False), Mock(), Mock()
        with self.client(food=self.make_service(authorize=denied, ledger=ledger, transport=outbound)) as client:
            self.assertEqual(self.upload(client).status_code, 503)
        denied.assert_called_once_with(MOCK_TOKEN, hashlib.sha256(self.source).hexdigest())
        ledger.reserve.assert_not_called()
        ledger.reserve.side_effect = ReservationDenied
        with self.client(food=self.make_service(ledger=ledger, transport=outbound)) as client:
            self.assertEqual(self.upload(client).status_code, 503)
        ledger.reserve.assert_called_once()
        outbound.assert_not_called()
        ledger.settle.assert_not_called()

    def test_authorized_transmission_and_settlement(self):
        ledger, outbound = Mock(), Mock(return_value=envelope())
        with self.client(food=self.make_service(ledger=ledger, transport=outbound)) as client:
            response = self.upload(client)
        self.assertEqual(response.status_code, 200)
        outbound.assert_called_once()
        request_id, fingerprint, channel = ledger.reserve.call_args.args
        self.assertEqual((len(fingerprint), channel, ledger.reserve.call_args.kwargs), (64, "verification", {"retry": False}))
        ledger.settle.assert_called_once()
        self.assertEqual(ledger.settle.call_args.args[0], request_id)
        self.assertEqual(self.evidence[0][1]["request_id"], request_id)

    def test_timeout_quota_and_invalid_json_keep_error_envelope(self):
        quota = HTTPError("https://example.invalid", 429, "quota", None, None)
        for outbound in (Mock(side_effect=TimeoutError), Mock(side_effect=quota),
                         Mock(return_value=envelope("INVALID"))):
            with self.subTest(outbound=outbound):
                ledger = Mock()
                with self.client(food=self.make_service(ledger=ledger, transport=outbound)) as client:
                    response = self.upload(client)
                self.assertEqual(response.status_code, 503)
                self.assertEqual(response.json()["error"]["code"], "SERVICE_UNAVAILABLE")
                outbound.assert_called_once()
                ledger.settle.assert_called_once()
        self.assertEqual(self.evidence, [])
