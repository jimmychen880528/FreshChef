"""網路食譜（Tavily 搜尋 + Gemini 整理）：全部離線測試（假的 post_json），不需要金鑰也不連網。"""
import json,os,unittest
from urllib.error import HTTPError
from datetime import date,timedelta
from unittest.mock import patch
from backend import web_recipes
from backend.web_recipes import (WebRecipeSource,get_web_recipe_source,to_row,json_object,allergen_tags,pages_from,
                                 SOURCE,NOTE,TAVILY_URL,PAGE_CHARS)
from backend.recipe_sources import CombinedRecipeSource,get_recipe_source,is_external
from backend.recipe_rules import catalog_recipes

TODAY=date(2026,12,18)
DATA={"servings":2,"exclude_dislikes":True,"allow_missing":True,"prioritize_expiring":True,
      "low_oil_low_salt":False,"count":3,"difficulty":"all"}
URL="https://icook.tw/recipes/123"
URLS={URL}
RECIPE={"title":"番茄炒蛋","source_url":URL,"minutes":15,"difficulty":"easy","cuisine":"台式",
        "ingredients":[{"name":"雞蛋","quantity":3,"unit":"顆"},{"name":"牛番茄","quantity":2,"unit":"顆"},{"name":"鹽","quantity":"少許","unit":""}],
        "steps":["番茄切塊。","蛋打散炒到半熟。","加入番茄拌炒。"],"kitchenware":["炒鍋","果汁機"]}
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
        self.assertEqual(r["required_kitchenware"],["炒鍋"])   # 不在固定 8 項的廚具丟掉
        self.assertIn({"name":"鹽","quantity":1,"unit":"適量"},r["ingredients"])   # 數量不是數字 → 適量
        self.assertEqual(to_row({**RECIPE,"ingredients":[{"name":"鹽","quantity":1,"unit":"少許"}]},URLS)["ingredients"],
                         [{"name":"鹽","quantity":1,"unit":"適量"}])
        self.assertIn("過敏原:蛋",r["tags"]);self.assertFalse(r["needs_translation"]);self.assertTrue(is_external(r))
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
        r=to_row({**RECIPE,"minutes":True,"difficulty":"超難","cuisine":"火星菜"},URLS)
        self.assertEqual((r["minutes"],r["difficulty"],r["cuisine_tag"]),(None,"easy","台式"))
        self.assertIn("料理方式:炸",to_row({**RECIPE,"steps":["下鍋油炸到金黃。"]},URLS)["tags"])
        self.assertNotIn("料理方式:炸",to_row({**RECIPE,"steps":["拌入炸醬。"]},URLS)["tags"])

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

    def test_search_names_for_chat(self):
        src,fake=source()
        self.assertEqual(len(src.search_names(["tomato egg stir fry"])),1)
        self.assertEqual(fake.calls[0][2]["query"],"tomato egg stir fry 食譜 做法")
        self.assertEqual(src.search_names([]),[])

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

class Config(unittest.TestCase):
    def test_env(self):
        keys={"TAVILY_API_KEY":"t","GEMINI_API_KEY":"g"}
        with patch.dict(os.environ,{},clear=True):
            self.assertIsNone(get_web_recipe_source());self.assertIsNone(get_recipe_source())
        with patch.dict(os.environ,{"WEB_RECIPES_ENABLED":"1","GEMINI_API_KEY":"g"},clear=True):
            self.assertIsNone(get_web_recipe_source())   # 缺 Tavily 金鑰
        with patch.dict(os.environ,keys,clear=True):
            self.assertIsNone(get_web_recipe_source())   # 沒開
        with patch.dict(os.environ,{"WEB_RECIPES_ENABLED":"1","GEMINI_MODEL":"gemini-3.5-flash-lite",**keys},clear=True):
            src=get_recipe_source()
            self.assertIsInstance(src,WebRecipeSource);self.assertEqual(src.model,"gemini-3.5-flash-lite")
        with patch.dict(os.environ,{"WEB_RECIPES_ENABLED":"1","MEALDB_ENABLED":"1",**keys},clear=True):
            self.assertIsInstance(get_recipe_source(),CombinedRecipeSource)

    def test_combined_joins_sources(self):
        class Stub:
            def __init__(self,rows):self.rows=rows
            def search(self,names):return self.rows
            def search_names(self,words):return self.rows[:1]
        both=CombinedRecipeSource([Stub([{"title":"a"}]),Stub([{"title":"b"},{"title":"c"}])])
        self.assertEqual([r["title"] for r in both.search(["雞蛋"])],["a","b","c"])
        self.assertEqual([r["title"] for r in both.search_names(["x"])],["a","b"])
        self.assertFalse(is_external({"source":"recipe-catalog"}))

if __name__=="__main__":
    unittest.main()
