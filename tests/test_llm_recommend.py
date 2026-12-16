"""「程式先挑、LLM 再排」、Ollama client、TheMealDB 來源與翻譯：全部離線測試（假 client／本機假伺服器）。"""
import json,os,threading,unittest
from datetime import date,timedelta
from http.server import BaseHTTPRequestHandler,HTTPServer
from unittest.mock import patch
from backend.clock import FixedClock
from backend.llm_client import LLMError,OllamaLLMClient,get_llm_client
from backend.llm_rerank import choose,rule_reason,validate_picks,build_context,RULE_MODEL
from backend.recipe_sources import (MealDbRecipeSource,meal_to_row,parse_measure,guess_tools,allergens,
                                    get_recipe_source,NOTE)
from backend.recipe_translate import translate,FAILED_NOTE
from backend.recipe_rules import catalog_recipes,rank_group

TODAY=date(2026,12,16)
FOODS=[{"id":1,"name":"板豆腐","expiry_date":TODAY+timedelta(days=1)},
       {"id":2,"name":"雞蛋","expiry_date":TODAY+timedelta(days=6)}]
DATA={"servings":2,"exclude_dislikes":True,"allow_missing":True,"prioritize_expiring":True,
      "low_oil_low_salt":False,"count":2,"difficulty":"all"}

def recipe(title,ids_names):
    r={"title":title,"difficulty":"easy","minutes":10,"steps":["煮"],"warnings":[],"tool_ids":[],
       "ingredients":[{"ingredient_id":i,"name":n,"available":i is not None or n=="鹽"} for i,n in ids_names]}
    return {**r,"group":rank_group(r,None)}   # 與 recipes.finish 相同：候選都標好四組組別

CANDS=[recipe("麻婆豆腐",[(1,"板豆腐"),(None,"鹽")]),recipe("炒蛋",[(2,"雞蛋")]),recipe("蛋花湯",[(2,"雞蛋"),(None,"青蔥")])]

class FakeLLM:
    name="fake"
    def __init__(self,reply):self.reply=reply;self.calls=[]
    def chat_json(self,system,user):
        self.calls.append(user)
        if isinstance(self.reply,Exception):raise self.reply
        return self.reply

class Choose(unittest.TestCase):
    def test_llm_order_and_reason_are_used(self):
        llm=FakeLLM({"picks":[{"index":1,"reason":"簡單快速"},{"index":0,"reason":"用掉明天到期的板豆腐"}]})
        out,model=choose(llm,CANDS,FOODS,TODAY,DATA,2)
        self.assertEqual([r["title"] for r in out],["炒蛋","麻婆豆腐"])   # 同一組內照 LLM 的順序
        self.assertEqual(out[0]["reason"],"簡單快速");self.assertEqual(model,"fake")
        sent=llm.calls[0]   # 只送必要資料：剩餘天數、候選編號
        self.assertEqual(sent["inventory"][0],{"name":"板豆腐","days_left":1})
        self.assertEqual([c["index"] for c in sent["candidates"]],[0,1,2])

    def test_bad_llm_answers_fall_back_to_score_order(self):
        bad=[{"picks":[{"index":7,"reason":"x"},{"index":0,"reason":"y"}]},       # 不存在的候選
             {"picks":[{"index":0,"reason":"x"},{"index":0,"reason":"y"}]},       # 重複
             {"picks":[{"index":0,"reason":"x"}]},                                # 數量不對
             {"picks":[{"index":0,"reason":""},{"index":1,"reason":"y"}]},        # 空理由
             {"recipes":[{"title":"自己編的菜"}]},                                  # 自己編食譜
             LLMError("timeout")]
        for reply in bad:
            with self.subTest(reply=reply):
                out,model=choose(FakeLLM(reply),CANDS,FOODS,TODAY,DATA,2)
                self.assertEqual([r["title"] for r in out],["麻婆豆腐","炒蛋"])
                self.assertEqual(model,RULE_MODEL)
                self.assertEqual(out[0]["reason"],"用掉明天到期的板豆腐")

    def test_no_llm_configured(self):
        out,model=choose(None,CANDS,FOODS,TODAY,DATA,5)
        self.assertEqual(len(out),3);self.assertEqual(model,RULE_MODEL)

    def test_rule_reason(self):
        left={1:1,2:6}
        self.assertEqual(rule_reason(CANDS[0],left),"用掉明天到期的板豆腐")
        self.assertEqual(rule_reason(CANDS[1],left),"食材都齊全")
        self.assertEqual(rule_reason(CANDS[2],left),"還缺：青蔥")

    def test_fixed_clock(self):
        self.assertEqual(FixedClock(TODAY).today(),TODAY)

class Handler(BaseHTTPRequestHandler):
    def log_message(self,*a):pass
    def do_POST(self):
        body=json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.server.seen.append((self.path,body))
        content=json.dumps({"message":{"role":"assistant","content":self.server.reply},"done":True}).encode()
        self.send_response(200);self.send_header("Content-Type","application/json")
        self.send_header("Content-Length",str(len(content)));self.end_headers();self.wfile.write(content)

class Ollama(unittest.TestCase):
    def setUp(self):
        self.server=HTTPServer(("127.0.0.1",0),Handler);self.server.seen=[];self.server.reply='{"ok":true}'
        t=threading.Thread(target=self.server.serve_forever,daemon=True);t.start()
        self.addCleanup(lambda:(self.server.shutdown(),self.server.server_close()))
        self.base=f"http://127.0.0.1:{self.server.server_port}"

    def test_chat_json_calls_api_chat_with_json_format(self):
        c=OllamaLLMClient(self.base,"qwen2.5:7b",timeout=5)
        self.assertEqual(c.chat_json("系統",{"x":"中文"}),{"ok":True})
        path,body=self.server.seen[0]
        self.assertEqual(path,"/api/chat")
        self.assertEqual((body["model"],body["format"],body["stream"]),("qwen2.5:7b","json",False))
        self.assertEqual(json.loads(body["messages"][1]["content"]),{"x":"中文"})

    def test_bad_output_raises_llm_error(self):
        c=OllamaLLMClient(self.base,"qwen2.5:7b",timeout=5)
        for reply in ("不是 JSON","[1,2]"):
            self.server.reply=reply
            with self.assertRaises(LLMError):c.chat_json("s",{})

    def test_unreachable_raises_llm_error(self):
        with self.assertRaises(LLMError):
            OllamaLLMClient("http://127.0.0.1:9","m",timeout=1).chat_json("s",{})

    def test_config_from_env(self):
        with patch.dict(os.environ,{},clear=True):self.assertIsNone(get_llm_client())
        with patch.dict(os.environ,{"OLLAMA_BASE_URL":self.base,"OLLAMA_MODEL":"qwen2.5:3b"},clear=True):
            self.assertEqual(get_llm_client().name,"ollama:qwen2.5:3b")
        with patch.dict(os.environ,{"OLLAMA_BASE_URL":"ftp://x","OLLAMA_MODEL":"m"},clear=True):
            self.assertIsNone(get_llm_client())

# 依 TheMealDB lookup.php?i=52772 的真實欄位格式縮減而成
MEAL={"idMeal":"52772","strMeal":"Teriyaki Chicken Casserole","strArea":"Japanese",
      "strInstructions":"Preheat oven to 350° F.\r\nCombine soy sauce and garlic in a small saucepan.\r\n\r\nBake 35 minutes.",
      "strIngredient1":"soy sauce","strMeasure1":"3/4 cup","strIngredient2":"chicken breasts","strMeasure2":"2",
      "strIngredient3":"brown rice","strMeasure3":"3 cups","strIngredient4":"","strMeasure4":""}

class MealDb(unittest.TestCase):
    def test_meal_to_row(self):
        row=meal_to_row(MEAL)
        self.assertEqual([i["name"] for i in row["ingredients"]],["醬油","雞胸肉","brown rice"])
        self.assertEqual(row["ingredients"][0],{"name":"醬油","quantity":0.75,"unit":"杯"})
        self.assertEqual(len(row["steps"]),3);self.assertEqual(row["difficulty"],"easy")
        self.assertEqual(row["required_kitchenware"],["烤箱","湯鍋"]);self.assertEqual(row["cuisine_tag"],"日式")
        self.assertIn("過敏原:大豆",row["tags"]);self.assertIn("過敏原:含麩質穀物",row["tags"])  # soy sauce
        self.assertTrue(row["needs_translation"]);self.assertIsNone(row["minutes"])

    def test_helpers(self):
        self.assertEqual(parse_measure("1 1/2 cups"),(1.5,"杯"));self.assertEqual(parse_measure("½ tsp"),(0.5,"小匙"))
        self.assertEqual(parse_measure("to taste"),(1,"適量"));self.assertEqual(parse_measure("2"),(2.0,"份"))
        self.assertEqual(guess_tools("Mash the potato"),[])   # potato 不等於 pot
        self.assertIn("花生",allergens(["Peanut Butter"]))
        self.assertNotIn("牛奶羊奶",allergens(["Coconut Milk"]))

    def test_row_goes_through_same_checks(self):
        row=meal_to_row(MEAL)
        tools=[{"id":1,"name":"烤箱"},{"id":2,"name":"湯鍋"}]
        foods=[{"id":9,"name":"雞胸肉","expiry_date":TODAY}]
        out=catalog_recipes([row],DATA,foods,tools,[])
        self.assertEqual(len(out),1);self.assertEqual(out[0]["source"],"themealdb")
        self.assertIn(NOTE,out[0]["warnings"])
        # 對大豆過敏：醬油（soy sauce）被擋掉
        self.assertEqual(catalog_recipes([row],DATA,foods,tools,[{"kind":"allergen","name":"大豆"}]),[])

    def test_search_with_fake_http(self):
        calls=[]
        def fetch(path):
            calls.append(path)
            if path.startswith("/filter.php"):return {"meals":[{"idMeal":"52772"}]}
            return {"meals":[MEAL]}
        rows=MealDbRecipeSource(fetch_json=fetch).search(["板豆腐","雞胸肉","不認得的菜"])
        self.assertEqual([r["title"] for r in rows],["Teriyaki Chicken Casserole"])
        self.assertIn("/filter.php?i=tofu",calls);self.assertIn("/lookup.php?i=52772",calls)

    def test_search_failure_returns_empty(self):
        def boom(path):raise OSError("timeout")
        self.assertEqual(MealDbRecipeSource(fetch_json=boom).search(["雞蛋"]),[])
        self.assertEqual(MealDbRecipeSource(fetch_json=lambda p:{"meals":None}).search(["雞蛋"]),[])

    def test_config_from_env(self):
        with patch.dict(os.environ,{},clear=True):self.assertIsNone(get_recipe_source())
        with patch.dict(os.environ,{"MEALDB_ENABLED":"1"},clear=True):self.assertIsNotNone(get_recipe_source())

class Translate(unittest.TestCase):
    R={"title":"Ma Po Tofu","steps":["Cut tofu.","Fry."],"warnings":[NOTE]}
    def test_ok(self):
        out=translate(FakeLLM({"title":"麻婆豆腐","steps":["豆腐切塊。","下鍋炒。"]}),self.R)
        self.assertEqual((out["title"],out["steps"],out["original_title"]),("麻婆豆腐",["豆腐切塊。","下鍋炒。"],"Ma Po Tofu"))
    def test_failures_keep_english(self):
        for llm in (None,FakeLLM(LLMError("x")),FakeLLM({"title":"麻婆豆腐","steps":["只有一步"]})):
            out=translate(llm,self.R)
            self.assertEqual(out["title"],"Ma Po Tofu");self.assertEqual(out["warnings"][-1],FAILED_NOTE)
