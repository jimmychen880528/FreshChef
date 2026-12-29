"""離線：原份量、預算、候選多樣性、來源與完整採買驗證。"""
import re,unittest
from pathlib import Path
from decimal import Decimal
from collections import Counter
from pydantic import ValidationError
from backend.meal_planning.interface.schemas import MealPlanInput
from backend.meal_planning.application.planner import POOL, build_plan, NoFeasiblePlan
from backend.recipes.domain.rules import conflict
from backend.pricing.api import select_quotes
from backend.shopping.schemas import ConfirmedItems

def seed_offers():
    # 讀原本合成 seed，沒有新增真實或假正式報價。
    pattern=r"\('([^']+)','([^']+)',([\d.]+),'TWD',([\d.]+),'([^']+)','demo',NULL,NULL,'unknown'\)"
    sql=(Path(__file__).resolve().parents[1]/"database/seed.sql").read_text(encoding="utf-8")
    return [dict(store=s,product_name=n,price=float(p),currency="TWD",package_quantity=float(q),unit=u,
        source_type="demo",source_url=None,observed_at=None,availability="unknown") for s,n,p,q,u in re.findall(pattern,sql)]

class PlanRules(unittest.TestCase):
    def setUp(self):self.offers=seed_offers();self.tools={"炒鍋","電鍋"}
    def create(self,budget=1000000,people=2,tools=None,restrictions=(),offers=None):
        return build_plan(Decimal(str(budget)),people,self.tools if tools is None else tools,restrictions,self.offers if offers is None else offers)
    def test_validation_bounds(self):
        self.assertEqual(MealPlanInput(budget=1000000,people=12).budget,Decimal(1000000))
        self.assertEqual(MealPlanInput(budget=1.01,people=1).budget,Decimal("1.01"))
        for x in ({"budget":0},{"budget":1000001},{"budget":1.001},{"budget":"100"},{"budget":True},{"budget":float("nan")},{"people":1.5},{"people":True},{"people":13},{"date":"2026-12-12"}):
            with self.subTest(x=x),self.assertRaises(ValidationError):MealPlanInput(**({"budget":1500,"people":2}|x))
    def test_seven_and_full_quantities(self):
        total,days,purchases=self.create(1500)
        self.assertEqual([d["day"] for d in days],list(range(1,8)))
        self.assertEqual(len({d["title"] for d in days}),7)
        self.assertLessEqual(total,1500)
        amounts=Counter()
        for d in days:
            _,tool,needs,_=next(r for r in POOL if r[0]==d["title"])
            self.assertEqual(tool,d["tool"])
            self.assertEqual(d["ingredients"],[dict(name=n,quantity=q*2,unit=u) for n,q,u in [*needs,("食用油",10,"毫升"),("鹽",1,"克")]])
            for i in d["ingredients"]:amounts[(i["name"],i["unit"])]+=i["quantity"]
        self.assertEqual(dict(amounts),{(x["name"],x["unit"]):x["quantity"] for x in purchases})
        self.assertEqual(total,sum(Decimal(str(x["total"])) for x in purchases))
        for x in purchases:
            self.assertEqual(x["offer"],select_quotes(self.offers,x["name"],x["quantity"],x["unit"])[0]["offer"])
            self.assertGreaterEqual(Decimal(str(x["offer"]["package_quantity"]))*x["packs"],x["quantity"])
            self.assertEqual(x["offer"]["source_type"],"demo")
    def test_no_duplicate_swap_when_pool_exhausted(self):
        with self.assertRaisesRegex(NoFeasiblePlan, "沒有不重複"):
            build_plan(Decimal(1500), 2, self.tools, (), self.offers,
                       fixed=[meal[0] for meal in POOL[:6]], skip=POOL[6][0], catalog=[])

    def test_swap_over_budget(self):
        from backend.meal_planning.application.planner import BudgetShortfall
        with self.assertRaises(BudgetShortfall) as caught:
            build_plan(Decimal(1), 2, self.tools, (), self.offers,
                       fixed=[POOL[0][0]]*6, skip=POOL[6][0])
        self.assertGreater(caught.exception.minimum, 1)

    def test_budget_no_plan(self):
        with self.assertRaises(NoFeasiblePlan):self.create(1)
    def test_tool_and_restriction(self):
        _,d,_=self.create(tools={"電鍋"},restrictions=[{"kind":"allergen","name":"黃豆"}])
        self.assertEqual({x["title"] for x in d},{"雞胸地瓜蔬菜餐"})
        with self.assertRaises(NoFeasiblePlan):self.create(tools=set())
        with self.assertRaises(NoFeasiblePlan):self.create(restrictions=[{"kind":"avoid","name":"鹽"}])
    def test_missing_quote_unit_stock(self):
        for offers in ([],[x for x in self.offers if x["product_name"]!="鹽"],
            [{**x,"unit":"包"} if x["product_name"]=="鹽" else x for x in self.offers],
            [{**x,"availability":"out_of_stock"} if x["product_name"]=="鹽" else x for x in self.offers]):
            with self.subTest(size=len(offers)),self.assertRaises(NoFeasiblePlan):self.create(offers=offers)
    def test_maximum_people_precision(self):
        total,days,purchases=self.create(people=12)
        self.assertEqual(len(days),7)
        self.assertTrue(all(x["quantity"]<=999999 for x in purchases))
        self.assertEqual(total,sum(Decimal(str(x["total"])) for x in purchases))
    def test_deterministic_and_diversity_priority(self):
        first=self.create(1500)
        self.assertEqual(first,self.create(1500))
        self.assertEqual(len(set(d["title"] for d in first[1])),7)
        with self.assertRaises(NoFeasiblePlan):self.create(offers=[{**x,"currency":"USD"} for x in self.offers])
    def test_shopping_confirmation(self):
        b=ConfirmedItems(items=[{"name":"雞蛋","quantity":2.5,"unit":"顆"}])
        self.assertEqual(b.items[0].quantity,Decimal("2.5"))
        with self.assertRaises(ValidationError):ConfirmedItems(items=[{"name":"雞蛋","quantity":2,"unit":"顆","checked":True}])
