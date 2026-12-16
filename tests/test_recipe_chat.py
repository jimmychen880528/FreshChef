"""POST /recipes/chat 的純邏輯：Qwen 需求解析、食譜庫比對、TheMealDB 菜名搜尋、請求長度限制。全部離線。"""
import unittest
from pydantic import ValidationError
from backend.llm_client import LLMError
from backend.recipe_chat import Wish,parse,chooser,understood,matched,SYSTEM,CHAT_PROMPT_VERSION
from backend.recipe_schemas import ChatRequest
from backend.recipe_sources import MealDbRecipeSource,SOURCE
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
        self.assertEqual(CHAT_PROMPT_VERSION,"chat-v1");self.assertIn("keywords_en",SYSTEM)

    def test_bad_answers_return_none(self):
        for reply in ({"keywords_zh":["湯"],"reply":"好的！"},               # 自由文字欄位
                      {"keywords_zh":["a"]*6},                             # 超過 5 個
                      {"keywords_en":["soup&i=1"]},                        # 英文只能是字母、空白、連字號
                      {"keywords_en":["a","b","c","d"]},
                      {"max_minutes":0},{"max_minutes":"15"},{"keywords_zh":[""]},
                      LLMError("timeout")):
            with self.subTest(reply=reply):
                self.assertIsNone(parse(FakeLLM(reply),"湯",[]))
        self.assertIsNone(parse(None,"湯",[]))

    def test_failure_log_has_no_message_text(self):
        with self.assertLogs("backend.recipe_chat","WARNING") as logs:
            parse(FakeLLM({"oops":1}),"秘密的願望",[])
        self.assertNotIn("秘密",logs.output[0])

class Match(unittest.TestCase):
    def test_keyword_hits_title_tags_ingredients_or_steps(self):
        pick=chooser(Wish(keywords_zh=["番茄","湯"]))
        self.assertTrue(pick(row("番茄炒蛋")))
        self.assertTrue(pick(row("炒蛋",tags=["湯品"])))
        self.assertTrue(pick(row("炒蛋",ingredients=("雞蛋","牛番茄"))))
        self.assertTrue(pick(row("炒蛋",steps=("最後加番茄",))))
        self.assertFalse(pick(row("炒蛋")))
        # 單字關鍵字不比對步驟：「湯」不能因為「一湯匙鹽」就命中
        self.assertFalse(pick(row("炒青菜",steps=("加一湯匙鹽",))))

    def test_synonyms_count(self):
        self.assertTrue(chooser(Wish(keywords_zh=["豬肉"]))(row("滷肉",ingredients=("五花肉",))))

    def test_max_minutes(self):
        pick=chooser(Wish(keywords_zh=["蛋"],max_minutes=15))
        self.assertTrue(pick(row("蒸蛋",minutes=15)))
        self.assertFalse(pick(row("烤蛋",minutes=30)))
        self.assertFalse(pick(row("蛋",minutes=None)))   # 不知道時間就不算符合「15 分鐘內」

    def test_avoid_only_narrows(self):
        pick=chooser(Wish(keywords_zh=["蛋"],avoid=["湯"]))
        self.assertFalse(pick(row("蛋花湯")))
        self.assertTrue(pick(row("番茄炒蛋",steps=("加一湯匙油",))))   # 避開也只看菜名、標籤、食材

    def test_no_keywords_means_every_recipe_within_limits(self):
        pick=chooser(Wish(max_minutes=20))
        self.assertTrue(pick(row("任何菜",minutes=20)));self.assertFalse(pick(row("慢燉",minutes=90)))

    def test_external_rows_pass_keyword_but_not_limits(self):
        pick=chooser(Wish(keywords_zh=["湯"],avoid=["牛肉"]))
        self.assertTrue(pick(row("Beef-free stew",minutes=None,source=SOURCE)))
        self.assertFalse(pick(row("Beef stew",ingredients=("牛肉",),source=SOURCE)))

    def test_understood_and_matched(self):
        w=Wish(keywords_zh=["湯","清淡"],max_minutes=15,avoid=["辣","牛肉"])
        self.assertEqual(understood(w),"湯、清淡、15 分鐘內、不要辣、不要牛肉")
        self.assertEqual(understood(Wish()),"")
        r={"title":"番茄蛋花湯","ingredients":[{"name":"雞蛋"}],"steps":["煮"]}
        self.assertEqual(matched(r,Wish(keywords_zh=["湯","清淡","蛋"])),["湯","蛋"])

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

if __name__=="__main__":
    unittest.main()
