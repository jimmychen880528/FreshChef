"""主管決定（2026-12-16）：
1. 推薦理由全部由程式用真實資料產生，Qwen 只排序；Qwen 回的理由（可能寫錯日期或是簡體字）不給使用者看。
2. TheMealDB：擴充英文食材對照表；有設定任何飲食限制（過敏、忌口、不喜歡）時完全不查外部食譜。全部離線。
   過敏是自由輸入（例：牛肉、豬肉），英文關鍵字只涵蓋 11 類，所以過敏也要擋（jim review 75b2171）。
"""
import unittest
from datetime import date,timedelta
from backend.food_knowledge.domain.health import assess
from backend.recipes.application.rerank import choose, rule_reason, validate_picks, SYSTEM, PROMPT_VERSION
from backend.recipes.infrastructure.mealdb_source import meal_to_row, zh_name
from backend.recipes.application.candidates import refresh, use_external, ranked_by
from backend.recipes.application.rerank import RULE_MODEL
from tests.test_llm_recommend import FakeLLM,recipe,DATA

TODAY=date(2026,12,16)

def foods(*days):
    return [{"id":n,"name":name,"expiry_date":TODAY+timedelta(days=d)}
            for n,(name,d) in enumerate(zip(("板豆腐","雞蛋","高麗菜"),days),1)]

def left(*days):
    return {n:d for n,d in enumerate(days,1)}

class RuleReason(unittest.TestCase):
    def test_days_are_stated_exactly(self):
        r=recipe("麻婆豆腐",[(1,"板豆腐"),(None,"鹽")])
        self.assertEqual(rule_reason(r,left(0)),"用掉今天到期的板豆腐；食材齊全")
        self.assertEqual(rule_reason(r,left(1)),"用掉明天到期的板豆腐；食材齊全")
        self.assertEqual(rule_reason(r,left(2)),"用掉 2 天後到期的板豆腐；食材齊全")
        self.assertEqual(rule_reason(r,left(3)),"用掉 3 天後到期的板豆腐；食材齊全")
        self.assertEqual(rule_reason(r,left(4)),"食材齊全")   # 不急的不寫

    def test_two_urgent_ingredients_earliest_first(self):
        r=recipe("豆腐蒸蛋",[(2,"雞蛋"),(1,"板豆腐")])
        self.assertEqual(rule_reason(r,left(1,0)),"用掉今天到期的雞蛋、明天到期的板豆腐；食材齊全")

    def test_missing_count_and_names(self):
        r=recipe("蛋花湯",[(2,"雞蛋"),(None,"青蔥"),(None,"大蒜"),(None,"薑"),(None,"香菜"),(None,"鹽")])
        self.assertEqual(rule_reason(r,left(9,9)),"還缺 4 樣：青蔥、大蒜、薑等")
        r=recipe("蛋花湯",[(2,"雞蛋"),(None,"青蔥")])
        self.assertEqual(rule_reason(r,left(9,1)),"用掉明天到期的雞蛋；還缺 1 樣：青蔥")

    def test_kitchenware_reminder(self):
        r={**recipe("烤蛋",[(2,"雞蛋")]),"warnings":["提醒","需要：烤箱（你目前沒有）"]}
        self.assertEqual(rule_reason(r,left(9,0)),"用掉今天到期的雞蛋；食材齊全；需要：烤箱（你目前沒有）")

class LlmOnlyRanks(unittest.TestCase):
    CANDS=[recipe("麻婆豆腐",[(1,"板豆腐")]),recipe("炒蛋",[(2,"雞蛋")])]

    def test_llm_reason_never_reaches_user(self):
        # 真實案例：豆腐今天到期，Qwen 寫「明天到期」；也可能回簡體字
        llm=FakeLLM({"picks":[{"index":1,"reason":"用掉今天到期的鸡蛋"},{"index":0,"reason":"用掉明天到期的板豆腐"}]})
        out,model=choose(llm,self.CANDS,foods(0,5),TODAY,DATA,2)
        self.assertEqual(model,"fake")
        self.assertEqual([r["title"] for r in out],["炒蛋","麻婆豆腐"])   # 順序仍照 Qwen
        self.assertEqual([r["reason"] for r in out],["食材齊全","用掉今天到期的板豆腐；食材齊全"])

    def test_reason_is_optional_and_any_value_is_ignored(self):
        for picks in ([{"index":1},{"index":0}],[{"index":1,"reason":""},{"index":0,"reason":None}],
                      [{"index":1,"reason":123},{"index":0,"reason":"x"*500}]):
            with self.subTest(picks=picks):
                self.assertEqual([p.index for p in validate_picks({"picks":picks},2,2)],[1,0])
                out,model=choose(FakeLLM({"picks":picks}),self.CANDS,foods(0,5),TODAY,DATA,2)
                self.assertEqual((model,[r["title"] for r in out]),("fake",["炒蛋","麻婆豆腐"]))

    def test_prompt_no_longer_asks_for_reason(self):
        self.assertNotIn("reason",SYSTEM);self.assertNotIn("理由",SYSTEM)
        self.assertEqual(PROMPT_VERSION,"rerank-v3")

class RefreshRecomputesReason(unittest.TestCase):
    def test_reason_uses_inventory_after_wait(self):
        # 等待 LLM 期間板豆腐被用完：理由要改成「還缺」，不能沿用舊的「用掉今天到期的板豆腐」
        old=recipe("麻婆豆腐",[(1,"板豆腐")])
        old={**old,"reason":rule_reason(old,left(0))}
        fresh=recipe("麻婆豆腐",[(None,"板豆腐")])
        out=refresh([old],[fresh],{})
        self.assertEqual(out[0]["reason"],"還缺 1 樣：板豆腐")

def meal(*ingredients,steps="Mix.\nServe."):
    m={"idMeal":"1","strMeal":"Test","strInstructions":steps,"strArea":"British"}
    for n,(name,measure) in enumerate(ingredients,1):
        m[f"strIngredient{n}"]=name;m[f"strMeasure{n}"]=measure
    return m

class EnglishNames(unittest.TestCase):
    def test_common_ingredients_map_to_canonical_chinese(self):
        expect={"Bacon":"培根","Beef Brisket":"牛腩","Fish Sauce":"魚露","Sunflower Oil":"葵花油","Lard":"豬油",
                "Pork":"豬肉","Chicken":"雞肉","Beef":"牛肉","Lamb":"羊肉","Shrimp":"蝦","Prawns":"蝦","Prawn":"蝦",
                "Garlic":"大蒜","Onion":"洋蔥","Coriander":"香菜","Cilantro":"香菜","Butter":"奶油",
                "Cream":"鮮奶油","Double Cream":"鮮奶油","Heavy Cream":"鮮奶油","Milk":"牛奶","Egg":"雞蛋",
                "Tofu":"豆腐","Mushroom":"蘑菇","Mushrooms":"蘑菇","Peanuts":"花生","Peanut":"花生",
                "Soy Sauce":"醬油","Sugar":"砂糖","Salt":"鹽","Vegetable Oil":"食用油","Olive Oil":"橄欖油"}
        self.assertEqual({en:zh_name(en) for en in expect},expect)

    def test_review_additions(self):
        expect={"Chorizo":"西班牙臘腸","Pancetta":"義式培根","Prosciutto":"生火腿","Ham":"火腿","Sausages":"香腸",
                "Sausage":"香腸","Anchovy Fillet":"鯷魚","Anchovy Fillets":"鯷魚","King Prawns":"蝦","Lamb Mince":"羊絞肉",
                "Pork Chops":"豬排","Pork Chop":"豬排","Salted Butter":"奶油","Sea Salt":"鹽","Dark Soy Sauce":"老抽",
                "Light Soy Sauce":"生抽","Oyster Sauce":"蠔油","Spring Onion":"青蔥"}
        self.assertEqual({en:zh_name(en) for en in expect},expect)

    def test_oils_and_lard_count_for_low_oil_check(self):
        # 2 人份、各 3 大匙＝每人約 22 毫升油，超過 10 毫升
        for fat in ("Lard","Sunflower Oil","Vegetable Oil","Olive Oil","Rapeseed Oil","Coconut Oil","Ghee","Goose Fat"):
            with self.subTest(fat=fat):
                a=assess(meal_to_row(meal(("Eggs","2"),(fat,"3 tbsp"))))
                self.assertFalse(a["low"]);self.assertGreater(a["oil_ml"],10)

    def test_soy_and_fish_sauce_count_as_salt(self):
        for sauce in ("Soy Sauce","Fish Sauce"):
            with self.subTest(sauce=sauce):
                self.assertGreater(assess(meal_to_row(meal(("Eggs","2"),(sauce,"3 tbsp"))))["salt_g"],2)

    def test_non_fat_words_are_not_oil(self):
        self.assertEqual(assess(meal_to_row(meal(("Eggs","2"),("Boiling Water","3 tbsp"),("Foil","1"),
                                                 ("Butter Beans","3 tbsp"),("Buttermilk","3 tbsp"))))["oil_ml"],0)

    def test_butter_and_margarine_count_as_fat(self):
        for fat in ("Butter","Salted Butter","Margarine","Clarified Butter"):
            with self.subTest(fat=fat):
                self.assertGreater(assess(meal_to_row(meal(("Eggs","2"),(fat,"3 tbsp"))))["oil_ml"],10)

    def test_english_salt_and_salty_sauces(self):
        # 2 人份；1 小匙鹽＝每人 2.5 克；3 大匙醬料×0.15＝每人約 3.4 克；高湯塊沒有可用份量時以 3 克估算
        for item,measure in (("Sea Salt","1 tsp"),("Kosher Salt","1 tsp"),("Celery Salt","1 tsp"),
                             ("Dark Soy Sauce","3 tbsp"),("Oyster Sauce","3 tbsp"),("Light Soy Sauce","3 tbsp"),
                             ("Thai Fish Sauce","3 tbsp"),("Chicken Stock Cube","2")):
            with self.subTest(item=item):
                a=assess(meal_to_row(meal(("Eggs","2"),(item,measure))))
                self.assertGreater(a["salt_g"],0)
                if item!="Chicken Stock Cube": self.assertFalse(a["low"])
        a=assess(meal_to_row(meal(("Eggs","2"),("Beef Bouillon","1 cube"))));self.assertGreater(a["salt_g"],0)

    def test_salted_is_not_salt(self):
        self.assertEqual(assess(meal_to_row(meal(("Eggs","2"),("Salted Peanuts","3 tbsp"))))["salt_g"],0)

class RestrictionsSkipExternal(unittest.TestCase):
    def test_any_restriction_disables_external(self):
        self.assertTrue(use_external([]))
        for r in ({"kind":"allergen","name":"花生"},{"kind":"allergen","name":"豬肉"},
                  {"kind":"dislike","name":"苦瓜"},{"kind":"avoid","name":"豬肉"}):
            with self.subTest(r=r): self.assertFalse(use_external([r]))

    def test_why_allergy_must_block(self):
        # 自由輸入的過敏「豬肉」：英文 Chorizo 翻成西班牙臘腸，中文比對與 11 類關鍵字都擋不到
        from backend.recipes.application.validation import catalog_recipes
        row=meal_to_row(meal(("Eggs","2"),("Chorizo","4 slices")))
        foods_=[{"id":1,"name":"雞蛋","expiry_date":TODAY}]
        self.assertEqual(len(catalog_recipes([row],DATA,foods_,[],[{"kind":"allergen","name":"豬肉"}])),1)

class RankedBy(unittest.TestCase):
    """前端要分得出「本機 AI 排序」或「AI 無法使用、依規則排序」。"""
    def test_values(self):
        self.assertEqual(ranked_by("ollama:qwen2.5:7b"),"ai")
        self.assertEqual(ranked_by(RULE_MODEL),"rule")

if __name__=="__main__":
    unittest.main()
