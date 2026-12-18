"""AI 未設定時由 recipe_catalog 推薦：純函式離線測試。"""
import os,unittest
from datetime import date,timedelta
from unittest.mock import patch
from backend import ai_provider
from backend.recipe_rules import catalog_candidate,catalog_recipes,rank_recipes,stock_tier,rank_group,CATALOG_NOTE,WARNING

TODAY=date(2026,12,14)
TOOLS=[{"id":1,"name":"炒鍋"},{"id":2,"name":"電鍋"}]
FOODS=[{"id":10,"name":"雞蛋","expiry_date":TODAY+timedelta(days=1)},
       {"id":11,"name":"高麗菜","expiry_date":TODAY+timedelta(days=6)}]
DATA={"servings":2,"exclude_dislikes":True,"allow_missing":True,"prioritize_expiring":True,
      "low_oil_low_salt":False,"count":3,"difficulty":"all"}

def row(title,names,tools=("炒鍋",),minutes=None,difficulty="easy",tags=()):
    return {"title":title,"difficulty":difficulty,"minutes":minutes,"steps":["煮熟"],"tags":list(tags),
            "required_kitchenware":list(tools),"ingredients":[{"name":n,"quantity":1,"unit":"適量"} for n in names]}

class CatalogCandidate(unittest.TestCase):
    def test_minimal_conversion(self):
        raw=catalog_candidate(row("炒蛋",["雞蛋","ＥＧＧ","egg","鹽"],tools=("炒鍋","炒鍋","烤箱"),minutes=None),TOOLS)
        self.assertEqual([i["name"] for i in raw["ingredients"]],["雞蛋","ＥＧＧ","鹽"])  # NFKC＋casefold 後重複只留一筆
        self.assertEqual(raw["kitchenware_ids"],[1])  # 名稱對應 ID；對不到的「烤箱」略過
        self.assertEqual(raw["minutes"],1)
        self.assertEqual(raw["warnings"],[CATALOG_NOTE])

class CatalogRecipes(unittest.TestCase):
    def run_rows(self,rows,data=DATA,restrictions=(),foods=FOODS):
        return catalog_recipes(rows,data,foods,TOOLS,list(restrictions))

    def test_needs_one_inventory_match_and_keeps_null_minutes(self):
        out=self.run_rows([row("炒蛋",["雞蛋","鹽"]),row("只有調味料",["鹽","醬油"]),row("牛排",["牛肉"])])
        self.assertEqual([r["title"] for r in out],["炒蛋"])
        r=out[0]
        self.assertIsNone(r["minutes"])
        self.assertEqual(r["warnings"],[WARNING,CATALOG_NOTE])
        self.assertEqual(r["required_kitchenware"],["炒鍋"])
        self.assertEqual(r["tool_ids"],[1])
        self.assertEqual([(i["ingredient_id"],i["available"]) for i in r["ingredients"]],[(10,True),(None,True)])

    def test_missing_ingredient_and_allow_missing(self):
        rows=[row("高麗菜炒肉",["高麗菜","豬肉"])]
        r=self.run_rows(rows)[0]
        self.assertEqual([i["available"] for i in r["ingredients"]],[True,False])
        self.assertEqual(self.run_rows(rows,{**DATA,"allow_missing":False}),[])

    def test_allergen_from_ingredients_and_from_catalog_tags(self):
        egg=row("炒蛋",["雞蛋"]);soy=row("燙青菜",["高麗菜","醬油"],tags=["過敏原:大豆"])
        self.assertEqual(self.run_rows([egg,soy],restrictions=[{"kind":"allergen","name":"蛋"}]),[self.run_rows([soy])[0]])
        # 食材只有「醬油」比不出大豆，靠 catalog 的過敏原標籤排除。
        self.assertEqual([r["title"] for r in self.run_rows([egg,soy],restrictions=[{"kind":"allergen","name":"大豆"}])],["炒蛋"])
        disliked=[{"kind":"dislike","name":"高麗菜"}]
        self.assertEqual([r["title"] for r in self.run_rows([egg,soy],restrictions=disliked)],["炒蛋"])
        kept=self.run_rows([soy],{**DATA,"exclude_dislikes":False},disliked)
        self.assertIn("含登記忌口或不喜歡食材，請確認。",kept[0]["warnings"])

    def test_kitchenware_not_excluded_difficulty_and_no_primary(self):
        rows=[row("炒蛋",["雞蛋"]),row("蒸高麗菜",["高麗菜"],tools=("電鍋",),difficulty="medium")]
        # 只勾選電鍋：需要炒鍋的「炒蛋」不被排除（排序與提醒由 rank_recipes／kitchenware_note 處理）。
        self.assertEqual([r["title"] for r in self.run_rows(rows,{**DATA,"kitchenware_ids":[2]})],["炒蛋","蒸高麗菜"])
        self.assertEqual([r["title"] for r in self.run_rows(rows,{**DATA,"difficulty":"easy"})],["炒蛋"])
        self.assertEqual([r["title"] for r in self.run_rows(rows,{**DATA,"primary_ingredient_id":11})],["炒蛋","蒸高麗菜"])

    def test_malformed_rows_are_skipped(self):
        bad_qty=row("炒蛋",["雞蛋"]);bad_qty["ingredients"][0]["quantity"]="1"
        bad_difficulty=row("炒蛋2",["雞蛋"],difficulty="普通")
        missing_key=row("炒蛋3",["雞蛋"]);del missing_key["steps"]
        self.assertEqual(self.run_rows([bad_qty,bad_difficulty,missing_key,row("ok",["雞蛋"])])[0]["title"],"ok")
        self.assertEqual(len(self.run_rows([bad_qty,bad_difficulty,missing_key])),0)

    def test_rank_and_count_reused(self):
        rows=[row(f"高麗菜{i}",["高麗菜"]) for i in range(4)]+[row("炒蛋",["雞蛋"])]
        top=rank_recipes(self.run_rows(rows),DATA,FOODS,TODAY)
        self.assertEqual(len(top),3)
        self.assertEqual(top[0]["title"],"炒蛋")  # 雞蛋即期，prioritize_expiring 時優先

class StockTier(unittest.TestCase):
    """使用者指定的優先順序：全部有庫存 → 有庫存的至少一半 → 不到一半 → 全部要買；常備調味料不算。"""
    def recipe(self,have,lack,staples=("鹽",),tools=()):
        ing=[{"name":f"有{n}","available":True} for n in range(have)]+[{"name":f"缺{n}","available":False} for n in range(lack)]
        return {"ingredients":ing+[{"name":x,"available":True} for x in staples],"tool_ids":list(tools)}
    def test_tiers(self):
        cases=[((2,0),0),((1,1),1),((3,1),1),((1,2),2),((1,3),2),((0,2),3)]
        for (have,lack),tier in cases:
            with self.subTest(have=have,lack=lack):self.assertEqual(stock_tier(self.recipe(have,lack)),tier)
        self.assertEqual(stock_tier(self.recipe(0,0)),0)   # 只有調味料＝不用另外買
    def test_tier_before_kitchenware(self):
        # 缺廚具但食材齊全 < 廚具齊全但缺一半食材 < 廚具齊全但大多要買
        usable={1}
        a=rank_group(self.recipe(2,0,tools=(2,)),usable);b=rank_group(self.recipe(1,1,tools=(1,)),usable)
        c=rank_group(self.recipe(1,3,tools=(1,)),usable)
        self.assertLess(a,b);self.assertLess(b,c)

class Configured(unittest.TestCase):
    def test_configured_never_raises(self):
        with patch.dict(os.environ,{"AI_ENABLED":"0"},clear=True):
            self.assertFalse(ai_provider.configured())
        with patch.dict(os.environ,{"AI_ENABLED":"1"},clear=True):
            self.assertFalse(ai_provider.configured())
        with patch.dict(os.environ,{"AI_ENABLED":"1","AI_BASE_URL":"https://example.invalid/v1","AI_TEXT_MODEL":"m"},clear=True):
            self.assertTrue(ai_provider.configured())
