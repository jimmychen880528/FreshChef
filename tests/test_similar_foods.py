"""名稱相似的食材不能搞混（A-M4-2）：對話比對、程式認字、庫存比對、忌口（該擋的一定擋）。"""
import unittest
from backend.food_knowledge.domain.matching import mentions
from backend.recipes.application.chat import Wish, contains, repair, rule_wish
from backend.recipes.domain.rules import conflict
from backend.food_knowledge.domain.synonyms import same_food

# (A, B)：問 A 時，只有 B 的菜不算；庫存有 B 也不能當成有 A。
DIFFERENT=(("番茄","番茄醬"),("番茄","番茄糊"),("番茄","番茄汁"),("辣椒","辣椒醬"),("辣椒","辣椒粉"),("辣椒","辣椒油"),("花生","花生醬"),("花生","花生粉"),
    ("花生","花生糖"),("牛奶","牛奶糖"),("豆腐","豆腐乳"),("豆腐","雞蛋豆腐"),("雞蛋","雞蛋豆腐"),("雞蛋","蛋糕"),("雞蛋","皮蛋"),("雞蛋","鹹蛋"),("玉米","玉米粉"),("玉米","玉米筍"),("白米","蝦米"),
    ("白米","玉米"),("地瓜","地瓜葉"),("地瓜","地瓜粉"),("番薯","地瓜葉"),("奶油","奶油乳酪"),("奶油","鮮奶油"),("鮮奶","鮮奶油"),("大蒜","蒜苗"),("青蔥","洋蔥"),("青蔥","紅蔥頭"),
    ("青蔥","油蔥酥"),("豬肉","牛絞肉"),("豬絞肉","牛絞肉"),("豬絞肉","雞絞肉"),("雞肉","雞蛋"),("牛肉","牛奶"),("牛肉","牛番茄"),("牛肉","牛蒡"),("黃豆","黃豆芽"),
    ("老薑","薑黃粉"),("蝦","蝦醬"),("起司","起司粉"),("杏仁","杏仁粉"),("烏魚","烏魚子"),("魚","魷魚"),("魚","章魚"),("馬鈴薯","地瓜"),("白蘿蔔","紅蘿蔔"),("青花菜","白花椰菜"))
SAME=(("番茄","牛番茄"),("蕃茄","牛番茄"),("番薯","地瓜"),("蕃薯","地瓜"),("洋芋","馬鈴薯"),("胡蘿蔔","紅蘿蔔"),("蚵仔","牡蠣"),("豆乾","豆干"),("蔥","青蔥"),("蒜頭","大蒜"),
    ("鮮奶","牛奶"),("蛤蠣","蛤蜊"),("中卷","透抽"),("甘藍","高麗菜"),("荷蘭豆","豌豆莢"))
# 忌口 → 一定要擋的食材。
MUST_BLOCK={"花生":("花生醬","花生粉","花生糖","花生油"),"牛奶":("鮮奶油","起司粉","優格","煉乳","奶油乳酪"),"乳製品":("牛奶","優格","起司片"),"雞蛋":("皮蛋","蛋黃","美乃滋","雞蛋豆腐"),
    "蝦":("蝦米","蝦仁","蝦醬","櫻花蝦"),"螃蟹":("紅蟳","花蟹","蟹管肉"),"甲殼類":("蝦米","紅蟳","蝦醬"),"芝麻":("胡麻醬","香油","白芝麻"),"大豆":("豆干","豆乾","豆腐乳","毛豆"),
    "黃豆":("豆干","毛豆","豆皮"),"堅果":("核桃","腰果","杏仁粉"),"麵粉":("麵包粉","烏龍麵","水餃皮"),"魚類":("柴魚高湯","魚露","三文魚"),"魚":("竹輪","柴魚片"),"海鮮":("蚵仔","蛤蠣","中卷","蝦米"),
    "番茄":("番茄醬","牛番茄","小番茄"),"豬肉":("豬絞肉","培根","貢丸"),"牛肉":("牛絞肉","牛腩")}

class SimilarFoods(unittest.TestCase):
    def test_different_foods_stay_apart(self):
        for a,b in DIFFERENT:
            with self.subTest(f"{a}/{b}"):
                self.assertFalse(contains([b],a));self.assertFalse(same_food(a,b))
                self.assertTrue(contains([b],b))
    def test_synonyms_match_both_ways(self):
        for a,b in SAME:
            with self.subTest(f"{a}/{b}"):
                self.assertTrue(same_food(a,b));self.assertTrue(contains([b],a) and contains([a],b))
    def test_rules_keep_the_whole_name(self):   # AI 不能用時，程式自己認
        for name in {x for p in DIFFERENT for x in p}-{"蛋糕"}:
            with self.subTest(name): self.assertEqual(rule_wish(name+"可以做什麼").keywords_zh,[name])
    def test_model_shortened_or_processed(self):
        words=lambda m,k:repair(Wish(keywords_zh=[k]),m).keywords_zh
        for a,b in DIFFERENT:
            if a in b and b!="蛋糕":
                with self.subTest(f"{a}/{b}"):
                    self.assertEqual(words(b+"可以做什麼",a),[b]);self.assertEqual(words(b+"可以做什麼",b),[b]);self.assertEqual(words(a+"可以做什麼",a),[a])
        self.assertEqual(words("番茄可以做什麼","番茄醬"),["番茄"]);self.assertEqual(words("想吃牛奶料理","牛奶料理"),["牛奶"])
        self.assertEqual(repair(Wish(styles=["清淡"]),"薑黃粉可以做什麼").keywords_zh,["薑黃粉"])   # 實測 Qwen 漏掉食材
        self.assertTrue(mentions("番茄和番茄醬","番茄"))
    def test_restrictions_never_miss(self):
        for name,foods in MUST_BLOCK.items():
            for f in foods:
                with self.subTest(f"{name} 擋 {f}"): self.assertTrue(conflict([f],[{"kind":"allergen","name":name}]))

    def test_only_three_lookalikes_are_relaxed(self):   # Jimmy 2026-12-22 同意放寬的三種；該擋的照擋
        hit=lambda name,*texts:conflict(list(texts),[{"kind":"allergen","name":name}])
        for name,*foods in (("亞硫酸鹽類","鹽"),("青蔥","洋蔥"),("蔥","洋蔥","加入洋蔥炒軟"),("洋蔥","青蔥","蔥","撒上蔥花"),("豬肉","牛絞肉","雞絞肉"),("豬絞肉","牛絞肉")):
            for f in foods:
                with self.subTest(f"{name} 不擋 {f}"): self.assertFalse(hit(name,f))
        for name,*foods in (("亞硫酸鹽類","金針乾","葡萄乾","蜜餞"),("亞硫酸鹽","金針乾"),("青蔥","蔥","蔥花","蔥段","珠蔥","油蔥酥","洋蔥和蔥花下鍋"),("洋蔥","洋葱","炒洋蔥"),
            ("豬肉","豬絞肉","絞肉","放入絞肉拌炒","牛絞肉和豬絞肉","排骨","培根"),("絞肉","牛絞肉","豬絞肉"),("牛肉","牛絞肉"),("雞肉","雞絞肉")):
            for f in foods:
                with self.subTest(f"{name} 擋 {f}"): self.assertTrue(hit(name,f))
        self.assertTrue(hit("豬肉","牛絞肉","絞肉"))   # 同一道菜另外寫了「絞肉」：不確定就擋

if __name__=="__main__": unittest.main()
