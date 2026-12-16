"""W1：到期分級、浪費統計與同義詞擴充的離線測試（純函式，不需要資料庫）。"""
import unittest
from datetime import date,timedelta
from backend.inventory_rules import expiry_level,EXPIRY_LEVELS,waste_summary,ending
from backend.synonyms import canonical,same_food
from backend.recipe_rules import conflict

TODAY=date(2026,12,16)
def d(n): return TODAY+timedelta(days=n)

class ExpiryLevel(unittest.TestCase):
    def test_boundaries(self):
        # 每個邊界都測一次：差一天就換級，最容易寫錯的就是 <= 和 <。
        cases=[(-1,"expired",-1),(0,"today",0),(1,"soon",1),(3,"soon",3),(4,"week",4),(7,"week",7),(8,"fresh",8)]
        for offset,level,days_left in cases:
            with self.subTest(offset=offset):
                self.assertEqual(expiry_level("remaining",d(offset),TODAY),(level,days_left))

    def test_depleted_and_unknown(self):
        self.assertEqual(expiry_level("depleted",d(-5),TODAY),("depleted",None))  # 用完了就不提醒過期
        self.assertEqual(expiry_level("remaining",None,TODAY),("unknown",None))

    def test_every_level_has_label(self):
        for offset in (-1,0,2,5,10):
            level,_=expiry_level("remaining",d(offset),TODAY)
            self.assertIn(level,EXPIRY_LEVELS)

class Waste(unittest.TestCase):
    def item(self,name,expiry,ended,how="depleted"):
        return {"name":name,"expiry_date":expiry,"ended_on":ended,"ended_how":how if ended else None}

    def test_counts(self):
        items=[
            self.item("牛奶",d(-10),d(-5)),          # 過期 5 天後才用完 → 可能浪費
            self.item("牛奶",d(-3),d(-1),"deleted"), # 過期後刪除 → 可能浪費
            self.item("雞蛋",d(5),d(-2)),            # 還沒過期就用完 → 正常
            self.item("豆腐",d(-1),d(-1)),           # 到期當天用完 → 不算浪費
            self.item("番茄",d(-2),None),            # 還沒處理、已過期 → still_expired
            self.item("舊資料",d(-100),d(-90)),      # 超過 30 天 → 不列入
        ]
        r=waste_summary(items,TODAY,30)
        self.assertEqual((r["total_ended"],r["wasted"],r["still_expired"]),(4,2,1))
        self.assertEqual(r["waste_rate"],0.5)
        self.assertEqual(r["top_wasted"],[{"name":"牛奶","count":2}])

    def test_empty_no_division_by_zero(self):
        self.assertEqual(waste_summary([],TODAY)["waste_rate"],0.0)

    def test_depleted_without_date_is_not_still_expired(self):
        # 舊資料：已用完但查不到用完日期 → 不算期間內結束，也不算「已過期還有剩」。
        r=waste_summary([{"name":"舊牛奶","expiry_date":d(-5),"ended_on":None,"ended_how":"depleted"}],TODAY)
        self.assertEqual((r["total_ended"],r["still_expired"]),(0,0))

    def test_window_is_exactly_days_long(self):
        # 回歸測試：「最近 30 天」＝今天往前 29 天到今天，共 30 個日期；第 30 天前不算。
        items=[self.item("A",d(-40),d(-29)),self.item("B",d(-40),d(-30))]
        self.assertEqual(waste_summary(items,TODAY,30)["total_ended"],1)
        self.assertEqual(waste_summary([self.item("C",d(-40),d(-7))],TODAY,7)["total_ended"],0)

    def test_no_expiry_never_wasted(self):
        self.assertEqual(waste_summary([self.item("鹽",None,d(-1))],TODAY)["wasted"],0)

class SynonymsW1(unittest.TestCase):
    def test_new_groups(self):
        for alias,name in (("洋芋","馬鈴薯"),("牛腩","牛肉"),("三文魚","鮭魚"),("包心菜","高麗菜"),("番薯","地瓜"),("蓬萊米","白米")):
            with self.subTest(alias=alias): self.assertEqual(canonical(alias),name)
        self.assertFalse(same_food("牛肉","豬肉"))

    def test_rice_not_shrimp(self):
        # 回歸測試：不能把單字「米」加進白米，否則「蝦米」過敏會誤傷白米。
        self.assertFalse(conflict(["蓬萊米"],[{"kind":"allergen","name":"蝦"}]))

    def test_peanut_not_potato(self):
        # 「土豆」在台灣多指花生，刻意不放進馬鈴薯。
        self.assertNotEqual(canonical("土豆"),"馬鈴薯")

class Ending(unittest.TestCase):
    def test_used_up_before_expiry_then_deleted_later_is_not_waste(self):
        # 回歸測試：牛奶在到期前用完，過期後才把已用完的紀錄刪掉清理清單 → 結束日是用完那天，不算浪費。
        self.assertEqual(ending("depleted",d(-1),d(-6)),(d(-6),"depleted"))
        r=waste_summary([{"name":"牛奶","expiry_date":d(-3),"ended_on":d(-6),"ended_how":"depleted"}],TODAY)
        self.assertEqual(r["wasted"],0)

    def test_other_cases(self):
        self.assertEqual(ending("remaining",d(-1),None),(d(-1),"deleted"))      # 還有剩就刪掉
        self.assertEqual(ending("depleted",None,d(-2)),(d(-2),"depleted"))
        self.assertEqual(ending("depleted",d(-1),None),(d(-1),"deleted"))       # 舊資料沒有用完紀錄：以刪除日為準
        self.assertEqual(ending("depleted",None,None),(None,"depleted"))
        self.assertEqual(ending("remaining",None,None),(None,None))
