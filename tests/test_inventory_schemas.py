"""不需要資料庫：實際 Pydantic 與日期規則。"""
import unittest
from datetime import date,timedelta
from pydantic import ValidationError
from backend.inventory.interface.schemas import IngredientCreate, IngredientPatch, Estimate, Consume
from backend.kernel.schemas import MasterCreate, MasterPatch
from backend.household.schemas import Ownership
from backend.inventory.domain.expiry import expiry_status

class InventorySchemas(unittest.TestCase):
    def test_create(self):
        x=IngredientCreate(name=" 雞蛋 ",storage="refrigerated",category_ids=[2,1,2],expiry_date="2026-12-12")
        self.assertEqual(x.name,"雞蛋")
        self.assertEqual(x.category_ids,[1,2])
        self.assertEqual(x.expiry_date,date(2026,12,12))
        self.assertEqual(x.stock_status,"remaining")

    def test_create_requires_storage(self):
        with self.assertRaises(ValidationError): IngredientCreate(name="蛋")

    def test_bad_fields(self):
        for data in ({"name":15},{"storage":"unknown"},{"storage":None},{"category_ids":[True]},{"category_ids":[2**63]},{"quantity":3},{"notes":None},{"name":"a\x00b"}):
            with self.subTest(data=data),self.assertRaises(ValidationError): IngredientPatch(**data)

    def test_invalid_date(self):
        for v in ("2026-2-3","2026-02-30",123,"0999-01-01"):
            with self.subTest(v=v),self.assertRaises(ValidationError): IngredientPatch(expiry_date=v)

    def test_patch_only_supplied(self):
        self.assertEqual(IngredientPatch(storage="frozen").model_dump(exclude_unset=True),{"storage":"frozen"})
        self.assertEqual(IngredientPatch(expiry_date=None).model_dump(exclude_unset=True),{"expiry_date":None})
        self.assertEqual(IngredientPatch(category_ids=[]).model_dump(exclude_unset=True),{"category_ids":[]})
        with self.assertRaises(ValidationError): IngredientPatch()

    def test_consumption(self):
        self.assertEqual(Consume(stock_status="depleted").stock_status,"depleted")
        for v in ("partial",False,None):
            with self.subTest(v=v),self.assertRaises(ValidationError): Consume(stock_status=v)
        with self.assertRaises(ValidationError): Consume(stock_status="remaining",quantity=1)

    def test_estimate(self):
        self.assertEqual(Estimate(name="蛋",storage="frozen",purchase_date="2026-12-12").purchase_date,date(2026,12,12))
        with self.assertRaises(ValidationError): Estimate(name="蛋",storage="frozen",purchase_date=None)

    def test_master(self):
        self.assertEqual(MasterCreate(name=" 炒鍋 ").name,"炒鍋")
        self.assertEqual(MasterPatch(active=False).model_dump(exclude_unset=True),{"active":False})
        for data in ({},{"name":None},{"active":"false"},{"name":"  "}):
            with self.subTest(data=data),self.assertRaises(ValidationError): MasterPatch(**data)

    def test_ownership(self):
        self.assertTrue(Ownership(owned=True).owned)
        with self.assertRaises(ValidationError): Ownership(owned=1)

    def test_expiry(self):
        today=date(2026,12,12)
        self.assertEqual(expiry_status("remaining",today-timedelta(days=1),today),"expired")
        self.assertEqual(expiry_status("remaining",None,today),"unknown")
        self.assertEqual(expiry_status("remaining",today,today,1),"expiring")
        self.assertEqual(expiry_status("remaining",today+timedelta(days=1),today,1),"expiring")
        self.assertEqual(expiry_status("remaining",today+timedelta(days=2),today,1),"fresh")
        self.assertEqual(expiry_status("depleted",today,today),"depleted")

if __name__=="__main__": unittest.main()
