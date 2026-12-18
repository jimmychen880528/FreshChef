"""選配 OpenAI-compatible Chat Completions；停用時不外送，無假資料退路。"""
import os,json,base64
from urllib.parse import urlsplit
from urllib.request import Request,build_opener,HTTPRedirectHandler,ProxyHandler
from .errors import fail,APIError
from .observability import observe_service

MAX_RESPONSE=2*1024*1024
class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):
        return None

def unavailable():
    fail(503,'SERVICE_UNAVAILABLE','AI 服務尚未設定或暫時無法使用')

def bounded_int(name,default,lo,hi):
    try:
        value=int(os.getenv(name,str(default)))
        if not lo<=value<=hi:raise ValueError
        return value
    except ValueError:unavailable()

def model_config(vision=False):
    model=os.getenv('AI_VISION_MODEL' if vision else 'AI_TEXT_MODEL','').strip()
    base=os.getenv('AI_BASE_URL','').strip().rstrip('/')
    key=os.getenv('AI_API_KEY','').strip()
    if os.getenv('AI_ENABLED')!='1' or not model or len(model)>100 or not base:
        unavailable()
    if any(c.isspace() for c in base) or any(c in base for c in ('\\','\x00')) or any(ord(c)<32 or ord(c)>126 for c in key):
        unavailable()
    try:
        u=urlsplit(base)
        if u.scheme!='https' and not (u.scheme=='http' and u.hostname in ('localhost','127.0.0.1','::1')):
            unavailable()
        if not u.hostname or u.username or u.password or u.query or u.fragment or (u.port is not None and not 1<=u.port<=65535):
            unavailable()
        if u.path.endswith('/chat/completions'):unavailable()
    except ValueError:unavailable()
    return base,model,key

def configured(vision=False):
    """AI 是否已啟用且設定完整（不外送）；停用或缺少設定時為 False。"""
    try: model_config(vision)
    except APIError: return False
    return True

def request_settings():
    timeout=bounded_int('AI_TIMEOUT_SECONDS',30,1,120)
    tokens=bounded_int('AI_MAX_OUTPUT_TOKENS',4096,128,32768)
    token_field=os.getenv('AI_TOKEN_LIMIT_FIELD','max_tokens')
    json_mode=os.getenv('AI_JSON_MODE','0')
    if token_field not in ('max_tokens','max_completion_tokens') or json_mode not in ('0','1'):
        unavailable()
    return timeout,tokens,token_field,json_mode=='1'

def strict_json(value):
    def pairs(items):
        out={}
        for k,v in items:
            if k in out:raise ValueError('duplicate JSON key')
            out[k]=v
        return out
    def constant(_):raise ValueError('invalid JSON constant')
    return json.loads(value,object_pairs_hook=pairs,parse_constant=constant)

def generate(system,data,image=None):
    with observe_service("ai_vision" if image is not None else "ai_text"):
        return _generate(system,data,image)

def _generate(system,data,image=None):
    base,model,key=model_config(image is not None)
    timeout,tokens,token_field,json_mode=request_settings()
    user=json.dumps(data,ensure_ascii=False,allow_nan=False)
    if image:
        mime,raw=image
        user=[{'type':'text','text':user},{'type':'image_url','image_url':{'url':'data:'+mime+';base64,'+base64.b64encode(raw).decode('ascii')}}]
    payload={'model':model,token_field:tokens,'messages':[{'role':'system','content':system},{'role':'user','content':user}]}
    if json_mode:payload['response_format']={'type':'json_object'}
    headers={'Content-Type':'application/json','Accept':'application/json'}
    if key:headers['Authorization']='Bearer '+key
    try:
        req=Request(base+'/chat/completions',data=json.dumps(payload,ensure_ascii=False,allow_nan=False).encode('utf-8'),headers=headers,method='POST')
        # 不沿用環境代理、不接受轉址、不自動重試；避免重送照片、額外費用或憑證外洩。
        with build_opener(ProxyHandler({}),NoRedirect()).open(req,timeout=timeout) as response:
            raw=response.read(MAX_RESPONSE+1)
        if len(raw)>MAX_RESPONSE:unavailable()
        result=strict_json(raw)
        choice=result['choices'][0]
        if choice.get('finish_reason') in ('length','content_filter'):unavailable()
        content=choice['message']['content']
        if not isinstance(content,str):unavailable()
        parsed=strict_json(content)
        if not isinstance(parsed,dict):unavailable()
        return parsed,model
    except (OSError,ValueError,TypeError,KeyError,IndexError,AttributeError,RecursionError):
        unavailable()
