"""先用 Gemini、額度不夠或出錯再用 Qwen：GeminiLLMClient（本機假伺服器）與 FallbackLLMClient（假 client），全部離線。"""
import json,os,threading,time,unittest
from http.server import BaseHTTPRequestHandler,HTTPServer
from unittest.mock import patch
from backend.integrations.llm import client as llm_client
from backend.integrations.llm.client import LLMError, GeminiLLMClient, FallbackLLMClient, OllamaLLMClient, get_llm_client

class Handler(BaseHTTPRequestHandler):
    def log_message(self,*a):pass
    def do_POST(self):
        body=json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.server.seen.append((self.path,{k.lower():v for k,v in self.headers.items()},body))
        status,text=self.server.reply
        if status==200:
            content=json.dumps({"candidates":[{"content":{"parts":[{"text":text}]}}]}).encode()
        else:
            content=json.dumps({"error":{"code":status,"status":"RESOURCE_EXHAUSTED"}}).encode()
        self.send_response(status);self.send_header("Content-Type","application/json")
        self.send_header("Content-Length",str(len(content)));self.end_headers();self.wfile.write(content)

class Gemini(unittest.TestCase):
    def setUp(self):
        self.server=HTTPServer(("127.0.0.1",0),Handler);self.server.seen=[];self.server.reply=(200,'{"ok":true}')
        t=threading.Thread(target=self.server.serve_forever,daemon=True);t.start()
        self.addCleanup(lambda:(self.server.shutdown(),self.server.server_close()))
        patcher=patch.object(llm_client,"GEMINI_URL",f"http://127.0.0.1:{self.server.server_port}/v1beta")
        patcher.start();self.addCleanup(patcher.stop)

    def test_chat_json_uses_system_instruction_and_json_mode(self):
        c=GeminiLLMClient("g-key","gemini-3.8-flash",timeout=5)
        self.assertEqual(c.chat_json("系統",{"x":"中文"}),{"ok":True});self.assertEqual(c.name,"gemini:gemini-3.8-flash")
        path,headers,body=self.server.seen[0]
        self.assertEqual(path,"/v1beta/models/gemini-3.8-flash:generateContent")
        self.assertEqual(headers["x-goog-api-key"],"g-key")
        self.assertEqual(body["systemInstruction"],{"parts":[{"text":"系統"}]})
        self.assertEqual(json.loads(body["contents"][0]["parts"][0]["text"]),{"x":"中文"})
        self.assertEqual(body["generationConfig"]["responseMimeType"],"application/json")

    def test_quota_and_busy_are_marked(self):
        c=GeminiLLMClient("g","gemini-3.8-flash",timeout=5)
        for status,busy in ((429,True),(503,True),(400,False)):
            self.server.reply=(status,"")
            with self.assertRaises(LLMError) as ctx:c.chat_json("s",{})
            self.assertEqual(ctx.exception.busy,busy,status)
        self.server.reply=(200,"不是 JSON")
        with self.assertRaises(LLMError) as ctx:c.chat_json("s",{})
        self.assertFalse(ctx.exception.busy)

    def test_bad_config(self):
        with self.assertRaises(ValueError):GeminiLLMClient("","m")
        with self.assertRaises(ValueError):GeminiLLMClient("k","../evil")

class Fake:
    def __init__(self,name,reply):self.name=name;self.reply=reply;self.calls=0
    def chat_json(self,system,user):
        self.calls+=1
        if isinstance(self.reply,Exception):raise self.reply
        return self.reply

class Fallback(unittest.TestCase):
    def setUp(self):llm_client._cooling.clear();self.addCleanup(llm_client._cooling.clear)

    def test_first_success_wins_and_name_is_who_answered(self):
        smart,cheap=Fake("gemini:x",{"a":1}),Fake("ollama:q",{"a":2})
        c=FallbackLLMClient([smart,cheap])
        self.assertEqual(c.chat_json("s",{}),{"a":1});self.assertEqual((c.name,cheap.calls),("gemini:x",0))

    def test_quota_falls_back_and_cools_down(self):
        smart,cheap=Fake("gemini:x",LLMError("429",busy=True)),Fake("ollama:q",{"a":2})
        c=FallbackLLMClient([smart,cheap],cooldown=60)
        self.assertEqual(c.chat_json("s",{}),{"a":2});self.assertEqual(c.name,"ollama:q")
        # 冷卻期間（跨請求，新的 client 也一樣）直接用 Qwen，不再先等 Gemini 失敗
        FallbackLLMClient([smart,cheap],cooldown=60).chat_json("s",{})
        self.assertEqual((smart.calls,cheap.calls),(1,2))
        real=time.monotonic
        with patch.object(llm_client.time,"monotonic",lambda:real()+61):
            FallbackLLMClient([smart,cheap]).chat_json("s",{})
        self.assertEqual(smart.calls,2)   # 冷卻結束再試 Gemini

    def test_bad_answer_falls_back_without_cooldown(self):
        smart,cheap=Fake("gemini:x",LLMError("壞 JSON")),Fake("ollama:q",{"a":2})
        FallbackLLMClient([smart,cheap]).chat_json("s",{});FallbackLLMClient([smart,cheap]).chat_json("s",{})
        self.assertEqual(smart.calls,2)

    def test_all_fail_raises_and_last_is_never_skipped(self):
        smart,cheap=Fake("gemini:x",LLMError("429",busy=True)),Fake("ollama:q",LLMError("timeout",busy=True))
        for _ in range(2):
            with self.assertRaises(LLMError):FallbackLLMClient([smart,cheap]).chat_json("s",{})
        self.assertEqual((smart.calls,cheap.calls),(1,2))

class Config(unittest.TestCase):
    OLLAMA={"OLLAMA_BASE_URL":"http://127.0.0.1:11434","OLLAMA_MODEL":"qwen2.5:3b"}
    def test_env(self):
        with patch.dict(os.environ,self.OLLAMA,clear=True):
            self.assertIsInstance(get_llm_client(),OllamaLLMClient)   # 沒開 Gemini：照舊只用 Qwen
        with patch.dict(os.environ,{**self.OLLAMA,"GEMINI_LLM_ENABLED":"1"},clear=True):
            self.assertIsInstance(get_llm_client(),OllamaLLMClient)   # 沒金鑰
        with patch.dict(os.environ,{**self.OLLAMA,"GEMINI_LLM_ENABLED":"1","GEMINI_API_KEY":"k"},clear=True):
            c=get_llm_client()
            self.assertIsInstance(c,FallbackLLMClient)
            self.assertEqual([x.name for x in c.clients],["gemini:gemini-3.5-flash-lite","ollama:qwen2.5:3b"])
        with patch.dict(os.environ,{**self.OLLAMA,"GEMINI_LLM_ENABLED":"1","GEMINI_API_KEY":"k",
                                    "GEMINI_LLM_MODEL":"gemini-3.8-flash, gemini-3.5-flash-lite"},clear=True):
            self.assertEqual([x.name for x in get_llm_client().clients],
                             ["gemini:gemini-3.8-flash","gemini:gemini-3.5-flash-lite","ollama:qwen2.5:3b"])
        with patch.dict(os.environ,{**self.OLLAMA,"GEMINI_LLM_ENABLED":"1","GEMINI_API_KEY":"k","GEMINI_LLM_MODEL":"../x"},clear=True):
            self.assertIsInstance(get_llm_client(),OllamaLLMClient)   # 型號格式錯誤：不用 Gemini
        with patch.dict(os.environ,{"GEMINI_LLM_ENABLED":"1","GEMINI_API_KEY":"k"},clear=True):
            self.assertEqual(get_llm_client().name,"gemini:gemini-3.5-flash-lite")   # 只有 Gemini
        with patch.dict(os.environ,{},clear=True):self.assertIsNone(get_llm_client())


class Log(unittest.TestCase):
    """每次呼叫模型記一行：哪個模型、哪種工作、成功／失敗／跳過；不記使用者的話。"""
    def test_each_call_is_logged_without_content(self):
        class Real(OllamaLLMClient):
            def __init__(self,name,fail=False):self.name=name;self.fail=fail
            def _chat_json(self,system,user):
                if self.fail:raise LLMError("busy",busy=True)
                return {"ok":True}
        llm_client.TASKS["s-log"]="chat"
        llm_client._cooling.clear()
        with self.assertLogs("freshchef.events","INFO") as seen:
            out=FallbackLLMClient([Real("gemini:g",fail=True),Real("ollama:q")]).chat_json("s-log",{"message":"秘密的話"})
            FallbackLLMClient([Real("gemini:g"),Real("ollama:q")]).chat_json("s-log",{})   # Gemini 冷卻中：跳過
        self.assertEqual(out,{"ok":True})
        rows=[json.loads(r.getMessage()) for r in seen.records]
        self.assertEqual([(r["event"],r["model"],r["task"],r["outcome"]) for r in rows],
                         [("llm","gemini:g","chat","failed"),("llm","ollama:q","chat","ok"),
                          ("llm","gemini:g","chat","skipped"),("llm","ollama:q","chat","ok")])
        self.assertNotIn("秘密","".join(r.getMessage() for r in seen.records))
        llm_client._cooling.clear()

if __name__=="__main__":
    unittest.main()
