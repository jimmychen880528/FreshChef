"""D1 偵錯修正：外部食譜的過敏品種比對、英文油炸作法的少油判定、LLM 等待後改用最新庫存。全部離線。"""
import unittest
from datetime import date,timedelta
from backend.health_rules import is_low_oil_low_salt
from backend.recipe_rules import catalog_recipes
from backend.recipe_sources import meal_to_row
from backend.recipe_translate import FAILED_NOTE
from backend.recipes import refresh

DATA={"servings":2,"exclude_dislikes":True,"allow_missing":True,"prioritize_expiring":True,
      "low_oil_low_salt":False,"count":3,"difficulty":"all"}
FOODS=[{"id":1,"name":"雞蛋","expiry_date":date(2026,12,16)+timedelta(days=2)}]

def meal(ingredient,measure="100g",steps="Mix everything.\nCook for 10 minutes."):
    return {"idMeal":"1","strMeal":"Test Dish","strInstructions":steps,"strArea":"British",
            "strIngredient1":"Eggs","strMeasure1":"2",
            "strIngredient2":ingredient,"strMeasure2":measure}

class AllergenVarieties(unittest.TestCase):
    """固定清單讓成員單選「品種」（核桃、鮪魚、葡萄乾…）；英文食材翻不到中文時也要擋。"""
    def test_variety_allergy_blocks_untranslated_external_recipe(self):
        for en,variety in (("Walnuts","核桃"),("Cashew nuts","腰果"),("Tuna","鮪魚"),("Raisins","葡萄乾")):
            with self.subTest(variety=variety):
                row=meal_to_row(meal(en))
                self.assertEqual(catalog_recipes([row],DATA,FOODS,[],[{"kind":"allergen","name":variety}]),[])

    def test_unrelated_allergy_keeps_recipe(self):
        row=meal_to_row(meal("Walnuts"))
        self.assertEqual(len(catalog_recipes([row],DATA,FOODS,[],[{"kind":"allergen","name":"芒果"}])),1)

class EnglishFrying(unittest.TestCase):
    def test_deep_fried_external_recipe_is_not_low_oil(self):
        row=meal_to_row(meal("Vegetable Oil","for frying",steps="Heat the oil.\nDeep fry the eggs until golden."))
        self.assertFalse(is_low_oil_low_salt(row))

    def test_stir_fry_is_not_deep_frying(self):
        row=meal_to_row(meal("Spinach","100g",steps="Stir fry the spinach.\nAdd the eggs."))
        self.assertTrue(is_low_oil_low_salt(row))

class Refresh(unittest.TestCase):
    """LLM／翻譯等待期間庫存可能變動：存檔要用重新檢查後的食譜，只保留 LLM 的理由與翻譯。"""
    def fresh(self,available):
        return {"title":"Test Dish","source":"themealdb","source_url":"u","steps":["Mix."],"warnings":["新提醒"],
                "ingredients":[{"ingredient_id":1 if available else None,"name":"雞蛋","available":available}]}

    def test_uses_fresh_ingredients_and_keeps_translation(self):
        old={**self.fresh(True),"title":"測試菜","original_title":"Test Dish","steps":["混合。"],
             "warnings":["舊提醒"],"reason":"用掉雞蛋"}
        out=refresh([old],[self.fresh(False)])
        self.assertEqual(out[0]["ingredients"][0]["available"],False)
        self.assertEqual((out[0]["title"],out[0]["steps"],out[0]["reason"]),("測試菜",["混合。"],"用掉雞蛋"))
        self.assertEqual(out[0]["warnings"],["新提醒"])

    def test_keeps_translation_failed_note_and_drops_gone_recipes(self):
        old={**self.fresh(True),"warnings":["舊提醒",FAILED_NOTE],"reason":"r"}
        gone={**old,"title":"Other"}
        out=refresh([old,gone],[self.fresh(True)])
        self.assertEqual([r["title"] for r in out],["Test Dish"])
        self.assertEqual(out[0]["warnings"],["新提醒",FAILED_NOTE])

if __name__=="__main__":
    unittest.main()
