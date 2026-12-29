"""少油少鹽判定（health_rules）與 catalog 推薦篩選：純函式離線測試。"""
import unittest
from datetime import date,timedelta
from backend.food_knowledge.domain.health import assess, is_low_oil_low_salt, OIL_ML_PER_SERVING, SALT_G_PER_SERVING
from backend.recipes.application.validation import catalog_recipes

def row(*items,servings=2,steps=("煮熟",),tags=(),title="測試"):
    return {"title":title,"difficulty":"easy","minutes":None,"servings":servings,"steps":list(steps),"tags":list(tags),
            "required_kitchenware":[],"ingredients":[{"name":n,"quantity":q,"unit":u} for n,q,u in items]}

class Assess(unittest.TestCase):
    def test_thresholds_are_per_serving(self):
        self.assertEqual((OIL_ML_PER_SERVING,SALT_G_PER_SERVING),(10,2))
        a=assess(row(("食用油",20,"毫升"),("鹽",4,"克"),("雞蛋",2,"顆")))
        self.assertEqual((a["oil_ml"],a["salt_g"],a["low"]),(10,2,True))  # 剛好等於門檻仍算少油少鹽
        a=assess(row(("食用油",21,"毫升"),("鹽",4,"克")))
        self.assertFalse(a["low"]);self.assertEqual(a["reasons"],["每人份油約 10.5 毫升，超過 10"])
        self.assertTrue(assess(row(("食用油",40,"毫升"),servings=4))["low"])
        self.assertFalse(assess(row(("食用油",40,"毫升"),servings=1))["low"])

    def test_units_and_unspecified_amounts(self):
        self.assertEqual(assess(row(("醬油",2,"大匙")))["salt_g"],2.2)     # 30 毫升 × 15% ÷ 2 人
        self.assertEqual(assess(row(("鹽",1,"茶匙")))["salt_g"],2.5)
        self.assertEqual(assess(row(("鹽",1,"匙")))["salt_g"],7.5)       # 沒寫大小當大匙（估多）
        self.assertEqual(assess(row(("鹽",1,"適量")))["salt_g"],1.5)     # 適量：整道約半茶匙（3 克）
        self.assertTrue(assess(row(("鹽",1,"適量"),("食用油",1,"適量")))["low"])  # 只寫「適量」的家常菜可通過
        self.assertFalse(assess(row(("鹽",1,"適量"),("醬油",1,"適量")))["low"])  # 3 + 15×15% = 5.25 克 ÷ 2 > 2
        self.assertEqual(assess(row(("食用油",1,"適量")))["oil_ml"],7.5) # 適量：整道約 1 大匙
        self.assertEqual(assess(row(("醬油",5,"滴")))["salt_g"],0.0)
        self.assertEqual(assess(row(("鹽","1","克")))["salt_g"],1.5)     # 數量格式不對也用估計值，不會失敗

    def test_fat_and_sauce_factors(self):
        self.assertEqual(assess(row(("奶油",20,"克")))["oil_ml"],8.0)
        self.assertEqual(assess(row(("鮮奶油",250,"毫升"),servings=4))["oil_ml"],21.9)
        self.assertEqual(assess(row(("番茄醬",4,"湯匙")))["salt_g"],1.5)
        self.assertEqual(assess(row(("雞蛋",1,"顆"),("糖",1,"適量"))),
                         {"low":True,"fried":False,"oil_ml":0,"salt_g":0,"reasons":[]})

    def test_frying(self):
        self.assertFalse(is_low_oil_low_salt(row(tags=["料理方式:炸"])))
        for step in ("下鍋油炸 3 分鐘","炸至金黃","鍋裡放多點油","兩面煎炸"):
            a=assess(row(steps=[step]))
            self.assertEqual(a["reasons"],["有油炸或大量用油的步驟"],step)
        for step in ("拌入炸醬","兩面煎至金黃","熱油鍋後下菜"):
            self.assertTrue(is_low_oil_low_salt(row(steps=[step])),step)

class CatalogFilter(unittest.TestCase):
    TODAY=date(2026,12,15)
    FOODS=[{"id":1,"name":"雞蛋","expiry_date":TODAY+timedelta(days=1)}]
    DATA={"servings":2,"exclude_dislikes":True,"allow_missing":True,"prioritize_expiring":True,
          "low_oil_low_salt":False,"count":5,"difficulty":"all"}
    def test_only_low_oil_low_salt_kept_when_requested(self):
        light=row(("雞蛋",2,"顆"),("鹽",1,"克"),title="蒸蛋")
        heavy=row(("雞蛋",2,"顆"),("食用油",100,"毫升"),title="炸蛋")
        both=[light,heavy]
        self.assertEqual([r["title"] for r in catalog_recipes(both,self.DATA,self.FOODS,[],[])],["蒸蛋","炸蛋"])
        self.assertEqual([r["title"] for r in catalog_recipes(both,{**self.DATA,"low_oil_low_salt":True},self.FOODS,[],[])],["蒸蛋"])
        self.assertEqual(catalog_recipes([heavy],{**self.DATA,"low_oil_low_salt":True},self.FOODS,[],[]),[])
