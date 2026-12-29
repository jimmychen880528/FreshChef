"""LLMClient 介面與實作：Gemini（雲端，較聰明）、地端 Qwen（Ollama），以及「依序嘗試」的 FallbackLLMClient。

服務層只依賴 LLMClient 介面；實際連線的 client 由 get_llm_client() 依 .env 建立，再用 FastAPI Depends 注入。
有開 Gemini 時先用 Gemini，額度用完（429）、Google 忙碌（503）或逾時就改用 Qwen，並讓 Gemini 冷卻一段時間。
測試時換成假的 client，不需要真的開 Ollama 或連 Google。
"""
import json,os,re,socket,threading,time
from typing import Protocol
from urllib.error import HTTPError
from urllib.parse import quote,urlsplit
from urllib.request import Request,build_opener,ProxyHandler
from ..http import NoRedirect,strict_json
from ...kernel.observability import CURRENT,emit,utc_now

MAX_RESPONSE=1024*1024

class LLMError(Exception):
    """LLM 逾時、連不上、回傳格式錯誤時丟出；呼叫端應改用規則推薦。
    busy＝額度用完、服務忙碌或逾時（FallbackLLMClient 會讓這個模型冷卻一段時間）。"""
    def __init__(self,message,busy=False):
        super().__init__(message);self.busy=busy

class LLMClient(Protocol):
    name:str
    def chat_json(self,system:str,user:dict)->dict:
        """送出 system 與 user（會轉成 JSON 字串），回傳模型輸出的 JSON 物件；失敗丟 LLMError。"""
        ...

# 系統提示詞 → 回答的 JSON 結構。Ollama 照結構產生，小模型就不會把同一個欄位寫兩次（實測「X 可以做什麼」約三成因此被 strict_json 擋下）。
SCHEMAS:dict[str,dict]={}

# 系統提示詞 → 工作名稱（chat、rerank…），只用在紀錄裡；沒登記的記成 other。
TASKS:dict[str,str]={}

def logged(name:str,system:str,call):
    """每次呼叫模型記一行 {"event":"llm",...}：哪個模型、做什麼工作、成功或失敗、花多久。
    只記固定欄位，不記提示詞、使用者的話或模型的回答（observability 的規則）。"""
    started=time.monotonic();outcome="failed"
    try:
        out=call();outcome="ok"
        return out
    finally: llm_event(name,TASKS.get(system,"other"),outcome,round((time.monotonic()-started)*1000))

def llm_event(name:str,task:str,outcome:str,duration_ms:int=0):
    active=CURRENT.get()
    emit({"event":"llm","at":utc_now(),"request_id":active[1] if active else None,
          "model":name[:100],"task":task,"outcome":outcome,"duration_ms":duration_ms})

class OllamaLLMClient:
    """呼叫 Ollama 的 /api/chat，並用 format=json 要求模型只回 JSON。"""
    def __init__(self,base_url:str,model:str,timeout:float=20.0):
        u=urlsplit(base_url)
        # 只允許 http(s)，且不得夾帶帳密；避免設定錯誤把資料送到奇怪的地方。
        if u.scheme not in ("http","https") or not u.hostname or u.username or u.password:
            raise ValueError("OLLAMA_BASE_URL 格式錯誤")
        self.base_url=base_url.rstrip("/")
        self.model=model
        self.timeout=timeout
        self.name="ollama:"+model

    def chat_json(self,system:str,user:dict)->dict:
        return logged(self.name,system,lambda:self._chat_json(system,user))

    def _chat_json(self,system:str,user:dict)->dict:
        # keep_alive：模型留在顯示卡 30 分鐘；第一次載入（冷啟動）可能超過逾時，見 .env.example 的預熱說明。
        payload={"model":self.model,"stream":False,"format":SCHEMAS.get(system,"json"),"keep_alive":"30m",
                 "options":{"temperature":0.2},
                 "messages":[{"role":"system","content":system},
                             {"role":"user","content":json.dumps(user,ensure_ascii=False)}]}
        req=Request(self.base_url+"/api/chat",data=json.dumps(payload,ensure_ascii=False).encode("utf-8"),
                    headers={"Content-Type":"application/json","Accept":"application/json"},method="POST")
        try:
            # 不走環境代理、不跟隨轉址（與 ai_provider 相同的安全做法）。
            with build_opener(ProxyHandler({}),NoRedirect()).open(req,timeout=self.timeout) as resp:
                raw=resp.read(MAX_RESPONSE+1)
            if len(raw)>MAX_RESPONSE: raise LLMError("回應過大")
            content=strict_json(raw)["message"]["content"]
            parsed=strict_json(content)
        except LLMError: raise
        except (OSError,ValueError,TypeError,KeyError,RecursionError) as e:
            raise LLMError(f"Ollama 呼叫失敗：{type(e).__name__}") from e
        if not isinstance(parsed,dict): raise LLMError("模型輸出不是 JSON 物件")
        return parsed

GEMINI_URL="https://generativelanguage.googleapis.com/v1beta"
GEMINI_MODEL=re.compile(r"^[a-z0-9][a-z0-9.\-]{0,63}$")

class GeminiLLMClient:
    """呼叫 Gemini generateContent（systemInstruction＋JSON 模式），回傳模型輸出的 JSON 物件。"""
    def __init__(self,api_key:str,model:str,timeout:float=15.0):
        if not api_key or any(ord(c)<33 or ord(c)>126 for c in api_key): raise ValueError("GEMINI_API_KEY 格式錯誤")
        if not GEMINI_MODEL.match(model): raise ValueError("GEMINI_LLM_MODEL 格式錯誤")
        self.api_key=api_key
        self.model=model
        self.timeout=timeout
        self.name="gemini:"+model

    def chat_json(self,system:str,user:dict)->dict:
        return logged(self.name,system,lambda:self._chat_json(system,user))

    def _chat_json(self,system:str,user:dict)->dict:
        payload={"systemInstruction":{"parts":[{"text":system}]},
                 "contents":[{"role":"user","parts":[{"text":json.dumps(user,ensure_ascii=False)}]}],
                 "generationConfig":{"temperature":0.2,"responseMimeType":"application/json"}}
        req=Request(f"{GEMINI_URL}/models/{quote(self.model,safe='.-')}:generateContent",
                    data=json.dumps(payload,ensure_ascii=False).encode("utf-8"),method="POST",
                    headers={"Content-Type":"application/json","Accept":"application/json","x-goog-api-key":self.api_key})
        try:
            # 與 Ollama 相同：不走環境代理、不跟隨轉址；不記錄內容與金鑰。
            with build_opener(ProxyHandler({}),NoRedirect()).open(req,timeout=self.timeout) as resp:
                raw=resp.read(MAX_RESPONSE+1)
            if len(raw)>MAX_RESPONSE: raise LLMError("回應過大")
            parts=strict_json(raw)["candidates"][0]["content"]["parts"]
            parsed=strict_json("".join(p["text"] for p in parts if isinstance(p,dict) and isinstance(p.get("text"),str)))
        except LLMError: raise
        except HTTPError as e:
            raise LLMError(f"Gemini 呼叫失敗：HTTP {e.code}",busy=e.code in (429,503)) from e
        except (TimeoutError,socket.timeout) as e:
            raise LLMError("Gemini 逾時",busy=True) from e
        except (OSError,ValueError,TypeError,KeyError,IndexError,RecursionError) as e:
            raise LLMError(f"Gemini 呼叫失敗：{type(e).__name__}") from e
        if not isinstance(parsed,dict): raise LLMError("模型輸出不是 JSON 物件")
        return parsed

# 模型名稱 → 冷卻到的時間（time.monotonic）；跨請求共用，冷卻期間直接跳過，不必每次都先等它失敗。
_cooling={}
_cooling_lock=threading.Lock()
COOLDOWN_SECONDS=300

def is_cooling(name:str)->bool:
    with _cooling_lock: return _cooling.get(name,0)>time.monotonic()

def cool(name:str,seconds:float=COOLDOWN_SECONDS):
    with _cooling_lock: _cooling[name]=time.monotonic()+seconds

class FallbackLLMClient:
    """依序嘗試多個 LLM（例如 Gemini → Qwen），第一個成功的就用。
    name 一開始是第一個模型，呼叫成功後改成實際回答的模型（推薦記錄存這個名稱）。"""
    def __init__(self,clients:list,cooldown:float=COOLDOWN_SECONDS):
        self.clients=list(clients)
        self.cooldown=cooldown
        self.name=self.clients[0].name

    def chat_json(self,system:str,user:dict)->dict:
        last=None
        for i,c in enumerate(self.clients):
            if is_cooling(c.name) and i<len(self.clients)-1:   # 最後一個不跳過
                llm_event(c.name,TASKS.get(system,"other"),"skipped");continue
            try:
                out=c.chat_json(system,user)
            except LLMError as e:
                last=e
                if e.busy: cool(c.name,self.cooldown)
                continue
            self.name=c.name
            return out
        raise last or LLMError("沒有可用的 LLM")

def get_ollama_client(min_timeout:float=0)->LLMClient|None:
    """沒設定 OLLAMA_BASE_URL 或 OLLAMA_MODEL 時回 None。min_timeout：整理網頁這類要寫比較多字的工作，逾時至少給這麼久。"""
    base=os.getenv("OLLAMA_BASE_URL","").strip()
    model=os.getenv("OLLAMA_MODEL","").strip()
    if not base or not model: return None
    try:
        timeout=float(os.getenv("OLLAMA_TIMEOUT_SECONDS","20"))
        if not 1<=timeout<=120: raise ValueError
        return OllamaLLMClient(base,model,max(timeout,min_timeout))
    except ValueError:
        return None

# 實測（2026-12-18）：flash-lite 解析 0.8 秒、排序 4 秒都正確；gemini-3.8-flash 較聰明但常 503 或超過 60 秒。
DEFAULT_GEMINI_MODELS="gemini-3.5-flash-lite"

def get_gemini_clients()->list:
    """GEMINI_LLM_ENABLED=1 且有 GEMINI_API_KEY 時，依 GEMINI_LLM_MODEL（逗號分隔，最多 3 個，依序嘗試）建立；否則空清單。"""
    if os.getenv("GEMINI_LLM_ENABLED")!="1": return []
    key=os.getenv("GEMINI_API_KEY","").strip()
    if not key: return []
    models=[m.strip() for m in (os.getenv("GEMINI_LLM_MODEL","").strip() or DEFAULT_GEMINI_MODELS).split(",") if m.strip()][:3]
    try:
        timeout=float(os.getenv("GEMINI_LLM_TIMEOUT_SECONDS","15"))
        if not 1<=timeout<=120: raise ValueError
        return [GeminiLLMClient(key,m,timeout) for m in models]
    except ValueError:
        return []

def get_llm_client()->LLMClient|None:
    """依 .env 建立 LLM client：Gemini（有開時，可多個型號）在前、Qwen 在後；都沒設定時回 None（直接用規則推薦）。

    這裡是組裝層，可以讀環境變數；服務層不讀。
    """
    clients=[*get_gemini_clients(),*([q] if (q:=get_ollama_client()) is not None else [])]
    if not clients: return None
    return clients[0] if len(clients)==1 else FallbackLLMClient(clients)
