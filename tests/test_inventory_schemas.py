"""不需要資料庫：實際 Pydantic 與日期規則。"""
import unittest
from datetime import date,timedelta
from pydantic import ValidationError
from backend.inventory_schemas import IngredientCreate,IngredientPatch,Estimate,Consume,MasterCreate,MasterPatch,Ownership
from backend.inventory_rules import expiry_status,stock_transition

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


class StockTransition(unittest.TestCase):
    def test_plan(self):
        cases=[("depleted","remaining",False,"reject"),("depleted","remaining",True,"reject"),
               ("remaining","depleted",False,"change"),("remaining","depleted",True,"change"),
               ("remaining","remaining",True,"confirm"),("remaining","remaining",False,"noop"),
               ("depleted","depleted",True,"noop"),("depleted","depleted",False,"noop")]
        for old,new,confirm,expected in cases:
            with self.subTest(old=old,new=new,confirm=confirm): self.assertEqual(stock_transition(old,new,confirm),expected)

    def test_transition_logs_only_real_changes(self):
        from types import SimpleNamespace
        from backend.errors import APIError
        from backend.ingredients import transition
        class Session:
            def __init__(self): self.logs=[]
            def execute(self,stmt,params): self.logs.append(params)
        s=Session();row=SimpleNamespace(user_id=1,id=2,stock_status="remaining")
        self.assertTrue(transition(s,row,"remaining",409,confirm=True))   # 確認還有剩：更新時間但不寫 log
        self.assertEqual((s.logs,row.stock_status),([],"remaining"))
        self.assertFalse(transition(s,row,"remaining",400))               # PATCH 相同狀態：完全不變
        self.assertEqual(s.logs,[])
        self.assertTrue(transition(s,row,"depleted",409,confirm=True))
        self.assertEqual((row.stock_status,s.logs),("depleted",[{"uid":1,"id":2,"old":"remaining","new":"depleted"}]))
        self.assertFalse(transition(s,row,"depleted",409,confirm=True))   # 重送已用完：冪等
        self.assertEqual(len(s.logs),1)
        for code in (409,400):
            with self.subTest(code=code):
                with self.assertRaises(APIError) as e: transition(s,row,"remaining",code,confirm=True)
                self.assertEqual(e.exception.status,code)
        self.assertEqual((row.stock_status,len(s.logs)),("depleted",1))
