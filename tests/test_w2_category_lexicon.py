"""逐項驗證補充詞表及公開投影的順位、包裝與證據。"""

import json
from copy import deepcopy
from pathlib import Path
from unittest import TestCase

from backend.m2.team_recognition import TeamRecognition
from backend.intake.infrastructure.category_projection import OFFICIAL_CATEGORIES, project_recognition


def adapted(*groups):
    return TeamRecognition().adapt({"status": "ok", "http_status": 200, "finish_reason": "STOP",
                                    "raw": {"ingredients": list(groups)}})


class W2CategoryLexiconTest(TestCase):
    def test_every_shipped_standard_and_alias_projects(self):
        path = Path(__file__).resolve().parents[1] / "backend/m2/data/w2_recognition_categories.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        expected = {name: (name, value[0]) for name, value in data["names"].items()}
        for alias, (name, _) in data["aliases"].items():
            self.assertNotIn(alias, expected)
            expected[alias] = expected[name]
        cases = list(expected.items())

        # 每份合成回覆在既有單次群組上限內，保持與正常 Adapter 路徑一致。
        for start in range(0, len(cases), 50):
            batch = cases[start:start + 50]
            response = adapted(*({"candidates": [name]} for name, _ in batch))
            self.assertEqual(response.status_code, 200)
            items, suggestions = project_recognition(response.evidence)
            self.assertEqual(len(items), len(batch))
            for (original, (name, category)), item, group in zip(batch, items, suggestions, strict=True):
                with self.subTest(original=original):
                    self.assertIn(category, OFFICIAL_CATEGORIES)
                    self.assertEqual((item["name"], item["category"]), (name, category))
                    self.assertEqual(group, [{"name": name, "categories": [category]}])

    def test_original_evidence_and_first_candidate_packaging_are_preserved(self):
        response = adapted(
            {"candidates": ["韭菜花", "韭菜"], "product_name": "韭菜花 300g",
             "expiry_date": "2026/12/30", "storage_method": "冷藏", "shelf_life": "3天"},
            {"candidates": ["紅薯", "地瓜"]},
            {"candidates": ["番茄", "牛番茄"], "product_name": "牛番茄"},
            {"candidates": ["黃色南瓜", "栗子南瓜"]},
            {"candidates": ["豬後腿肉", "豬肉"]},
            {"candidates": ["芒果", "羊肉片"], "expiry_date": "2026/12/31"},
        )
        before = deepcopy(response.evidence)
        items, suggestions = project_recognition(response.evidence)
        self.assertEqual(response.evidence, before)
        self.assertEqual([(item["name"], item["alternatives"]) for item in items], [
            ("韭菜花", ["韭菜"]), ("地瓜", []), ("番茄", ["牛番茄"]),
            ("黃色南瓜", ["栗子南瓜"]), ("豬後腿肉", ["豬肉"]), ("羊肉片", []),
        ])
        self.assertEqual([entry["name"] for entry in suggestions[0]], ["韭菜花", "韭菜"])
        self.assertEqual(items[0]["expiry_date"], "2026-12-30")
        self.assertEqual(items[0]["storage_method"], "冷藏")
        self.assertEqual(items[0]["shelf_life"], "3天")
        self.assertIsNone(items[-1]["expiry_date"])
        for group in response.evidence["ingredient_groups"]:
            for candidate in group["candidates"]:
                self.assertIsNone(candidate["catalog_id"])

    def test_coverage_fix_retains_first_candidate_and_its_packaging(self):
        response = adapted(
            {"candidates": ["豬五花肉片", "豬五花肉"], "expiry_date": "2026.12.24",
             "storage_method": "請冷藏於7℃以下", "weight": "227g"},
            {"candidates": ["雞肉丁", "雞胸肉"], "storage_method": "真空包裝"},
            {"candidates": ["芒果", "羊肉片"], "expiry_date": "2026-12-31",
             "storage_method": "常溫", "shelf_life": "3天"},
        )
        evidence = deepcopy(response.evidence)
        items, _ = project_recognition(response.evidence)
        self.assertEqual(items[0], {
            "name": "豬五花肉片", "alternatives": ["豬五花肉"], "category": "肉",
            "expiry_date": "2026-12-24", "storage_method": "請冷藏於7℃以下", "shelf_life": None,
        })
        # 雞肉丁維持原順位，標示的包裝形態仍保留給首選，不能據此推定部位或冷藏條件。
        self.assertEqual((items[1]["name"], items[1]["alternatives"], items[1]["storage_method"]),
                         ("雞肉丁", ["雞胸肉"], "真空包裝"))
        self.assertEqual(items[2]["name"], "羊肉片")
        for field in ("expiry_date", "storage_method", "shelf_life"):
            self.assertIsNone(items[2][field])
        self.assertEqual(response.evidence, evidence)
        self.assertEqual(evidence["ingredient_groups"][0]["packaging_evidence"]["weight"], "227g")

    def test_supplement_preserves_scope_and_avoids_ambiguous_aliases(self):
        excluded = ("芒果", "木瓜", "食用油", "豬油渣", "雞胸骨湯", "鹹豆漿", "無鹽奶油",
                    "鮮奶", "白米", "黑胡椒", "土豆", "牛肉麵", "發票")
        accepted = ("香菜", "九層塔", "豆干", "海鮮", "黃豆", "鵪鶉蛋", "小黃瓜", "小黃魚", "香菇", "大豆")
        response = adapted(*({"candidates": [name]} for name in (*excluded, *accepted)))
        items, _ = project_recognition(response.evidence)
        self.assertEqual([(item["name"], item["category"]) for item in items], [
            ("香菜", "蔬菜"), ("九層塔", "蔬菜"), ("豆乾", "豆"), ("海鮮", "海鮮"),
            ("黃豆", "豆"), ("鵪鶉蛋", "蛋"), ("小黃瓜", "蔬菜"), ("小黃魚", "海鮮"),
            ("香菇", "蔬菜"), ("大豆", "豆"),
        ])
