"""整批 demo 規則、精度、上限、重複鍵、稽核摘要（離線）。"""
import json,unittest
from decimal import Decimal
from pydantic import ValidationError
from backend.pricing.interface.schemas import DemoOffer, PriceOffersInput
from backend.pricing.domain.admin_rules import fingerprint, replacement_detail

BASE=dict(store="全聯",product_name="測試蛋",price=12.34,currency="TWD",package_quantity=2.125,
    unit="顆",source_type="demo",source_url=None,observed_at=None,availability="unknown")
class PriceAdminRules(unittest.TestCase):
    def test_valid(self):
        r=DemoOffer(**BASE)
        self.assertEqual(r.price,Decimal("12.34"))
        self.assertEqual(r.package_quantity,Decimal("2.125"))
        self.assertEqual(DemoOffer(**{**BASE,"product_name":" 蛋 ","unit":" 顆 "}).product_name,"蛋")
    def test_required_and_extra(self):
        for key in BASE:
            with self.subTest(key=key),self.assertRaises(ValidationError):
                DemoOffer(**{k:v for k,v in BASE.items() if k!=key})
        with self.assertRaises(ValidationError):DemoOffer(**BASE,id=2)
        with self.assertRaises(ValidationError):PriceOffersInput(offers=[],extra=True)
    def test_reject_non_demo(self):
        for changes in ({"source_type":"verified"},{"source_url":"https://example.invalid"},{"observed_at":"2026-12-12T00:00:00Z"},
            {"currency":"USD"},{"store":"其他"},{"availability":"maybe"},{"product_name":" "},{"unit":"x\x00"}):
            with self.subTest(changes=changes),self.assertRaises(ValidationError):DemoOffer(**{**BASE,**changes})
    def test_numeric_restrictions(self):
        for field,invalid in (("price",[True,0,-1,"2",1000000,0.001,float("nan")]),("package_quantity",[False,0,-1,"2",1000000,0.0001,float("inf")])):
            for v in invalid:
                with self.subTest(field=field,v=v),self.assertRaises(ValidationError):DemoOffer(**{**BASE,field:v})
        r=DemoOffer(**{**BASE,"price":0.01,"package_quantity":0.001})
        self.assertEqual(r.price,Decimal("0.01"))
    def test_unique_identity(self):
        for other in ({**BASE,"price":100},{**BASE,"product_name":" 測試蛋 ","unit":" 顆 "},{**BASE}):
            with self.assertRaises(ValidationError):PriceOffersInput(offers=[BASE,other])
        self.assertEqual(len(PriceOffersInput(offers=[BASE,{**BASE,"store":"家樂福"},{**BASE,"unit":"盒"},{**BASE,"package_quantity":1}]).offers),4)
    def test_batch_bounds(self):
        self.assertEqual(PriceOffersInput(offers=[]).offers,[])
        rows=[{**BASE,"product_name":f"TEST-{i}"} for i in range(501)]
        self.assertEqual(len(PriceOffersInput(offers=rows[:500]).offers),500)
        with self.assertRaises(ValidationError):PriceOffersInput(offers=rows)
    def test_sha_summary(self):
        rows=[BASE,{**BASE,"product_name":"B"}]
        self.assertEqual(fingerprint(rows),fingerprint(rows[::-1]))
        self.assertEqual(len(fingerprint(rows)),64)
        detail=json.loads(replacement_detail(rows,[{**BASE,"price":99}]))
        self.assertEqual([detail["before_count"],detail["after_count"]],[2,1])
        self.assertNotEqual(detail["before_sha256"],detail["after_sha256"])
        self.assertNotIn("測試蛋",replacement_detail(rows,[]))
