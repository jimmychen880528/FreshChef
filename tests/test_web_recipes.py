"""網路食譜（Tavily 搜尋 + Gemini 整理）：全部離線測試（假的 post_json），不需要金鑰也不連網。"""
import json,os,unittest
from urllib.error import HTTPError
from datetime import date,timedelta
from unittest.mock import patch
from backend.integrations.llm import client as llm_client
from backend.recipes.infrastructure import web_recipes
from backend.food_knowledge.domain.allergens import allergen_tags
from backend.recipes.infrastructure.web_recipes import WebRecipeSource, get_web_recipe_source, to_row, local_row, json_object, pages_from, fits, SOURCE, NOTE, TAVILY_URL, PAGE_CHARS
from backend.recipes.application.validation import catalog_recipes

TODAY=date(2026,12,18)
DATA={"servings":2,"exclude_dislikes":True,"allow_missing":True,"prioritize_expiring":True,
      "low_oil_low_salt":False,"count":3,"difficulty":"all"}
URL="https://icook.tw/recipes/123"
URLS={URL}
RECIPE={"title":"番茄炒蛋","source_url":URL,"minutes":15,"difficulty":"easy","cuisine":"台式",
        "ingredients":[{"name":"雞蛋","quantity":3,"unit":"顆"},{"name":"牛番茄","quantity":2,"unit":"顆"},{"name":"鹽","quantity":"少許","unit":""}],
        "steps":["番茄切塊。","蛋打散炒到半熟。","加入番茄拌炒。"],"kitchenware":["炒鍋"]}
PAGES={"results":[{"url":URL,"title":"番茄炒蛋","content":"摘要","raw_content":"食材：雞蛋 3 顆、番茄 2 顆。做法：…"},
                  {"url":"https://www.example.com/tomato/","title":"番茄蛋花湯","content":"番茄蛋花湯做法"}]}

def gemini(recipes,fence=False):
    text=json.dumps({"recipes":recipes},ensure_ascii=False)
    if fence: text="以下是結果：\n```json\n"+text+"\n```"
    return {"candidates":[{"content":{"parts":[{"text":text}]}}]}

class Fake:
    """依網址回應：Tavily 回 pages，Gemini 回 reply；值是 Exception 時丟出。"""
    def __init__(self,pages=PAGES,reply=None):
        self.pages=pages;self.reply=gemini([RECIPE]) if reply is None else reply;self.calls=[]
    def __call__(self,url,headers,body):
        self.calls.append((url,headers,body))
        data=self.pages if url==TAVILY_URL else self.reply
        if isinstance(data,Exception):raise data
        return data

def source(**kw):
    fake=Fake(**kw)
    return WebRecipeSource("tvly-test","gemini-test",post_json=fake),fake

class WebRecipes(unittest.TestCase):
    def setUp(self):web_recipes._cache.clear()

    def test_search_then_structure(self):
        src,fake=source(reply=gemini([RECIPE],fence=True))
        rows=src.search(["牛番茄","雞蛋"])
        self.assertEqual(len(rows),1);r=rows[0]
        self.assertEqual((r["title"],r["source"],r["source_url"],r["note"]),("番茄炒蛋",SOURCE,URL,NOTE))
        self.assertEqual((r["required_kitchenware"],r["cuisine_tag"]),(["炒鍋"],"台式"))
        self.assertIn({"name":"鹽","quantity":1,"unit":"適量"},r["ingredients"])   # 數量不是數字 → 適量
        self.assertEqual(to_row({**RECIPE,"ingredients":[{"name":"鹽","quantity":1,"unit":"少許"}]},URLS)["ingredients"],
                         [{"name":"鹽","quantity":1,"unit":"適量"}])
        self.assertIn("過敏原:蛋",r["tags"]);self.assertFalse(r["needs_translation"])
        (t_url,t_headers,t_body),(g_url,g_headers,g_body)=fake.calls
        self.assertEqual((t_url,t_headers),(TAVILY_URL,{"Authorization":"Bearer tvly-test"}))
        self.assertEqual(t_body["query"],"牛番茄 雞蛋 食譜 做法");self.assertEqual(t_body["country"],"taiwan")
        self.assertIn(":generateContent",g_url);self.assertEqual(g_headers,{"x-goog-api-key":"gemini-test"})
        self.assertNotIn("tools",g_body)   # 不開 Google 搜尋，免費額度即可
        prompt=g_body["contents"][0]["parts"][0]["text"]
        self.assertIn("食材：雞蛋 3 顆",prompt)   # 優先用完整內文
        self.assertIn("https://www.example.com/tomato",prompt)

    def test_only_food_names_go_to_search(self):
        src,fake=source()
        src.search(["雞蛋","牛番茄","青椒","菠菜"])
        body=fake.calls[0][2]
        self.assertEqual(body["query"],"雞蛋 牛番茄 青椒 食譜 做法")   # 只用最快到期的 3 樣
        self.assertEqual(set(body),{"query","max_results","search_depth","topic","country","include_raw_content"})

    def test_source_must_be_a_searched_page(self):
        made_up={**RECIPE,"title":"亂編","source_url":"https://icook.tw/recipes/999"}   # 同網站但不是這次搜尋到的頁
        slash={**RECIPE,"title":"番茄蛋花湯","source_url":"https://www.example.com/tomato/"}
        http={**RECIPE,"title":"http","source_url":"http://icook.tw/recipes/123"}
        src,_=source(reply=gemini([made_up,slash,http]))
        self.assertEqual([r["title"] for r in src.search(["雞蛋"])],["番茄蛋花湯"])

    def test_no_pages_skips_gemini(self):
        src,fake=source(pages={"results":[{"url":"javascript:alert(1)","content":"x"},{"url":"https://a.tw/1","content":"  "}]})
        self.assertEqual(src.search(["雞蛋"]),[])
        self.assertEqual(len(fake.calls),1)

    def test_pages_are_trimmed(self):
        pages=pages_from({"results":[{"url":URL,"content":"摘要","raw_content":"字"*(PAGE_CHARS+10)},
                                     {"url":URL+"/","content":"重複的網址"}]},6)
        self.assertEqual(len(pages),1);self.assertEqual(len(pages[0]["content"]),PAGE_CHARS)

    def test_bad_recipe_fields_are_dropped_or_fixed(self):
        self.assertIsNone(to_row({**RECIPE,"steps":[]},URLS))
        self.assertIsNone(to_row({**RECIPE,"ingredients":"雞蛋"},URLS))
        self.assertIsNone(to_row({**RECIPE,"title":"  "},URLS))
        r=to_row({**RECIPE,"minutes":True,"difficulty":"超難"},URLS)
        self.assertEqual((r["minutes"],r["difficulty"]),(None,"easy"))
        self.assertIn("料理方式:炸",to_row({**RECIPE,"steps":["下鍋油炸到金黃。"]},URLS)["tags"])
        self.assertNotIn("料理方式:炸",to_row({**RECIPE,"steps":["拌入炸醬。"]},URLS)["tags"])

    def test_unknown_cuisine_or_kitchenware_is_rejected(self):
        # A-M4-1：菜系、廚具檢查不通過的整道不顯示，不猜也不補預設值
        for bad in ({"cuisine":"火星菜"},{"cuisine":None},{"kitchenware":["炒鍋","果汁機"]},{"kitchenware":None},{"kitchenware":"炒鍋"}):
            with self.subTest(bad=bad):self.assertIsNone(to_row({**RECIPE,**bad},URLS))
        self.assertIsNotNone(to_row({**RECIPE,"kitchenware":[]},URLS))   # 涼拌：不需要廚具

    def test_common_web_spellings(self):
        row=to_row({**RECIPE,"ingredients":[{"name":n,"quantity":1,"unit":"份"} for n in ("蔥段","姜片","精鹽","全雞")]},URLS)
        self.assertEqual([i["name"] for i in row["ingredients"]],["青蔥","老薑","鹽","全雞"])

    def test_fits_users_kitchenware(self):
        row=to_row(RECIPE,URLS)
        self.assertTrue(fits(row,{"炒鍋","電鍋"}) and fits(row,set()))
        self.assertFalse(fits(row,{"電鍋"}))

    def test_allergen_tags(self):
        self.assertEqual(allergen_tags(["蝦仁炒蛋","蝦仁","雞蛋"]),["過敏原:甲殼類","過敏原:蛋"])
        self.assertIn("過敏原:大豆",allergen_tags(["麻婆豆腐","板豆腐"]))
        self.assertEqual(allergen_tags(["燙青菜","空心菜"]),[])

    def test_json_object_tolerates_extra_text(self):
        self.assertEqual(json_object('好的：{"recipes":[]} 祝用餐愉快'),{"recipes":[]})
        with self.assertRaises(ValueError):json_object("找不到食譜")

    def test_errors_return_empty(self):
        cases=[dict(pages=OSError("timeout")),dict(reply=OSError("429")),dict(reply={"candidates":[]}),
               dict(reply={"candidates":[{"content":{"parts":[{"text":"沒有 JSON"}]}}]}),dict(reply=gemini("不是清單"))]
        for kw in cases:
            web_recipes._cache.clear()
            self.assertEqual(source(**kw)[0].search(["雞蛋"]),[],kw)

    def test_gemini_busy_is_retried_once(self):
        busy=lambda:HTTPError("https://g",503,"busy",{},None)
        class Flaky(Fake):
            def __init__(self,fails):super().__init__();self.fails=fails
            def __call__(self,url,headers,body):
                if url!=TAVILY_URL and self.fails:
                    self.fails-=1;self.calls.append((url,headers,body));raise busy()
                return super().__call__(url,headers,body)
        with patch.object(web_recipes,"RETRY_SECONDS",0):
            once=Flaky(1);src=WebRecipeSource("t","g",post_json=once)
            self.assertEqual(len(src.search(["雞蛋"])),1);self.assertEqual(len(once.calls),3)
            web_recipes._cache.clear()
            twice=Flaky(2);src=WebRecipeSource("t","g",post_json=twice)
            self.assertEqual(src.search(["雞蛋"]),[]);self.assertEqual(len(twice.calls),3)
            web_recipes._cache.clear()
            src,fake=source(reply=HTTPError("https://g",429,"quota",{},None))
            self.assertEqual(src.search(["雞蛋"]),[]);self.assertEqual(len(fake.calls),2)   # 429 不重試

    def test_same_foods_use_cache_but_failures_do_not(self):
        src,fake=source()
        src.search(["雞蛋","牛番茄"]);src.search(["牛番茄","雞蛋"])
        self.assertEqual(len(fake.calls),2)   # 一次 Tavily + 一次 Gemini
        bad,fake2=source(pages=OSError("x"))
        bad.search(["青椒"]);bad.search(["青椒"])
        self.assertEqual(len(fake2.calls),2)

    def test_search_dishes_for_chat(self):
        src,fake=source()
        self.assertEqual(len(src.search_dishes(["番茄炒蛋"])),1)
        self.assertEqual(fake.calls[0][2]["query"],"番茄炒蛋 食譜 做法")
        self.assertEqual(src.search_dishes([]),[])

    def test_rows_pass_normal_recipe_checks(self):
        row=to_row(RECIPE,URLS)
        foods=[{"id":1,"name":"雞蛋","expiry_date":TODAY+timedelta(days=1)}]
        tools=[{"id":1,"name":"炒鍋"}]
        out=catalog_recipes([row],DATA,foods,tools,[])
        self.assertEqual(out[0]["source"],SOURCE);self.assertIsNone(out[0]["base_servings"])
        self.assertEqual(catalog_recipes([row],DATA,foods,tools,[{"kind":"allergen","name":"蛋"}]),[])

    def test_bad_config_is_rejected(self):
        with self.assertRaises(ValueError):WebRecipeSource("","g")
        with self.assertRaises(ValueError):WebRecipeSource("t","key with space")
        with self.assertRaises(ValueError):WebRecipeSource("t","g",model="../evil")

class FakeLocal:
    """本機 Qwen：依序回覆；值是 Exception 時丟出。"""
    name="ollama:q"
    def __init__(self,*replies):self.replies=list(replies);self.seen=[]
    def chat_json(self,system,user):
        self.seen.append(user);r=self.replies.pop(0)
        if isinstance(r,Exception):raise r
        return r

LOCAL={"title":"番茄炒蛋","minutes":15,"difficulty":"easy","cuisine":"台式","kitchenware":["炒鍋"],
       "ingredients":["雞蛋|3|顆","番茄2顆","鹽"],"steps":[{"step":"番茄切塊。"},"下鍋炒熟。"]}
PAGE={"url":URL,"title":"番茄炒蛋","content":"食材：雞蛋 3 顆、番茄2顆、鹽、蝦米。做法：番茄切塊，下鍋和蛋一起炒熟。"}

class LocalFallback(unittest.TestCase):
    """Gemini 不能用時由本機 Qwen 整理網頁。"""
    def setUp(self):
        web_recipes._cache.clear();llm_client._cooling.clear();self.addCleanup(llm_client._cooling.clear)
    def make(self,reply,*local,key="g"):
        fake=Fake(pages={"results":[{"url":PAGE["url"],"title":PAGE["title"],"content":PAGE["content"]}]},reply=reply)
        qwen=FakeLocal(*local);return WebRecipeSource("t",key,post_json=fake,local=qwen),fake,qwen

    def test_quota_uses_local_and_cools_down(self):
        src,fake,qwen=self.make(HTTPError("https://g",429,"quota",{},None),LOCAL,LOCAL)
        self.assertEqual([r["title"] for r in src.search_dishes(["番茄炒蛋"])],["番茄炒蛋"])
        self.assertEqual(len(fake.calls),2)
        web_recipes._cache.clear();src.search_dishes(["番茄炒蛋"])
        self.assertEqual(len(fake.calls),3)   # 冷卻中：只搜尋，不再先等 Gemini 失敗

    def test_no_gemini_key_or_bad_answer(self):
        src,fake,_=self.make(None,LOCAL,key=None)
        self.assertEqual(len(src.search(["雞蛋"])),1);self.assertEqual(len(fake.calls),1)
        web_recipes._cache.clear()
        src,_,_=self.make({"candidates":[]},LOCAL)
        self.assertEqual(len(src.search(["雞蛋"])),1);self.assertFalse(llm_client.is_cooling("gemini:"+src.model))
        web_recipes._cache.clear()
        src,_,_=self.make({"candidates":[]},llm_client.LLMError("timeout"))
        self.assertEqual(src.search(["雞蛋"]),[])
        with self.assertRaises(ValueError):WebRecipeSource("t",None)

    def test_page_without_recipe_does_not_use_up_the_quota(self):
        pages={"results":[{"url":f"https://a.example/{n}","title":"番茄炒蛋","content":PAGE["content"]} for n in range(5)]}
        qwen=FakeLocal({"title":""},{**LOCAL,"kitchenware":["甕"]},LOCAL,LOCAL);src=WebRecipeSource("t",None,post_json=Fake(pages=pages),local=qwen)
        self.assertEqual([r["source_url"] for r in src.search(["雞蛋"])],["https://a.example/2","https://a.example/3"])

    def test_local_row_checks(self):
        r=local_row(LOCAL,PAGE)
        self.assertEqual([(i["name"],i["quantity"],i["unit"]) for i in r["ingredients"]],[("雞蛋",3,"顆"),("番茄",2,"顆"),("鹽",1,"適量")])
        self.assertEqual((r["steps"],r["source_url"]),(["番茄切塊。","下鍋炒熟。"],URL))
        self.assertIsNone(local_row({**LOCAL,"ingredients":["鮑魚|1|顆","魚翅|1|份","雞蛋|1|顆"]},PAGE))   # 網頁裡沒有：自己編的
        self.assertIsNone(local_row({"title":""},PAGE))
        self.assertIsNone(local_row({**LOCAL,"steps":["將菠菜清洗乾淨。","加入適量的水，蓋上鍋蓋小火煮十分鐘。"]},PAGE))   # 步驟是自己編的

    def test_omitted_allergen_is_still_blocked(self):
        # 小模型漏寫網頁裡的蝦米：忌口檢查照樣擋得到；存進食譜庫後（沒有原文）也一樣
        row=local_row(LOCAL,PAGE);tools=[{"id":1,"name":"炒鍋"}]
        foods=[{"id":1,"name":"雞蛋","expiry_date":TODAY+timedelta(days=1)}]
        self.assertEqual(len(catalog_recipes([row],DATA,foods,tools,[])),1)
        stored={k:v for k,v in row.items() if k!="safety_text"}
        for r in (row,stored):
            for limit in ({"kind":"allergen","name":"甲殼類"},{"kind":"avoid","name":"蝦米"}):
                self.assertEqual(catalog_recipes([r],DATA,foods,tools,[limit]),[],limit)

class Config(unittest.TestCase):
    def test_env(self):
        keys={"TAVILY_API_KEY":"t","GEMINI_API_KEY":"g"}
        for env in ({},{"WEB_RECIPES_ENABLED":"1","GEMINI_API_KEY":"g"},keys):   # 沒設定、缺金鑰、沒打開
            with patch.dict(os.environ,env,clear=True):self.assertIsNone(get_web_recipe_source())
        with patch.dict(os.environ,{"WEB_RECIPES_ENABLED":"1","GEMINI_MODEL":"gemini-3.5-flash-lite",**keys},clear=True):
            src=get_web_recipe_source()
            self.assertIsInstance(src,WebRecipeSource);self.assertEqual(src.model,"gemini-3.5-flash-lite");self.assertIsNone(src.local)
        qwen={"OLLAMA_BASE_URL":"http://127.0.0.1:11434","OLLAMA_MODEL":"qwen2.5:3b"}
        with patch.dict(os.environ,{"WEB_RECIPES_ENABLED":"1","TAVILY_API_KEY":"t",**qwen},clear=True):
            src=get_web_recipe_source()   # 只有本機 Qwen 也能整理網頁，逾時給久一點
            self.assertIsNone(src.gemini_key);self.assertEqual(src.local.timeout,web_recipes.LOCAL_TIMEOUT)

class CleanTitle(unittest.TestCase):
    def test_leftover_brackets(self):   # 實測 Qwen 回過「【麻婆豆腐}」，1 星的麻婆豆腐因此又出現
        for raw,want in (("【麻婆豆腐}","麻婆豆腐"),("【小美廚房】麻婆豆腐","麻婆豆腐"),("佛跳牆（簡易版）","佛跳牆（簡易版）"),("【】",None)):
            with self.subTest(raw): self.assertEqual(web_recipes.clean_title(raw),want)

if __name__=="__main__":
    unittest.main()
