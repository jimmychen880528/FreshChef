"""保存期限規則純函式：CSV 驗證、查找順序、開封語意與保守取值；不連 DB。"""
import unittest
from datetime import date
from pathlib import Path
from pydantic import ValidationError
from backend.inventory_schemas import Estimate
from backend.shelf_life_rules import COLUMNS,parse_rules_csv,read_rules_file,estimate_expiry,lookup_tip,no_rule,WARNING
from scripts.import_shelf_life_rules import resolve_categories

ROOT=Path(__file__).resolve().parents[1]
TODAY=date(2026,12,14)
HEADER=",".join(COLUMNS)
GOOD="水煮蛋（剝殼）,,refrigerated,false,4,4,建議儘早吃完,來源甲,https://example.org/a,授權,原文,2026-12-14"

def rule(ident,days,food=None,category=None,storage="refrigerated",opened=False,source="來源"):
    return dict(id=ident,food_name=food,category_id=category,storage=storage,opened=opened,
                days_min=days,tip=f"tip-{ident}",source_name=source)

def csv_text(*lines): return "\n".join((HEADER,*lines))+"\n"

class ParseRules(unittest.TestCase):
    def test_draft_file_is_valid(self):
        rows,sha=read_rules_file(ROOT/"docs/shelf_life/rules_draft.csv")
        self.assertTrue(rows);self.assertEqual(len(sha),64)
        for r in rows:
            self.assertTrue(r["source_quote"] and r["source_url"].startswith("https://"))
            self.assertNotEqual(r["tip"],r["source_quote"])

    def test_good_row(self):
        [r]=parse_rules_csv(csv_text(GOOD),TODAY)
        self.assertEqual((r["food_name"],r["category"],r["opened"],r["days_min"],r["checked_on"]),
                         ("水煮蛋（剝殼）",None,False,4,TODAY))

    def test_rejects_bad_rows(self):
        f=GOOD.split(",")
        def with_(i,v): g=list(f);g[i]=v;return ",".join(g)
        bad=[with_(1,"蛋"),with_(0,""),with_(2,"pantry"),with_(3,"yes"),with_(4,"-1"),with_(4,"5"),
             with_(5,"3651"),with_(4,"1.5"),with_(6,""),with_(7," "),with_(8,"http://example.org/a"),
             with_(8,"https://localhost/a"),with_(9,""),with_(10,""),with_(11,"2026-12-15"),with_(11,"12/14/2026")]
        for line in bad:
            with self.subTest(line=line),self.assertRaises(ValueError): parse_rules_csv(csv_text(line),TODAY)

    def test_rejects_structure(self):
        with self.assertRaises(ValueError): parse_rules_csv(HEADER+"\n",TODAY)
        with self.assertRaises(ValueError): parse_rules_csv(csv_text(GOOD,GOOD),TODAY)
        with self.assertRaises(ValueError): parse_rules_csv(GOOD+"\n",TODAY)
        with self.assertRaises(ValueError): parse_rules_csv(csv_text(GOOD+",extra"),TODAY)

    def test_duplicate_after_normalization(self):
        a=GOOD.replace("水煮蛋（剝殼）","Egg");b=GOOD.replace("水煮蛋（剝殼）","ｅｇｇ ")
        with self.assertRaises(ValueError): parse_rules_csv(csv_text(a,b),TODAY)
        # 儲存方式或開封狀態不同則不算重複。
        self.assertEqual(len(parse_rules_csv(csv_text(a,b.replace(",false,",",true,")),TODAY)),2)

    def test_resolve_categories(self):
        rows=parse_rules_csv(csv_text(GOOD,",肉,frozen,false,365,365,t,s,https://example.org/b,l,q,2026-12-14"),TODAY)
        out=resolve_categories(rows,{"肉":7,"蛋":1})
        self.assertEqual([(r["food_name"],r["category_id"]) for r in out],[("水煮蛋（剝殼）",None),(None,7)])
        self.assertNotIn("category",out[0])
        with self.assertRaises(ValueError): resolve_categories(rows,{"蛋":1})

class Estimate_(unittest.TestCase):
    P=date(2026,12,1)
    def test_food_name_first(self):
        rules=[rule(1,10,category=3),rule(2,4,food="水煮蛋")]
        r=estimate_expiry(rules,"水煮蛋 ","refrigerated",self.P,None,[3],[3])
        self.assertEqual(r,{"estimated_date":"2026-12-05","basis":"來源：來源","tip":"tip-2","warning":WARNING})

    def test_catalog_categories_before_request_categories(self):
        rules=[rule(1,10,category=3),rule(2,2,category=5)]
        self.assertEqual(estimate_expiry(rules,"雞胸肉","refrigerated",self.P,None,[3],[5])["tip"],"tip-1")
        self.assertEqual(estimate_expiry(rules,"雞胸肉","refrigerated",self.P,None,[],[5])["tip"],"tip-2")
        self.assertIsNone(estimate_expiry(rules,"雞胸肉","refrigerated",self.P,None,[],[]))

    def test_conservative_minimum_in_layer(self):
        rules=[rule(1,7,category=3),rule(2,2,category=4),rule(3,2,category=9)]
        r=estimate_expiry(rules,"x","refrigerated",self.P,None,[],[3,4,9])
        self.assertEqual((r["estimated_date"],r["tip"]),("2026-12-03","tip-2"))

    def test_storage_must_match(self):
        rules=[rule(1,365,category=3,storage="frozen")]
        self.assertIsNone(estimate_expiry(rules,"x","refrigerated",self.P,None,[3]))
        self.assertEqual(estimate_expiry(rules,"x","frozen",self.P,None,[3])["estimated_date"],"2027-12-01")

    def test_opened_uses_opened_rule_from_opened_date(self):
        rules=[rule(1,30,food="牛奶"),rule(2,3,food="牛奶",opened=True)]
        r=estimate_expiry(rules,"牛奶","refrigerated",self.P,date(2026,12,10))
        self.assertEqual((r["estimated_date"],r["tip"]),("2026-12-13","tip-2"))
        self.assertEqual(estimate_expiry(rules,"牛奶","refrigerated",self.P)["estimated_date"],"2026-12-31")

    def test_opened_never_falls_back_to_unopened(self):
        rules=[rule(1,30,food="牛奶"),rule(2,30,category=3)]
        self.assertIsNone(estimate_expiry(rules,"牛奶","refrigerated",self.P,date(2026,12,2),[3],[3]))
        # 品名層沒有開封規則時，可往下一層找開封規則。
        rules.append(rule(3,2,category=3,opened=True))
        self.assertEqual(estimate_expiry(rules,"牛奶","refrigerated",self.P,date(2026,12,2),[3])["tip"],"tip-3")

    def test_zero_days_and_overflow(self):
        self.assertEqual(estimate_expiry([rule(1,0,food="x")],"x","refrigerated",self.P)["estimated_date"],"2026-12-01")
        self.assertIsNone(estimate_expiry([rule(1,10,food="x")],"x","refrigerated",date(9999,12,30)))

    def test_lookup_tip_layers_and_storage(self):
        rules=[rule(1,4,food="水煮蛋"),rule(2,7,category=3),rule(3,2,category=5),rule(4,90,category=3,storage="frozen")]
        self.assertEqual(lookup_tip(rules,"水煮蛋","refrigerated",False,[3],[5]),"tip-1")
        self.assertEqual(lookup_tip(rules,"x","refrigerated",False,[3],[5]),"tip-2")
        self.assertEqual(lookup_tip(rules,"x","refrigerated",False,[],[5]),"tip-3")
        self.assertEqual(lookup_tip(rules,"x","frozen",False,[],[3]),"tip-4")
        self.assertIsNone(lookup_tip(rules,"x","room_temperature",False,[3],[3,5]))
        self.assertIsNone(lookup_tip(rules,"水煮蛋",None,False))
        self.assertIsNone(lookup_tip([],"水煮蛋","refrigerated",False))

    def test_lookup_tip_opened_prefers_opened_then_falls_back(self):
        rules=[rule(1,30,food="牛奶"),rule(2,3,food="牛奶",opened=True)]
        self.assertEqual(lookup_tip(rules,"牛奶","refrigerated",True),"tip-2")
        self.assertEqual(lookup_tip(rules,"牛奶","refrigerated",False),"tip-1")
        # tip 不是日期：沒有開封規則時退回未開封規則的 tip（estimate_expiry 則不會）。
        self.assertEqual(lookup_tip(rules[:1],"牛奶","refrigerated",True),"tip-1")
        self.assertIsNone(estimate_expiry(rules[:1],"牛奶","refrigerated",self.P,date(2026,12,2)))

    def test_no_rule_keeps_contract(self):
        self.assertEqual(no_rule(),{"estimated_date":None,"basis":"尚無可核驗的保存期限規則，請依產品標示或人工確認","warning":WARNING})

class EstimateRequest(unittest.TestCase):
    base={"name":"雞胸肉","storage":"refrigerated","purchase_date":"2026-12-12"}
    def test_category_ids_optional(self):
        self.assertIsNone(Estimate(**self.base).category_ids)
        self.assertEqual(Estimate(**self.base,category_ids=[3,1,3]).category_ids,[1,3])
        self.assertEqual(Estimate(**self.base,category_ids=[]).category_ids,[])
    def test_category_ids_invalid(self):
        for v in ([0],[True],["1"],[1.0],list(range(1,52)),"1"):
            with self.subTest(v=str(v)[:20]),self.assertRaises(ValidationError): Estimate(**self.base,category_ids=v)
