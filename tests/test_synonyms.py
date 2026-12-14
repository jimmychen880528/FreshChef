"""同義詞表的三種用途：推薦比對、效期／tip 品名、過敏與忌口。純函式離線測試。"""
import unittest
from datetime import date,timedelta
from backend.synonyms import SYNONYMS,canonical,same_food,group
from backend.recipe_rules import validate_candidate,conflict,catalog_recipes,missing_ingredients,oil_allergy_note
from backend.shelf_life_rules import estimate_expiry,lookup_tip

TODAY=date(2026,12,15)
DATA={"servings":2,"exclude_dislikes":True,"allow_missing":True,"prioritize_expiring":True,
      "low_oil_low_salt":False,"count":5,"difficulty":"all"}
def foods(*names):
    return [{"id":i+1,"name":n,"expiry_date":TODAY+timedelta(days=i+1)} for i,n in enumerate(names)]
def candidate(*names,title="測試料理"):
    return {"title":title,"difficulty":"easy","minutes":10,"steps":["煮熟"],"kitchenware_ids":[],
            "ingredients":[{"name":n,"quantity":1,"unit":"份"} for n in names]}
def allergen(name): return [{"kind":"allergen","name":name}]

class Table(unittest.TestCase):
    def test_canonical_and_groups(self):
        self.assertEqual(canonical(" 鮮奶 "),"牛奶");self.assertEqual(canonical("絞肉"),"豬肉")
        self.assertEqual(canonical("蛋"),"雞蛋");self.assertEqual(canonical("西瓜"),"西瓜")
        self.assertTrue(same_food("絞肉","豬肉") and same_food("豬肉","絞肉") and same_food("米飯","飯"))
        self.assertFalse(same_food("豬肉","牛肉") or same_food("洋蔥","青蔥") or same_food("蛋黃","雞蛋"))
        self.assertEqual(group("西瓜"),{"西瓜"})
        names=[n for k,v in SYNONYMS.items() for n in (k,*v)]
        self.assertEqual(len(names),len(set(names)))

class Recommend(unittest.TestCase):
    def test_inventory_synonym_satisfies_recipe_both_ways(self):
        for stock,recipe in (("鮮奶","牛奶"),("絞肉","豬肉"),("豬肉","絞肉"),("蛋","雞蛋"),("米飯","白飯"),("蕃茄","番茄")):
            with self.subTest(stock=stock,recipe=recipe):
                r=validate_candidate(candidate(recipe,"鹽"),DATA,foods(stock),[],[])
                self.assertEqual(r["ingredients"][0]["ingredient_id"],1)
                self.assertEqual(r["ingredients"][0]["name"],stock)  # 顯示庫存的名稱，完成料理時才對得上
                self.assertEqual(missing_ingredients(r["ingredients"]),[])
        r=validate_candidate(candidate("牛肉"),DATA,foods("絞肉"),[],[])
        self.assertEqual(missing_ingredients(r["ingredients"]),["牛肉"])

    def test_earliest_expiring_synonym_is_used(self):
        r=validate_candidate(candidate("豬肉"),DATA,foods("梅花肉","絞肉"),[],[])
        self.assertEqual(r["ingredients"][0]["ingredient_id"],1)

    def test_catalog_path_uses_synonyms(self):
        row={"title":"牛奶燉飯","difficulty":"easy","minutes":None,"steps":["煮"],"tags":[],"required_kitchenware":[],
             "ingredients":[{"name":"牛奶","quantity":1,"unit":"杯"},{"name":"白飯","quantity":1,"unit":"碗"}]}
        out=catalog_recipes([row],DATA,foods("鮮奶","米飯"),[],[])
        self.assertEqual(missing_ingredients(out[0]["ingredients"]),[])

class ShelfLife(unittest.TestCase):
    def rule(self,ident,food,days,storage="refrigerated"):
        return {"id":ident,"food_name":food,"category_id":None,"storage":storage,"opened":False,
                "days_min":days,"tip":f"tip-{food}","source_name":"來源"}
    def test_original_name_first_then_canonical(self):
        rules=[self.rule(1,"牛奶",90,"frozen"),self.rule(2,"鮮奶",80,"frozen"),self.rule(3,"盒裝豆腐",7),self.rule(4,"白飯",4)]
        self.assertEqual(lookup_tip(rules,"鮮奶","frozen",False),"tip-鮮奶")  # 原名優先
        self.assertEqual(lookup_tip(rules[:1],"鮮奶","frozen",False),"tip-牛奶")  # 找不到才用標準名
        self.assertEqual(estimate_expiry(rules,"米飯","refrigerated",TODAY)["estimated_date"],"2026-12-19")
        self.assertEqual(lookup_tip(rules,"盒裝豆腐","refrigerated",False),"tip-盒裝豆腐")
        # 規則名稱不展開：盒裝豆腐的規則不能套到板豆腐或豆腐；西瓜不在表中，仍然找不到。
        for name in ("板豆腐","豆腐","西瓜"):
            self.assertIsNone(lookup_tip(rules,name,"refrigerated",False),name)

class Allergy(unittest.TestCase):
    def test_strict_expansion_and_containment(self):
        self.assertTrue(conflict(["蛋炒飯"],allergen("蛋")))
        for text in ("雞蛋","蛋黃","蛋白","皮蛋","鵪鶉蛋"):
            self.assertTrue(conflict([text],allergen("蛋")),text)
        self.assertTrue(conflict(["蛋"],allergen("雞蛋")))
        self.assertTrue(conflict(["鮮奶"],allergen("牛奶")) and conflict(["牛奶"],allergen("鮮乳")) and conflict(["奶油"],allergen("鮮奶")))
        self.assertTrue(conflict(["絞肉"],[{"kind":"avoid","name":"豬肉"}]))
        self.assertTrue(conflict(["花生醬"],allergen("花生")))

    def test_known_false_positives_removed(self):
        self.assertFalse(conflict(["雞肉"],allergen("蛋")))
        self.assertFalse(conflict(["雞胸肉"],allergen("蛋")))
        for a in ("牛奶","花生","芝麻"):
            self.assertFalse(conflict(["食用油"],allergen(a)),a)
        self.assertFalse(conflict(["白米"],allergen("蝦")))

    def test_sesame_oils_excluded_for_sesame_allergy(self):
        for oil in ("香油","麻油","黑麻油","芝麻油"):
            self.assertTrue(conflict([oil],allergen("芝麻")),oil)
            self.assertIsNone(validate_candidate(candidate("雞蛋",oil),DATA,foods("雞蛋"),[],allergen("芝麻")),oil)
        self.assertTrue(conflict(["麻油雞"],allergen("芝麻")))

    def test_generic_oil_warns_but_keeps_recipe(self):
        for who,expected in ((allergen("花生"),"家庭成員有花生過敏：請確認食用油不是花生油。"),
                             (allergen("芝麻"),"家庭成員有芝麻過敏：請確認食用油不是芝麻油。"),
                             (allergen("花生")+allergen("芝麻"),"家庭成員有花生、芝麻過敏：請確認食用油不是花生油／芝麻油。")):
            r=validate_candidate(candidate("雞蛋","食用油"),DATA,foods("雞蛋"),[],who)
            self.assertIsNotNone(r);self.assertEqual(r["warnings"][-1],expected)
        self.assertIsNone(oil_allergy_note(["沙拉油"],allergen("牛奶")))
        self.assertIsNone(oil_allergy_note(["雞蛋","鹽"],allergen("花生")))
        self.assertIsNone(oil_allergy_note(["食用油"],[{"kind":"dislike","name":"花生"}]))
        row={"title":"炒蛋","difficulty":"easy","minutes":None,"steps":["炒"],"tags":[],"required_kitchenware":[],
             "ingredients":[{"name":"雞蛋","quantity":2,"unit":"顆"},{"name":"食用油","quantity":1,"unit":"適量"}]}
        out=catalog_recipes([row],DATA,foods("雞蛋"),[],allergen("花生"))
        self.assertIn("家庭成員有花生過敏：請確認食用油不是花生油。",out[0]["warnings"])

    def test_catalog_allergen_tags(self):
        row={"title":"布丁","difficulty":"easy","minutes":None,"steps":["蒸"],"tags":["過敏原:蛋"],"required_kitchenware":[],
             "ingredients":[{"name":"鮮奶","quantity":1,"unit":"杯"}]}
        self.assertEqual(catalog_recipes([row],DATA,foods("牛奶"),[],allergen("雞蛋")),[])
        self.assertEqual(len(catalog_recipes([row],DATA,foods("牛奶"),[],[])),1)
