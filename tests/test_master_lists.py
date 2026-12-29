"""固定清單 v2：清單本身、精選食譜資料、同義詞標準名都要符合。"""
import json
import unittest
from pathlib import Path

from backend.food_knowledge.domain.reference_lists import ALLERGEN_CATEGORIES, CUISINES, KITCHENWARE, NAME_FIXES, W1_ITEMS, recipe_problems
from backend.food_knowledge.domain.synonyms import SYNONYMS, canonical, same_food
from scripts.import_curated_recipes import validate

CURATED = Path(__file__).resolve().parents[1] / "data" / "recipes" / "wikibooks_curated.json"


class MasterListTests(unittest.TestCase):
    def test_list_sizes(self):
        self.assertEqual(len(W1_ITEMS), 9)
        self.assertEqual(len(ALLERGEN_CATEGORIES), 11)
        self.assertEqual(len(KITCHENWARE), 8)
        self.assertEqual(len(CUISINES), 6)

    def test_name_fixes_point_to_w1_items(self):
        self.assertTrue(set(NAME_FIXES.values()) <= set(W1_ITEMS))

    def test_recipe_problems(self):
        good = {"title": "番茄炒蛋", "cuisine_tag": "台式", "required_kitchenware": ["炒鍋"],
                "tags": ["過敏原:蛋"], "ingredients": [{"name": "牛番茄"}, {"name": "雞蛋"}]}
        self.assertEqual(recipe_problems(good), [])
        bad = {**good, "cuisine_tag": "中式", "required_kitchenware": ["砂鍋"],
               "tags": ["過敏原:乳製品"], "ingredients": [{"name": "番茄"}]}
        self.assertEqual(len(recipe_problems(bad)), 4)

    def test_curated_recipes_follow_master_lists(self):
        data = json.loads(CURATED.read_text(encoding="utf-8"))
        self.assertEqual(validate(data), [])
        for r in data["recipes"]:
            self.assertEqual(r["labels"]["cuisine"], r["cuisine_tag"], r["title"])
            self.assertTrue(set(r["labels"]["allergens"]) <= set(ALLERGEN_CATEGORIES), r["title"])

    def test_synonym_canonical_names_use_master_list_spelling(self):
        for wrong, right in NAME_FIXES.items():
            if wrong in {a for v in SYNONYMS.values() for a in v} or wrong in SYNONYMS:
                self.assertEqual(canonical(wrong), right)
        self.assertTrue(same_food("胡蘿蔔", "紅蘿蔔"))
        self.assertTrue(same_food("番茄", "牛番茄"))


if __name__ == "__main__":
    unittest.main()
