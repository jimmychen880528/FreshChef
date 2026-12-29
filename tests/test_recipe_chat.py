"""POST /recipes/chat 的純邏輯：Qwen 需求解析、食譜庫比對、TheMealDB 菜名搜尋、請求長度限制。全部離線。"""
import unittest
from pydantic import ValidationError
from backend.integrations.llm.client import LLMError
from backend.recipes.application.chat import Wish, parse, chooser, understood, matched, score, prefer, stock_only, without_stock_words, SYSTEM, CHAT_PROMPT_VERSION
from backend.recipes.interface.schemas import ChatRequest
from backend.recipes.infrastructure.mealdb_source import MealDbRecipeSource, SOURCE
from tests.test_llm_recommend import FakeLLM

def row(title,minutes=10,tags=(),ingredients=("雞蛋",),steps=("煮熟",),source=None):
    r={"title":title,"minutes":minutes,"tags":list(tags),"ingredients":[{"name":n} for n in ingredients],"steps":list(steps)}
    return {**r,"source":source} if source else r

class Parse(unittest.TestCase):
    def test_valid_wish_and_only_message_history_are_sent(self):
        llm=FakeLLM({"keywords_zh":["湯","清淡"],"keywords_en":["soup"],"max_minutes":15,"avoid":["辣"]})
        w=parse(llm,"想喝清淡的湯",["昨天吃太油"])
        self.assertEqual((w.keywords_zh,w.keywords_en,w.max_minutes,w.avoid),(["湯","清淡"],["soup"],15,["辣"]))
        self.assertEqual(llm.calls,[{"history":["昨天吃太油"],"message":"想喝清淡的湯"}])
        self.assertEqual(CHAT_PROMPT_VERSION,"chat-v3");self.assertIn("keywords_en",SYSTEM)

    def test_bad_answers_return_none(self):
        for reply in ({"reply":"好的！"},{"keywords_en":["soup&i=1"]},{"max_minutes":0},{"keywords_zh":[""]},
                      {"intent":"聊天"},LLMError("timeout")):
            with self.subTest(reply=reply):
                self.assertIsNone(parse(FakeLLM(reply),"湯",[]))
        self.assertIsNone(parse(None,"湯",[]))

    def test_only_the_bad_part_is_dropped(self):
        for reply,expected in (({"keywords_zh":["豆腐"],"reply":"好的！"},{}),                     # 自由文字欄位
                               ({"keywords_zh":["豆腐"],"keywords_en":["豆腐","tofu","soup&i=1"]},{"keywords_en":["tofu"]}),
                               ({"keywords_zh":"豆腐","styles":None,"max_minutes":"15"},{"max_minutes":15}),
                               ({"keywords_zh":["豆腐",""],"keywords_en":["a","b","c","d"],"max_minutes":0},{"keywords_en":["a","b","c"]})):
            with self.subTest(reply=reply): self.assertEqual(parse(FakeLLM(reply),"豆腐",[]),Wish(keywords_zh=["豆腐"],**expected))

    def test_failure_log_has_no_message_text(self):
        with self.assertLogs("backend.recipes.application.chat","WARNING") as logs:
            parse(FakeLLM({"oops":1}),"秘密的願望",[])
        self.assertNotIn("秘密",logs.output[0])

class Match(unittest.TestCase):
    def titles(self,wish,rows):
        return [r["title"] for r in chooser(wish)(rows)]

    def test_keyword_hits_title_tags_ingredients_or_steps(self):
        rows=[row("番茄炒蛋"),row("湯A",tags=["湯品"]),row("炒蛋B",ingredients=("雞蛋","牛番茄")),
              row("炒蛋C",steps=("最後加番茄",)),row("炒蛋D"),row("炒青菜",steps=("加一湯匙鹽",))]
        # 單字關鍵字不比對步驟：「湯」不能因為「一湯匙鹽」就命中
        self.assertEqual(self.titles(Wish(keywords_zh=["番茄","湯"]),rows),["番茄炒蛋","湯A","炒蛋B","炒蛋C"])

    def test_synonyms_count(self):
        self.assertEqual(self.titles(Wish(keywords_zh=["豬肉"]),[row("滷肉",ingredients=("五花肉",)),row("炒蛋")]),["滷肉"])

    def test_live_bug_tofu_does_not_match_soy_allergen_tag(self):
        # 實測：豆腐被過敏用的 terms() 展開成大豆，命中幾乎每道菜的「過敏原:大豆」，結果出現紅燒牛肉麵
        rows=[row("紅燒牛肉麵",tags=["主食材:牛腩","過敏原:大豆"],ingredients=("牛腩","醬油")),
              row("麻婆豆腐",tags=["主食材:豆腐","過敏原:大豆"]),row("味噌湯",tags=["主食材:豆腐"]),
              row("蘑菇燒",ingredients=("板豆腐",))]
        self.assertEqual(self.titles(Wish(keywords_zh=["豆腐","清淡"]),rows),["麻婆豆腐","味噌湯","蘑菇燒"])

    def test_keyword_no_recipe_has_is_soft(self):
        rows=[row("麻婆豆腐"),row("清燉豆腐",tags=["口味:清淡"]),row("炒蛋")]
        # 清淡有找得到：豆腐或清淡命中都算；咖哩完全找不到：不影響豆腐的命中
        self.assertEqual(self.titles(Wish(keywords_zh=["豆腐","咖哩"]),rows),["麻婆豆腐","清燉豆腐"])
        # 所有關鍵字都找不到：食譜庫算沒命中（交給外部或一般推薦）
        self.assertEqual(self.titles(Wish(keywords_zh=["咖哩"]),rows),[])
        # 只有口味（styles）沒有關鍵字：全部都算，口味只影響排序
        self.assertEqual(len(self.titles(Wish(styles=["清淡"]),rows)),3)

    def test_score_prefers_more_matches(self):
        w=Wish(keywords_zh=["豆腐"],styles=["清淡"])
        self.assertEqual(score({"title":"清淡豆腐湯","ingredients":[],"steps":[]},w),2.5)   # 兩個都命中，菜名就寫著豆腐再加一點
        self.assertEqual(score({"title":"麻婆豆腐","ingredients":[],"steps":[]},w),1.25)

    def test_max_minutes_unknown_time_passes(self):
        # 主管決定：食譜庫只有 34/94 標了時間，沒標的算符合（排序排在有標的後面）
        rows=[row("蒸蛋",minutes=15),row("烤蛋",minutes=30),row("蛋",minutes=None)]
        self.assertEqual(self.titles(Wish(keywords_zh=["蛋"],max_minutes=15),rows),["蒸蛋","蛋"])

    def test_known_time_first_within_group(self):
        from datetime import date
        from backend.recipes.application.candidates import finish
        def cand(title,minutes):
            return {"title":title,"minutes":minutes,"difficulty":"easy","steps":["煮"],"warnings":[],"tool_ids":[],
                    "required_kitchenware":[],"ingredients":[{"ingredient_id":1,"name":"雞蛋","available":True}]}
        data={"count":12,"prioritize_expiring":True}
        valid=[cand("沒標蛋",None),cand("蒸蛋",10),cand("沒標蛋2",None),cand("炒蛋",5)]
        foods=[{"id":1,"name":"雞蛋","expiry_date":date(2026,12,20)}]
        w=Wish(keywords_zh=["蛋"],max_minutes=15)
        out=finish(valid,data,foods,set(),date(2026,12,17),lambda r:prefer(r,w))
        self.assertEqual([r["title"] for r in out],["蒸蛋","炒蛋","沒標蛋","沒標蛋2"])
        # 沒有時間上限：不因時間調整順序
        out=finish(valid,data,foods,set(),date(2026,12,17),lambda r:prefer(r,Wish(keywords_zh=["蛋"])))
        self.assertEqual([r["title"] for r in out],["沒標蛋","蒸蛋","沒標蛋2","炒蛋"])

    def test_avoid_only_narrows(self):
        rows=[row("蛋花湯"),row("番茄炒蛋",steps=("加一湯匙油",))]   # 避開也只看菜名、標籤、食材
        self.assertEqual(self.titles(Wish(keywords_zh=["蛋"],avoid=["湯"]),rows),["番茄炒蛋"])

    def test_no_keywords_means_every_recipe_within_limits(self):
        self.assertEqual(self.titles(Wish(max_minutes=20),[row("任何菜",minutes=20),row("慢燉",minutes=90)]),["任何菜"])

    def test_external_rows_pass_keyword_but_not_limits(self):
        rows=[row("Beef-free stew",minutes=None,source=SOURCE),row("Beef stew",ingredients=("牛肉",),source=SOURCE)]
        self.assertEqual(self.titles(Wish(keywords_zh=["湯"],avoid=["牛肉"]),rows),["Beef-free stew"])

    def test_understood_and_matched(self):
        w=Wish(keywords_zh=["湯"],styles=["清淡"],max_minutes=15,avoid=["辣","牛肉"])
        self.assertEqual(understood(w),"湯、清淡、15 分鐘內、不要辣、不要牛肉")
        self.assertEqual(understood(Wish()),"")
        r={"title":"番茄蛋花湯","ingredients":[{"name":"雞蛋"}],"steps":["煮"]}
        self.assertEqual(matched(r,Wish(keywords_zh=["湯","蛋"],styles=["清淡"])),["湯","蛋"])

class HistoryPrompt(unittest.TestCase):
    """實測：第三句「想做咖哩」後仍保留舊的豆腐、不要湯。只能檢查提示詞與解析；真模型由 pm 實測。"""
    def test_prompt_says_latest_message_replaces_old_dish(self):
        for words in ("以最新的 message 為準","換了新的菜或主要食材","丟掉 history 裡舊的菜名與食材","衝突","styles"):
            self.assertIn(words,SYSTEM)

    def test_new_dish_wish_is_parsed(self):
        llm=FakeLLM({"keywords_zh":["咖哩"],"styles":[],"keywords_en":["curry"],"max_minutes":15,"avoid":[]})
        w=parse(llm,"想做咖哩",["想吃豆腐，清淡一點","不要湯，15 分鐘內"])
        self.assertEqual(understood(w),"咖哩、15 分鐘內")
        self.assertEqual(llm.calls[0]["history"],["想吃豆腐，清淡一點","不要湯，15 分鐘內"])

class SearchNames(unittest.TestCase):
    def meal(self,i,title):
        return {"idMeal":str(i),"strMeal":title,"strInstructions":"Boil.\nServe.","strIngredient1":"Eggs","strMeasure1":"2"}

    def test_names_are_url_encoded_and_rows_deduplicated(self):
        paths=[]
        def fetch(path):
            paths.append(path)
            return {"meals":[self.meal(1,"Egg Soup"),self.meal(2,"Egg Drop")]}
        rows=MealDbRecipeSource(fetch_json=fetch).search_names(["egg soup","egg"])
        self.assertEqual(paths,["/search.php?s=egg%20soup","/search.php?s=egg"])
        self.assertEqual([r["title"] for r in rows],["Egg Soup","Egg Drop"])
        self.assertTrue(all(r["source"]==SOURCE and r["needs_translation"] for r in rows))

    def test_errors_return_empty(self):
        def boom(path): raise OSError("down")
        self.assertEqual(MealDbRecipeSource(fetch_json=boom).search_names(["soup"]),[])
        self.assertEqual(MealDbRecipeSource(fetch_json=lambda p:{"meals":None}).search_names(["soup"]),[])

class RequestLimits(unittest.TestCase):
    BASE={"servings":2,"message":"想喝湯"}
    def test_limits(self):
        self.assertEqual(ChatRequest.model_validate(self.BASE).history,[])
        ChatRequest.model_validate({**self.BASE,"message":"湯"*200,"history":["湯"*200]*5})
        for bad in ({"message":"湯"*201},{"message":""},{"message":"   "},{"history":["a"]*6},{"history":["a"*201]},
                    {"history":[""]},{"history":"湯"},{"reply":"x"}):
            with self.subTest(bad=bad),self.assertRaises(ValidationError):
                ChatRequest.model_validate({**self.BASE,**bad})
        self.assertNotIn("message",ChatRequest.model_validate(self.BASE).model_dump(exclude={"message","history"}))

class RepairQwen(unittest.TestCase):
    """真的 qwen2.5:7b 問「想喝番茄湯」時的錯誤回答（2026-12-22 實測）。"""
    def ask(self,message,history=(),**reply): return parse(FakeLLM(reply),message,list(history))
    def test_simplified_compound_and_invented_food(self):
        w=self.ask("想喝番茄湯",keywords_zh=["番茄汤","番茄","豆腐"],styles=["汤"],keywords_en=["tomato soup","tofu"])
        self.assertEqual((w.keywords_zh,w.styles,w.keywords_en),(["番茄","湯"],[],[]))
        rows=[row("番茄燒豆腐",ingredients=("牛番茄","板豆腐")),row("番茄蛋花湯",ingredients=("牛番茄","雞蛋"))]
        self.assertEqual([r["title"] for r in chooser(w)(rows)],["番茄蛋花湯"])
    def test_what_the_user_said_is_kept(self):
        for message,words,expected in (
                ("想喝雞湯",["雞肉","湯"],["雞肉","湯"]),("番茄炒蛋",["番茄","雞蛋"],["番茄","雞蛋"]),
                ("洋芋可以做什麼",["馬鈴薯"],["馬鈴薯"]),("想喝蛋花湯",["蛋花湯"],["蛋花湯"]),
                ("想喝番茄汤",["番茄汤"],["番茄","湯"]),("牛肉面",["牛肉面"],["牛肉","麵"]),
                ("豆干怎麼煮",["豆干"],["豆干"]),("冰箱剩下的",["豆腐"],["豆腐"])):
            with self.subTest(message=message): self.assertEqual(self.ask(message,keywords_zh=words).keywords_zh,expected)
        w=self.ask("想喝湯",["想吃番茄"],keywords_zh=["番茄","湯"],keywords_en=["tomato"],styles=["台式"],avoid=["鸡肉"])
        self.assertEqual((w.keywords_zh,w.keywords_en,w.styles,w.avoid),(["番茄","湯"],["tomato"],["台式"],["雞肉"]))

    def test_dish_form_is_never_lost_or_reversed(self):
        for message,reply,words,avoid in (
                ("想喝湯",{"keywords_zh":["麻婆豆腐"]},["湯"],[]),("想喝湯",{"keywords_zh":[],"styles":["清淡"]},["湯"],[]),
                ("有沒有湯",{},["湯"],[]),("想喝雞湯",{"keywords_zh":["雞湯"],"avoid":["湯"]},["雞","湯"],[]),
                ("不想喝湯",{"avoid":["湯"]},[],["湯"]),("不要湯",{"avoid":["湯"]},[],["湯"]),
                ("不要辣的湯",{"keywords_zh":["湯"],"avoid":["辣"]},["湯"],["辣"]),
                ("昨天喝湯了，今天想吃雞肉",{"keywords_zh":["雞肉"]},["雞肉"],[]),
                ("今天想煮飯",{"keywords_zh":[]},[],[]),("我只有湯鍋，想吃豆腐",{"keywords_zh":["豆腐"]},["豆腐"],[])):
            with self.subTest(message=message,reply=reply):
                w=self.ask(message,**reply);self.assertEqual((w.keywords_zh,w.avoid),(words,avoid))

class StockOnly(unittest.TestCase):
    def test_phrases(self):
        for m in ("用我冰箱有的食材煮","用冰箱裡現有的食材","冰箱剩下的可以煮什麼","家裡有什麼可以煮","只用現有食材","我不想再買東西","用现有的食材煮汤",
                  "不要缺料的","食材齊全的菜","用我目前有的食材","冰箱還有什麼可以煮"):
            with self.subTest(m=m): self.assertTrue(stock_only(m))
        for m in ("冰箱有番茄，可以做什麼","冰箱沒有的也可以","我有的時候想吃辣","想喝湯","番茄可以做什麼","現在有什麼湯","不一定要用冰箱有的食材","有沒有湯"):
            with self.subTest(m=m): self.assertFalse(stock_only(m))
    def test_latest_mention_wins(self):
        self.assertTrue(stock_only("想喝湯",["用冰箱有的食材"]))
        self.assertFalse(stock_only("可以買一點",["用冰箱有的食材"]))
        self.assertFalse(stock_only("想喝湯",["用冰箱有的食材","缺料也沒關係"]))
    def test_words_are_not_searched_as_a_dish(self):
        self.assertEqual(without_stock_words("用我冰箱有的食材煮"),"")
        self.assertEqual(without_stock_words("用冰箱有的食材煮湯"),"煮湯")
        self.assertEqual(without_stock_words("番茄可以做什麼"),"番茄可以做什麼")

class OldTopicIsNotAvoided(unittest.TestCase):
    def test_avoid_needs_a_refusal(self):
        from backend.recipes.application.chat import repair
        wish=lambda:Wish(keywords_zh=["番茄","湯"],avoid=["佛跳牆"])
        self.assertEqual(repair(wish(),"想喝番茄湯",["想吃佛跳牆"]).avoid,[])
        self.assertEqual(repair(wish(),"想喝番茄湯，不要佛跳牆").avoid,["佛跳牆"])

class NewTopicAndTaste(unittest.TestCase):
    def words(self,message,keywords,styles=(),history=()):
        from backend.recipes.application.chat import repair
        w=repair(Wish(keywords_zh=list(keywords),styles=list(styles)),message,list(history));return w.keywords_zh,w.styles
    def test_new_dish_drops_the_old_food(self):   # 實測 Qwen 把「豆腐可以做什麼」的豆腐留到「想吃咖哩」
        old=["豆腐可以做什麼"]
        self.assertEqual(self.words("想吃咖哩",["豆腐","咖哩"],history=old)[0],["咖哩"])
        self.assertEqual(self.words("想吃咖哩",["豆腐","咖喱"],history=old)[0],["咖哩"])   # Qwen 的寫法
        self.assertEqual(self.words("再加雞肉",["豆腐","雞肉"],history=old)[0],["豆腐","雞肉"])
        self.assertEqual(self.words("換成湯",["豆腐","湯"],history=old)[0],["豆腐","湯"])
        self.assertEqual(self.words("快一點的",["豆腐"],["快速"],old)[0],["豆腐"])
    def test_taste_alone_is_required(self):   # 實測「吃辣的」混進番茄馬鈴薯燉肉
        self.assertEqual(self.words("吃辣的",[],["辣"]),(["辣"],[]))
        self.assertEqual(self.words("想吃清淡的",[],["清淡"]),([],["清淡"]))
        self.assertEqual(self.words("想吃辣的豆腐",["豆腐"],["辣"]),(["豆腐"],["辣"]))
        self.assertEqual(self.words("不要辣的",[],[]),([],[]))

class SwitchWords(unittest.TestCase):
    def test_switch_is_not_a_dish(self):
        from backend.recipes.application.chat import rule_wish
        self.assertEqual(rule_wish("換成湯").keywords_zh,["湯"]);self.assertEqual(rule_wish("改成咖哩").keywords_zh,["咖哩"])

class AskingForIdeas(unittest.TestCase):
    """實測問「番茄可以做什麼菜」，Qwen 自己舉了三道菜，結果只找那三道。"""
    def test_examples_are_replaced_by_the_food(self):
        from backend.recipes.application.chat import repair
        words=lambda m,*k:repair(Wish(keywords_zh=list(k)),m).keywords_zh
        self.assertEqual(words("番茄可以做什麼菜","番茄炒蛋","番茄牛腩","番茄炖豆腐"),["番茄"])
        self.assertEqual(words("豆腐可以做什麼","麻婆豆腐","豆腐湯"),["豆腐"])
        self.assertEqual(words("想吃麻婆豆腐","麻婆豆腐"),["麻婆豆腐"])
        self.assertEqual(words("番茄炒蛋怎麼做","番茄炒蛋"),["番茄炒蛋"])


class Amounts(unittest.TestCase):
    """對話說的人數與道數由程式讀，不交給模型（2026-12-23 實測：4人份、5道都沒套用）。"""
    def test_servings_and_count_are_read(self):
        from backend.recipes.application.chat import amounts
        for m,expected in (("我想煮4人份，幫我想5道料理",{"servings":4,"count":5}),("四人份，兩道菜",{"servings":4,"count":2}),
                           ("三個人吃，想喝湯",{"servings":3}),("１０道",{"count":10}),("十二人份的咖哩",{"servings":12}),
                           ("30人份",{"servings":12}),("想吃一道番茄炒蛋",{}),("番茄可以做什麼",{})):
            with self.subTest(m=m): self.assertEqual(amounts(m),expected)

    def test_amounts_are_not_sent_as_keywords(self):
        from backend.recipes.application.chat import without_amounts, repair
        self.assertEqual(without_amounts("我想煮4人份，幫我想5道料理"),"")
        self.assertEqual(without_amounts("番茄可以做什麼"),"番茄可以做什麼")
        self.assertEqual(repair(Wish(keywords_zh=["4人份","咖哩"]),"4人份的咖哩").keywords_zh,["咖哩"])

    def test_generic_words_are_not_keywords(self):
        from backend.recipes.application.chat import repair
        self.assertTrue(stock_only("用我現有的所有食材生成食譜"))
        self.assertEqual(without_stock_words("用我現有的所有食材生成食譜"),"")
        self.assertEqual(repair(Wish(keywords_zh=["食材生成"]),"生成食譜").keywords_zh,[])

if __name__=="__main__":
    unittest.main()
