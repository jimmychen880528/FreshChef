"""D1 實測修正（Ollama qwen2.5:7b）：挑太少時由規則補齊、退回要記 log、days_left 說明、keep_alive。全部離線。"""
import json,threading,unittest
from datetime import date,timedelta
from http.server import BaseHTTPRequestHandler,HTTPServer
from pathlib import Path
from backend.integrations.llm.client import LLMError, OllamaLLMClient
from backend.recipes.application.rerank import choose, rule_reason, validate_picks, SYSTEM, RULE_MODEL
from backend.recipes.application.candidates import finish
from tests.test_llm_recommend import FakeLLM

ROOT=Path(__file__).resolve().parents[1]
TODAY=date(2026,12,16)
FOODS=[{"id":1,"name":"雞蛋","expiry_date":TODAY+timedelta(days=1)}]
DATA={"servings":2,"exclude_dislikes":True,"allow_missing":True,"prioritize_expiring":True,
      "low_oil_low_salt":False,"count":5,"difficulty":"all"}

def r(title,have,tool=False):
    return {"title":title,"difficulty":"easy","minutes":10,"steps":["煮"],"warnings":[],
            "required_kitchenware":["烤箱"] if tool else [],"tool_ids":[7] if tool else [],
            "ingredients":[{"ingredient_id":1 if have else None,"name":"雞蛋","available":have}]}

class TooFewPicks(unittest.TestCase):
    def setUp(self):
        # 使用者沒有烤箱：a～d 全齊（第 1 組）、e 缺廚具（第 2 組）、f 缺料（第 3 組）
        valid=[r("f",False),r("e",True,True),*(r(t,True) for t in "abcd")]
        self.cands=finish(valid,{**DATA,"count":12},FOODS,set(),TODAY)
        self.titles=[c["title"] for c in self.cands]

    def test_three_of_five_are_filled_by_rules_in_group_order(self):
        llm=FakeLLM({"picks":[{"index":self.titles.index(t),"reason":"LLM 理由"} for t in "cba"]})
        out,model=choose(llm,self.cands,FOODS,TODAY,DATA,5)
        self.assertEqual([x["title"] for x in out],["c","b","a","d","e"])   # 前 3 道 LLM 順序，後 2 道規則順序
        self.assertEqual([x["reason"] for x in out],[rule_reason(x,{1:1}) for x in out])   # 理由一律由程式產生
        self.assertEqual(model,"fake")
        self.assertEqual([x["group"] for x in out],sorted(x["group"] for x in out))   # 仍符合四組

    def test_count_rules(self):
        ok=lambda n:validate_picks({"picks":[{"index":i,"reason":"x"} for i in range(n)]},6,5)
        self.assertEqual(len(ok(1)),1);self.assertEqual(len(ok(5)),5)
        for bad in ({"picks":[]},{"picks":[{"index":9}]},{"picks":[{"index":9},{"index":6}]}):   # 一個有效的都沒有
            with self.subTest(bad=bad),self.assertRaises(ValueError):validate_picks(bad,6,5)
        idx=lambda raw,n,count:[p.index for p in validate_picks(raw,n,count)]
        # 實測：候選少時 Qwen 常回不存在或重複的編號 → 略過它們、保留有效的；挑太多只取前 count 道
        self.assertEqual(idx({"picks":[{"index":0},{"index":0}]},6,5),[0])
        self.assertEqual(idx({"picks":[{"index":5},{"index":1},{"index":2},{"index":1},{"index":0}]},2,3),[1,0])
        self.assertEqual(idx({"picks":[{"index":i} for i in range(3)]},6,2),[0,1])

    def test_few_candidates_with_bad_indices_still_use_llm(self):
        cands=self.cands[:2]
        out,model=choose(FakeLLM({"picks":[{"index":3},{"index":1},{"index":7}]}),cands,FOODS,TODAY,DATA,3)
        self.assertEqual(model,"fake");self.assertEqual([x["title"] for x in out],[cands[1]["title"],cands[0]["title"]])

    def test_fallback_is_logged_without_candidate_data(self):
        with self.assertLogs("backend.recipes.application.rerank","WARNING") as logs:
            out,model=choose(FakeLLM({"picks":[{"index":99,"reason":"x"}]}),self.cands,FOODS,TODAY,DATA,5)
        self.assertEqual(model,RULE_MODEL);self.assertEqual(len(out),5)
        self.assertEqual(len(logs.output),1)
        self.assertIn("LLM 退回規則推薦：ValueError 挑了不存在的候選",logs.output[0])
        self.assertNotIn("雞蛋",logs.output[0])
        with self.assertLogs("backend.recipes.application.rerank","WARNING") as logs:
            choose(FakeLLM(LLMError("Ollama 呼叫失敗：TimeoutError")),self.cands,FOODS,TODAY,DATA,5)
        self.assertIn("LLMError",logs.output[0])

class LlmCannotDropBetterGroups(unittest.TestCase):
    """實測：Qwen 沒挑唯一食材齊全的「蒸蛋」，它就整道消失。LLM 只給偏好順序，不決定誰入選。"""
    def test_group1_dish_stays_first_even_if_llm_skips_it(self):
        # 第 1 組只有「蒸蛋」，其餘 5 道都是第 3 組（缺料）
        valid=[*(r(f"缺{n}",False) for n in range(1,6)),r("蒸蛋",True)]
        cands=finish(valid,{**DATA,"count":12},FOODS,set(),TODAY)
        titles=[c["title"] for c in cands]
        self.assertEqual(titles[0],"蒸蛋")
        llm=FakeLLM({"picks":[{"index":titles.index(t),"reason":"LLM 理由"} for t in ("缺4","缺2","缺5")]})
        out,_=choose(llm,cands,FOODS,TODAY,DATA,5)
        self.assertEqual([x["title"] for x in out],["蒸蛋","缺4","缺2","缺5","缺1"])
        self.assertEqual([x["reason"] for x in out],[rule_reason(x,{1:1}) for x in out])

    def test_llm_filling_count_with_worse_groups_cannot_drop_group1(self):
        # 實測情境：Qwen 挑滿 5 道，全是缺料的菜。蒸蛋仍要第 1，LLM 只影響第 3 組內挑哪幾道與順序。
        valid=[*(r(f"缺{n}",False) for n in range(1,7)),r("蒸蛋",True)]
        cands=finish(valid,{**DATA,"count":12},FOODS,set(),TODAY)
        titles=[c["title"] for c in cands]
        order=("缺6","缺3","缺5","缺1","缺2")
        out,_=choose(FakeLLM({"picks":[{"index":titles.index(t),"reason":"LLM 理由"} for t in order]}),cands,FOODS,TODAY,DATA,5)
        self.assertEqual([x["title"] for x in out],["蒸蛋","缺6","缺3","缺5","缺1"])
        self.assertEqual(out[0]["reason"],rule_reason(out[0],{1:1}))

class Prompt(unittest.TestCase):
    def test_days_left_meaning_is_explained(self):
        for words in ("days_left","0","今天到期","1","明天","負數","已過期"):
            self.assertIn(words,SYSTEM)

class Handler(BaseHTTPRequestHandler):
    def log_message(self,*a):pass
    def do_POST(self):
        self.server.body=json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        content=json.dumps({"message":{"content":'{"ok":true}'}}).encode()
        self.send_response(200);self.send_header("Content-Length",str(len(content)));self.end_headers();self.wfile.write(content)

class KeepAlive(unittest.TestCase):
    def test_payload_keeps_model_loaded(self):
        server=HTTPServer(("127.0.0.1",0),Handler)
        threading.Thread(target=server.serve_forever,daemon=True).start()
        self.addCleanup(lambda:(server.shutdown(),server.server_close()))
        OllamaLLMClient(f"http://127.0.0.1:{server.server_port}","qwen2.5:7b",timeout=5).chat_json("s",{})
        self.assertEqual(server.body["keep_alive"],"30m")

    def test_warmup_is_documented(self):
        for path in (".env.example","docs/api_extensions.md"):
            with self.subTest(path=path):
                text=(ROOT/path).read_text(encoding="utf-8")
                self.assertIn("ollama run qwen2.5:7b",text);self.assertIn("第一次",text)

if __name__=="__main__":
    unittest.main()
