"""W2 M4 的純邏輯：道數、套用偏好、番茄≠番茄醬、目前設定、忌口補充品項、蛋比照調味料。全部離線。"""
import unittest
from datetime import date,timedelta
from pydantic import ValidationError
from backend.food_knowledge.domain import allergens as allergen_supplement
from backend.food_knowledge.domain import food_names as ingredient_master
from backend.recipes.domain.chat_settings import asks_settings, describe, settings
from backend.food_knowledge.domain.matching import mentions, plain_food
from backend.recipes.application.rerank import LLMPicks, choose, rule_reason
from backend.food_knowledge.domain.reference_lists import ALLERGEN_CATEGORIES
from backend.recipes.domain.taste import RatingPreferences, PreferenceProfile, Preferences, dish_key
from backend.recipes.application.preferences import StoredPreferences, get_preference_reader
from backend.recipes.application.chat import Wish, chooser, hit, parse, prefer, rule_wish, SYSTEM
from backend.recipes.domain.rules import conflict, missing_ingredients, rank_group, rank_recipes
from backend.recipes.application.validation import catalog_recipes
from backend.recipes.interface.schemas import RecipeRequest
from backend.recipes.application.candidates import candidate_limit, finish, preference_state, refresh
from tests.test_llm_recommend import FakeLLM

TODAY=date(2026,12,22)
DATA={"servings":2,"exclude_dislikes":True,"allow_missing":True,"prioritize_expiring":True,"apply_preferences":False,
      "low_oil_low_salt":False,"count":3,"difficulty":"all"}
FOODS=[{"id":1,"name":"牛番茄","expiry_date":TODAY+timedelta(days=5)}]

def row(title,*foods,cuisine="台式",steps=("煮熟。",),tags=(),tools=()):
    return {"title":title,"difficulty":"easy","minutes":10,"servings":2,"cuisine_tag":cuisine,"tags":list(tags),"steps":list(steps),
            "required_kitchenware":list(tools),"ingredients":[{"name":n,"quantity":1,"unit":"份"} for n in foods]}
def ranked(rows,prefs=None,data=DATA,foods=FOODS,**kw):
    valid=catalog_recipes(rows,data,foods,[],[],**kw)
    return finish(valid,{**data,"count":len(rows)},foods,set(),TODAY,None,prefs)
def titles(rows): return [r["title"] for r in rows]

class Count(unittest.TestCase):
    def test_one_to_ten(self):
        for n in (1,8,10): self.assertEqual(RecipeRequest(servings=2,count=n).count,n)
        for n in (0,11,"8",True):
            with self.subTest(n=n),self.assertRaises(ValidationError):RecipeRequest(servings=2,count=n)
        self.assertGreaterEqual(candidate_limit(10),15);self.assertEqual(candidate_limit(3),12)

    def test_llm_count_is_checked_by_program(self):
        # 選 8 道：AI 給 1 道、12 道、重複的，都由程式補成或裁成剛好 8 道、沒有重複
        cands=ranked([row(f"番茄{i}號","牛番茄") for i in range(12)])
        for picks in ([3],[0,0,0],list(range(12)),[5,4,99]):
            out,model=choose(FakeLLM({"picks":[{"index":i} for i in picks]}),cands,FOODS,TODAY,DATA,8)
            with self.subTest(picks=picks):
                self.assertEqual(model,"fake");self.assertEqual(len(out),8);self.assertEqual(len(set(titles(out))),8)
        LLMPicks.model_validate({"picks":[{"index":i} for i in range(10)]})

    def test_same_dish_name_is_listed_once(self):
        self.assertEqual(titles(ranked([row("番茄湯","牛番茄","洋蔥"),row("番茄湯","牛番茄")])),["番茄湯"])
        self.assertEqual(missing_ingredients(ranked([row("番茄湯","牛番茄","洋蔥"),row("番茄湯","牛番茄")])[0]["ingredients"]),[])

    def test_refresh_tops_up_to_count(self):
        cands=ranked([row("番茄湯","牛番茄"),row("番茄沙拉","牛番茄"),row("烤番茄","牛番茄")])
        out=refresh([{**cands[0],"reason":"x"},{**cands[0],"title":"已經不能煮的菜","reason":"x"}],cands,{1:5},3)
        self.assertEqual(sorted(titles(out)),sorted(["番茄湯","番茄沙拉","烤番茄"]))

class PreferenceSwitch(unittest.TestCase):
    ROWS=[row("番茄湯","牛番茄"),row("義式番茄","牛番茄","洋蔥",cuisine="義式"),row("五星番茄","牛番茄","豬肉"),
          row("一星番茄","牛番茄"),row("四星番茄","牛番茄","牛肉"),row("三星番茄","牛番茄"),row("二星番茄","牛番茄")]
    PREFS=Preferences(frozenset({"義式"}),{dish_key(k+"番茄"):n for k,n in (("五星",5),("四星",4),("三星",3),("二星",2),("一星",1))})
    def test_on_puts_liked_first(self):
        on=[r for r in ranked(self.ROWS,self.PREFS) if not self.PREFS.hidden(r)]
        self.assertEqual(titles(on)[:3],["五星番茄","四星番茄","義式番茄"])   # 5 星 → 4 星 → 喜歡的菜系，即使缺料
        self.assertEqual(set(titles(on)),{"五星番茄","四星番茄","義式番茄","番茄湯","三星番茄"})   # 1–2 星不出現
        self.assertEqual(rule_reason(on[0],{1:5}),"你給過 5 星；還缺 1 樣：豬肉")
        self.assertIn("你喜歡的菜系：義式",rule_reason(on[2],{1:5}))
    def test_off_ignores_preferences(self):
        off=ranked(self.ROWS)
        self.assertEqual(titles(off)[0],"番茄湯");self.assertIn("一星番茄",titles(off))
        self.assertNotEqual(titles(off),titles(ranked(self.ROWS,self.PREFS)))
    def test_llm_cannot_break_preference_order(self):
        cands=[r for r in ranked(self.ROWS,self.PREFS) if not self.PREFS.hidden(r)]
        last=len(cands)-1
        out,_=choose(FakeLLM({"picks":[{"index":last}]}),cands,FOODS,TODAY,DATA,3)
        self.assertEqual(titles(out),["五星番茄","四星番茄","義式番茄"])
    def test_five_star_dish_still_blocked_by_allergy(self):
        out=catalog_recipes(self.ROWS,DATA,FOODS,[],[{"kind":"allergen","name":"豬肉"}])
        self.assertNotIn("五星番茄",titles(out))
    def test_no_data_yet(self):
        self.assertIsInstance(get_preference_reader(),StoredPreferences)
        empty=RatingPreferences(PreferenceProfile())
        self.assertTrue(empty.empty);self.assertEqual(titles(ranked(self.ROWS,empty)),titles(ranked(self.ROWS)))
        self.assertEqual([preference_state({"apply_preferences":a},p) for a,p in ((False,None),(True,empty),(True,self.PREFS))],
                         ["off","no_data","applied"])

class TomatoIsNotKetchup(unittest.TestCase):
    def test_mentions(self):
        for text,word,want in (("番茄炒蛋","番茄",True),("番茄醬","番茄",False),("加番茄醬與番茄拌炒","番茄",True),("番茄醬","番茄醬",True),
                               ("雞蛋","雞",False),("三杯雞","雞",True),("牛奶","牛",False),("玉米","米",False),("油豆腐","豆腐",True),
                               ("豆腐乳","豆腐",False),("雞蛋豆腐","豆腐",False),("馬鈴薯燉肉","馬鈴薯",True),("花生粉蒸肉","花生",True)):
            with self.subTest(text=text,word=word):self.assertEqual(mentions(text,word),want)
    def test_model_answer_is_repaired(self):
        self.assertIn("番茄醬",SYSTEM)
        w=parse(FakeLLM({"keywords_zh":["番茄醬","番茄"],"keywords_en":["ketchup","tomato"]}),"番茄可以做什麼",[])
        self.assertEqual((w.keywords_zh,w.keywords_en),(["番茄"],["tomato"]))
        w=parse(FakeLLM({"keywords_zh":["番茄醬"]}),"番茄醬可以做什麼",[])   # 真的問番茄醬就不改
        self.assertEqual(w.keywords_zh,["番茄醬"]);self.assertEqual(plain_food("咖哩粉","想吃雞"),"咖哩粉")
    def test_only_real_tomato_dishes(self):
        rows=[row("番茄炒蛋","牛番茄","雞蛋"),row("糖醋里肌","豬里肌","番茄醬"),row("番茄肉醬風里肌","豬里肌","番茄醬"),row("咖哩雞","雞腿","咖哩粉")]
        self.assertEqual(titles(chooser(Wish(keywords_zh=["番茄"]))(rows)),["番茄炒蛋"])
        self.assertEqual(titles(chooser(Wish(keywords_zh=["咖哩"]))(rows)),["咖哩雞"])
        self.assertEqual(titles(chooser(Wish(keywords_zh=["番茄醬"]))(rows)),["糖醋里肌","番茄肉醬風里肌"])
    def test_meat_and_food_classes(self):
        self.assertTrue(hit(row("滷排骨","排骨"),"豬肉") and hit(row("清蒸鱸魚","鱸魚"),"海鮮") and hit(row("炒菠菜","菠菜"),"青菜"))
        self.assertFalse(hit(row("炒蛋","雞蛋"),"雞肉") or hit(row("滷排骨","排骨"),"雞肉"))
    def test_main_food_ranks_before_steps_only(self):
        w=Wish(keywords_zh=["番茄"])
        self.assertLess(prefer(row("番茄湯","牛番茄"),w),prefer(row("燉肉","牛肋條",steps=("也可以放番茄。",)),w))

class RuleWish(unittest.TestCase):
    """AI 沒開時的關鍵字比對。"""
    def test_understands_simple_sentences(self):
        for said,want in (("番茄可以做什麼",(["番茄"],[],None)),("想吃豆腐，不要太辣，15 分鐘內",(["豆腐"],["辣"],15)),
                          ("冰箱還有高麗菜跟紅蘿蔔",(["紅蘿蔔","高麗菜"],[],None)),("想吃咖哩",(["咖哩"],[],None))):
            w=rule_wish(said)
            with self.subTest(said=said):self.assertEqual((sorted(w.keywords_zh),w.avoid,w.max_minutes),(sorted(want[0]),want[1],want[2]))
        for said in ("隨便","今天晚餐吃什麼","晚飯吃什麼","飯後呢"):
            with self.subTest(said=said):self.assertIsNone(rule_wish(said))
    def test_single_character_words(self):
        for said,foods,styles,avoid in (
            ("想喝湯",["湯"],[],[]),("有什麼蝦料理",["蝦"],[],[]),("有沒有蛋料理",["蛋"],[],[]),("想吃飯",["飯"],[],[]),
            ("雞湯",["雞","湯"],[],[]),("咖哩飯",["飯","咖哩"],[],[]),("牛肉麵",["牛肉","麵"],[],[]),
            ("想喝清淡的湯",["湯"],["清淡"],[]),("想吃蒸的",["蒸"],[],[]),("用烤箱可以做什麼",["烤箱"],[],[]),
            ("不要辣的湯",["湯"],[],["辣"]),("不太辣的魚",["魚"],[],["辣"]),("不要蝦、蟹和花枝",[],[],["蝦","蟹","花枝"]),
            ("我家小孩想吃蝦",["蝦"],[],[]),("魚香茄子",["茄子"],[],[])):
            w=rule_wish(said)
            with self.subTest(said=said):self.assertEqual((w.keywords_zh,w.styles,w.avoid),(foods,styles,avoid))
    def test_soup_is_not_a_soup_pot_or_stock(self):
        stew=row("滷肉","豬五花","高湯",tags=("鍋具:湯鍋",));soup=row("番茄蛋花","牛番茄",tags=("料理方式:湯",))
        self.assertFalse(hit(stew,"湯"));self.assertTrue(hit(soup,"湯"))
        self.assertEqual([r["title"] for r in chooser(Wish(avoid=["湯"]))([stew,soup])],["滷肉"])
        self.assertFalse(hit(row("燙青菜",tags=("鍋具:炒鍋",)),"炒"))
    def test_form_and_food_must_both_match(self):
        rows=[row("番茄湯","牛番茄"),row("炒番茄","牛番茄"),row("玉米湯","玉米")]
        self.assertEqual([r["title"] for r in chooser(Wish(keywords_zh=["番茄","湯"]))(rows)],["番茄湯"])
        self.assertEqual(len(chooser(Wish(keywords_zh=["番茄","麵"]))(rows)),2)   # 沒有麵：只看番茄

class Aromatics(unittest.TestCase):
    FOODS=[{"id":1,"name":"牛番茄","expiry_date":TODAY+timedelta(days=5)},{"id":2,"name":"牛肉片","expiry_date":TODAY+timedelta(days=9)}]
    def order(self,*rows):
        tools=[{"id":1,"name":"炒鍋"},{"id":2,"name":"烤箱"}]
        valid=catalog_recipes(list(rows),DATA,self.FOODS,tools,[])
        return [(r["title"],missing_ingredients(r["ingredients"])) for r in finish(valid,{**DATA,"count":9},self.FOODS,{1},TODAY)]
    def test_missing_garlic_does_not_push_a_dish_back(self):
        out=self.order(row("烤番茄","牛番茄",tools=("烤箱",)),row("家常番茄","牛番茄","大蒜",tools=("炒鍋",)),
                       row("涼番茄","牛番茄"),row("番茄雞","牛番茄","雞腿",tools=("炒鍋",)))
        # 完全齊全 → 只缺大蒜但有廚具 → 齊全但沒有烤箱 → 缺雞腿；大蒜仍照實列在「還缺」。
        self.assertEqual(out,[("涼番茄",[]),("家常番茄",["大蒜"]),("烤番茄",[]),("番茄雞",["雞腿"])])
    def test_aromatic_in_the_title_is_a_main_ingredient(self):
        out=self.order(row("蔥爆牛肉","牛肉片","青蔥"),row("洋蔥牛肉","牛肉片","青蔥"))
        self.assertEqual([t for t,_ in out],["洋蔥牛肉","蔥爆牛肉"])
        self.assertTrue(rank_group({"title":"蔥爆牛肉","ingredients":[{"name":"青蔥","available":False}],"tool_ids":[]},None)[0])

class Settings(unittest.TestCase):
    def test_recognises_the_question(self):
        for q in ("我現在勾了什麼","我勾了哪些選項？","目前設定是什麼","排除忌口有沒有開？","我選了幾道"):
            with self.subTest(q=q):self.assertTrue(asks_settings(q))
        for q in ("番茄可以做什麼","勾芡要用什麼","我的條件是 15 分鐘內的湯","豆漿開了幾天可以做什麼","選什麼菜好","想吃不含忌口的菜"):
            with self.subTest(q=q):self.assertFalse(asks_settings(q))
        self.assertTrue(asks_settings("現在有開忌口嗎","settings"));self.assertFalse(asks_settings("想喝湯","settings"))
    def test_answer_lists_what_is_ticked(self):
        text=describe(settings({**DATA,"count":5},[],["炒鍋"]))
        self.assertTrue(text.startswith("你目前勾了：排除忌口、允許缺少食材、優先用即期食材。"))
        for part in ("沒勾：套用偏好、少油少鹽","推薦 5 道、2 人份、難度不限","廚具：炒鍋"):self.assertIn(part,text)
        self.assertIn("沒有勾任何選項",describe(settings({**DATA,"exclude_dislikes":False,"allow_missing":False,"prioritize_expiring":False},[],[])))
    def test_settings_are_sent_to_the_model(self):
        llm=FakeLLM({"intent":"settings"});now=settings(DATA,[],[])
        self.assertEqual(parse(llm,"我開了哪些",[],now).intent,"settings")
        self.assertEqual(llm.calls[0]["settings"]["推薦道數"],3);self.assertIn("settings",SYSTEM)

class Allergens(unittest.TestCase):
    def blocked(self,food,name): return conflict([food],[{"kind":"avoid","name":name}])
    def test_category_covers_species_and_supplement(self):
        for food,name in (("白蝦","甲殼類"),("紅蟳","甲殼類"),("紅蟳","蟹"),("鯖魚","魚類"),("鮭魚","魚類"),("毛豆","大豆"),("板豆腐","大豆"),
                          ("沙母","甲殼類"),("沙公","蟹"),("情人果","芒果"),("黑豆","大豆"),("竹輪","魚類"),("帕瑪森","牛奶羊奶"),("饅頭","含麩質穀物"),("水餃皮","含麩質穀物"),("皮蛋","蛋"),("優格","牛奶羊奶"),("腰果","堅果類"),("葡萄乾","亞硫酸鹽類"),("排骨","豬肉"),
                          ("蛤蜊","海鮮"),("去骨雞腿肉","雞肉")):
            with self.subTest(food=food,name=name):self.assertTrue(self.blocked(food,name))
        for food,name in (("食用油","豬肉"),("油","豬肉"),("蛤蜊","甲殼類"),("雞肉","蛋"),("魚香茄子","魚類"),("豆芽菜","花生"),("番茄","牛奶羊奶")):
            with self.subTest(food=food,name=name):self.assertFalse(self.blocked(food,name))
    def test_official_list_is_untouched(self):
        self.assertEqual(len(ALLERGEN_CATEGORIES),11)
        self.assertLessEqual(set(allergen_supplement.CATEGORY_EXTRA),set(ALLERGEN_CATEGORIES))
        for name,extra in allergen_supplement.CATEGORY_EXTRA.items():   # 補充品項不重複列清單已有的
            self.assertFalse(set(extra)&set(ALLERGEN_CATEGORIES[name]),name)

class Eggs(unittest.TestCase):
    def test_egg_is_like_seasoning(self):
        r=ranked([row("番茄炒蛋","牛番茄","雞蛋")])[0]
        self.assertEqual(missing_ingredients(r["ingredients"]),[]);self.assertEqual(rule_reason(r,{1:5}),"食材齊全")

class MasterNames(unittest.TestCase):
    def test_200(self):
        self.assertEqual({k:len(v) for k,v in ingredient_master.categories().items()},{"蔬菜":100,"肉類":45,"海鮮":40,"豆":15})
        self.assertEqual(len(ingredient_master.names()),200)

if __name__=="__main__":
    unittest.main()
