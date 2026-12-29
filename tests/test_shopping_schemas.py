"""採買輸入、清單合併與整包算式的離線驗收。"""
import unittest
from decimal import Decimal
from pydantic import ValidationError
from backend.shopping.schemas import ShoppingInput, ShoppingPatch, ShoppingFromRecipe
from backend.shopping.rules import confirmed_quantities
from backend.pricing.api import filter_values, select_quotes

BASE=dict(name="雞蛋",quantity=3,unit="顆")
def item(**kwargs):return ShoppingInput(**{**BASE,**kwargs})
def quote(**kwargs):
    return {**dict(product_name="雞蛋",unit="顆",price=65,package_quantity=10,source_type="demo",availability="unknown",store="全聯",currency="TWD"),**kwargs}

class ShoppingRules(unittest.TestCase):
    def test_default_and_trim(self):
        self.assertEqual(item(name=" 雞蛋 ",unit=" 顆 ").model_dump(),dict(name="雞蛋",unit="顆",quantity=Decimal(3),checked=False))
    def test_quantity(self):
        for v in (0,-1,True,"3",None,float("nan"),float("inf"),1.2345,1000000):
            with self.subTest(v=v),self.assertRaises(ValidationError):item(quantity=v)
        self.assertEqual(item(quantity=0.001).quantity,Decimal("0.001"))
        self.assertEqual(item(quantity=999999).quantity,Decimal(999999))
    def test_text_and_boolean(self):
        for v in (dict(name=" "),dict(unit="x"*31),dict(name="a\0b"),dict(checked="false"),dict(name="字"*81),dict(other=1)):
            with self.subTest(v=v),self.assertRaises(ValidationError):item(**v)
    def test_patch(self):
        self.assertEqual(ShoppingPatch(checked=False).model_dump(exclude_unset=True),{"checked":False})
        self.assertEqual(ShoppingPatch(quantity=1.25).model_dump(exclude_unset=True),{"quantity":Decimal("1.25")})
        for v in ({},{"name":None},{"quantity":None},{"checked":None}):
            with self.subTest(v=v),self.assertRaises(ValidationError):ShoppingPatch(**v)
    def test_confirmed_list(self):
        for v in ([],[BASE]*101,[{**BASE,"checked":True}]):
            with self.subTest(v=v),self.assertRaises(ValidationError):ShoppingFromRecipe(recipe_id=1,items=v)
        self.assertEqual(ShoppingFromRecipe(recipe_id=1,items=[BASE]).items,[item()])
    def test_max_not_sum(self):
        self.assertEqual(confirmed_quantities([item(),item(quantity=5),item(unit="盒")]),{("雞蛋","顆"):Decimal(5),("雞蛋","盒"):Decimal(3)})
    def test_filters(self):
        self.assertEqual(filter_values(" 雞蛋 "," 全聯 "),("雞蛋","全聯"))
        self.assertEqual(filter_values(None,""),(None,""))
        for k,s in ((" ",""),("a"*81,""),("蛋\0",""),(None,"虛構賣場")):
            with self.subTest(k=k,s=s),self.assertRaises(ValueError):filter_values(k,s)
    def test_quote_pack_ceiling(self):
        self.assertEqual(select_quotes([quote()],"雞蛋",11,"顆","demo")[0]["total"],Decimal(130))
        self.assertEqual(select_quotes([quote(package_quantity=0.1,price=0.01)],"雞蛋",0.3,"顆")[0]["packs"],3)
    def test_quote_rank_source_and_units(self):
        rows=[quote(price=15,package_quantity=1),quote(price=8,package_quantity=10,store="家樂福"),
              quote(price=1,source_type="verified"),quote(price=1,unit="包"),quote(price=1,availability="out_of_stock"),quote(price=1,product_name="鴨蛋")]
        ranked=select_quotes(rows,"雞蛋",11,"顆","demo")
        self.assertEqual([r["total"] for r in ranked],[Decimal(16),Decimal(165)])
        self.assertEqual(len(select_quotes(rows,"雞蛋",11,"顆","verified")),1)
        self.assertEqual(select_quotes(rows,"雞蛋",11,"盒"),[])

if __name__=="__main__":unittest.main()
