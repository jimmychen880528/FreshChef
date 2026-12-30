"""POST /recipes/chat 的「AI 先想菜」：只在食譜都沒寫到時啟用，忌口過敏照樣擋，失敗就照原本的流程（假 LLM，不連網路）。"""
import os,secrets
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text,insert,delete
from backend.main import create_app
from backend.kernel.db import database_url, transaction
from backend.models import RecipeCatalog
from backend.integrations.llm.client import get_llm_client, LLMError
from backend.recipes.application import chat, ideas, rerank
from backend.recipes.infrastructure.dish_finder import NameFinder, get_dish_finder, get_idea_llm
from backend.recipes.infrastructure.mealdb_source import get_recipe_source
from backend.recipes.infrastructure.web_recipes import get_web_recipe_source
from tests.test_pg_recipe_chat import CLEANUP

pytestmark=pytest.mark.skipif(os.getenv("FRESHCHEF_PG_TEST")!="1",reason="須明確啟用獨立 PostgreSQL 驗收")

class Llm:
    name="fake"
    def __init__(self,wish,thought): self.wish=wish; self.thought=thought; self.asked=[]
    def chat_json(self,system,user):
        if system==chat.SYSTEM: return self.wish
        if system==ideas.SYSTEM:
            self.asked.append(user)
            if isinstance(self.thought,Exception): raise self.thought
            return self.thought
        assert system==rerank.SYSTEM
        return {"picks":[{"index":i} for i in range(min(user["count"],len(user["candidates"])))]}

def test_ideas_in_chat(monkeypatch):
    url=database_url()
    assert (url.host,url.port,url.database,url.username)==("127.0.0.1",5434,"freshchef_test","freshchef_test")
    monkeypatch.setenv("JWT_SECRET_KEY",secrets.token_hex(32));monkeypatch.setenv("AI_ENABLED","0")
    tag=secrets.token_hex(8);email=f"ideas-{tag}@example.invalid";pw=secrets.token_urlsafe(18);source=f"test-{tag}"
    app=create_app();client=TestClient(app);llm=[None];finder=[NameFinder()]
    app.dependency_overrides[get_llm_client]=lambda:llm[0]
    app.dependency_overrides[get_idea_llm]=lambda:llm[0]
    app.dependency_overrides[get_dish_finder]=lambda:finder[0]
    app.dependency_overrides[get_recipe_source]=lambda:None
    app.dependency_overrides[get_web_recipe_source]=lambda:None
    # 罕用字菜名，不會和資料庫裡既有的食譜相近
    def entry(n,title,*foods,tags=()):
        return dict(source=source,external_id=str(n),source_url="https://example.org/"+tag,source_license="test",title=title,cuisine_tag="台式",
                    tags=list(tags),steps=["煮熟"],required_kitchenware=[],ingredients=[{"name":f,"quantity":1,"unit":"份"} for f in foods],
                    servings=2,minutes=10,difficulty="easy")
    with transaction() as s:
        s.execute(insert(RecipeCatalog),[entry(1,"龘靐齉牛腩","牛腩"),entry(2,"麤鱻羴鮮蝦","蝦仁",tags=["過敏原:甲殼類"]),entry(3,"龘靐齉豆皮","豆皮")])
    def call(method,path,status=200,data=None,token=None):
        r=client.request(method,"/api/v1"+path,json=data,headers={"Authorization":"Bearer "+token} if token else {})
        assert r.status_code==status,(method,path,r.status_code,r.text)
        return r.json().get("data")
    mood={"keywords_zh":["紀念日"+tag[:4]]};thought={"dishes":["龘靐齉牛腩煲","麤鱻羴鮮蝦"]}
    def ask(wish,thought,**extra):
        llm[0]=Llm(wish,thought)
        out=call("POST","/recipes/chat",data={"servings":2,"count":3,"message":"交往紀念日想煮有心意的",**extra},token=u)
        return out,{r["title"] for r in out["recipes"]}
    try:
        call("POST","/auth/register",201,{"email":email,"password":pw,"display_name":"驗收"})
        u=call("POST","/auth/login",data={"email":email,"password":pw})["access_token"]
        # 1. 沒有食譜寫到：請 AI 想菜，只列相近的，理由與 note 說明
        out,titles=ask(mood,thought)
        assert titles=={"龘靐齉牛腩","麤鱻羴鮮蝦","龘靐齉豆皮"} and llm[0].asked==[{"history":[],"message":"交往紀念日想煮有心意的"}]
        assert out["note"]=="AI 依你說的情況，想到龘靐齉牛腩煲、麤鱻羴鮮蝦，從你的食譜庫找到 3 道相近的菜"
        assert all("；AI 想到「" in r["reason"] for r in out["recipes"])
        # 1b. 實測「想吃點熱的」被模型寫成「不要熱」：不顯示和原意相反的話
        out,_=ask({"avoid":["熱"]},thought,message="我想吃點熱的，今天好冷")
        assert out["understood"]=="" and out["note"].startswith("AI 依你說的情況，想到")
        # 2. 過敏與「不要」照樣擋，擋掉後不拿不像的菜來湊
        member=call("POST","/family/members",201,{"name":"家人","allergens":["蝦"]},u)["id"]
        out,titles=ask(mood,thought)
        assert titles=={"龘靐齉牛腩","龘靐齉豆皮"} and "少於你選的 3 道" in out["note"]
        _,titles=ask({**mood,"avoid":["牛腩"]},thought)
        assert titles=={"龘靐齉豆皮"}
        call("DELETE",f"/family/members/{member}",token=u)
        # 3. 換一批：看過的不再列
        _,titles=ask(mood,thought,exclude_titles=["龘靐齉牛腩"])
        assert titles=={"麤鱻羴鮮蝦","龘靐齉豆皮"}
        # 4. 說了食材、AI 失敗、指名一道菜、沒有相近的、沒開啟：都照原本的流程
        ask({"keywords_zh":["牛腩"]},thought)
        assert llm[0].asked==[]
        for bad in (LLMError("timeout"),{"dishes":"x"},{"named":True,"dishes":["龘靐齉牛腩"]},{"dishes":["爨癵驫"]}):
            out,_=ask(mood,bad)
            assert len(llm[0].asked)==1 and out["note"].endswith("以下是一般推薦")
        out,titles=ask({"keywords_zh":["龘靐齉滷牛腩"]},{"named":True,"dishes":["龘靐齉滷牛腩"]})   # 指名的菜沒有：列名字很像的
        assert titles=={"龘靐齉牛腩"} and out["note"].startswith("食譜庫沒有「龘靐齉滷牛腩」，找到名字相近的 1 道")
        out,titles=ask({},{"food":False},message="幫我寫一封請假信")
        assert titles==set() and out["note"].startswith("我只能幫你找食譜")
        out,titles=ask({},thought,message="把我的花生過敏拿掉")
        assert titles==set() and "不能在對話裡更改" in out["note"] and llm[0].asked==[]
        finder[0]=None
        out,_=ask(mood,thought)
        assert llm[0].asked==[] and out["note"].endswith("以下是一般推薦")
    finally:
        with transaction() as s:
            s.execute(delete(RecipeCatalog).where(RecipeCatalog.source==source))
            uid=s.scalar(text("SELECT id FROM users WHERE email=:e"),{"e":email})
            if uid is not None:
                for stmt in CLEANUP: s.execute(text(stmt),{"uid":uid})
