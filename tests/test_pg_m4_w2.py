"""W2 M4 驗收（真的 PostgreSQL＋API）：道數 1–10、套用偏好開關、番茄≠番茄醬、AI 知道勾選、食譜庫沒有時上網找。
AI、網路食譜、偏好資料都用測試替身，不連網路。"""
import os,secrets
from datetime import timedelta
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text,insert,delete,select
from backend.main import create_app
from backend.kernel.db import database_url, transaction
from backend.kernel.clock import today_tw
from backend.models import RecipeCatalog
from backend.kernel.clock import FixedClock, get_clock
from backend.integrations.llm.client import get_llm_client, LLMError
from backend.recipes.domain.taste import Preferences, dish_key
from backend.recipes.application.preferences import get_preference_reader
from backend.recipes.infrastructure.mealdb_source import get_recipe_source
from backend.recipes.infrastructure.web_recipes import get_web_recipe_source, to_row
from tests.test_pg_recipe_chat import CLEANUP,FakeQwen

pytestmark=pytest.mark.skipif(os.getenv("FRESHCHEF_PG_TEST")!="1",reason="須明確啟用獨立 PostgreSQL 驗收")

class FakeWeb:
    def __init__(self,rows=()):self.rows=[r for r in rows if r];self.calls=[]
    def search(self,names):self.calls.append(("search",list(names)));return list(self.rows)
    def search_dishes(self,words):self.calls.append(("dishes",list(words)));return list(self.rows)

class FakeReader:
    def __init__(self,prefs):self.prefs=prefs
    def load(self,session,user_id):return self.prefs

@pytest.fixture
def world(monkeypatch):
    url=database_url()
    assert (url.host,url.port,url.database,url.username)==("127.0.0.1",5434,"freshchef_test","freshchef_test")
    monkeypatch.setenv("JWT_SECRET_KEY",secrets.token_hex(32));monkeypatch.setenv("AI_ENABLED","0")
    tag=secrets.token_hex(6);email=f"m4-{tag}@example.invalid";pw=secrets.token_urlsafe(18);source=f"test-{tag}"
    app=create_app();client=TestClient(app);today=today_tw()
    class W: pass
    w=W();w.tag=tag;w.llm=None;w.web=None;w.prefs=Preferences()
    app.dependency_overrides.update({get_clock:lambda:FixedClock(today),get_llm_client:lambda:w.llm,get_recipe_source:lambda:None,
        get_web_recipe_source:lambda:w.web,get_preference_reader:lambda:FakeReader(w.prefs)})
    def call(method,path,data=None,status=200):
        r=client.request(method,"/api/v1"+path,json=data,headers={"Authorization":"Bearer "+w.token} if hasattr(w,"token") else {})
        assert r.status_code==status,(method,path,r.status_code,r.text)
        return r.json().get("data")
    def recipes(*rows):
        with transaction() as s:
            s.execute(insert(RecipeCatalog),[dict(source=source,external_id=secrets.token_hex(6),source_url="https://example.org/"+tag,
                source_license="test",title=f"{title}-{tag}",cuisine_tag=cuisine,tags=[],steps=["煮熟。"],required_kitchenware=[],
                ingredients=[{"name":n,"quantity":1,"unit":"份"} for n in foods],servings=2,minutes=10,difficulty="easy") for title,cuisine,foods in rows])
    def food(name,days=5):
        return call("POST","/ingredients",{"name":name,"storage":"refrigerated","expiry_source":"label",
                    "expiry_date":(today+timedelta(days=days)).isoformat()},201)["id"]
    def names(rows): return [r["title"].removesuffix("-"+tag) for r in rows]
    w.call,w.recipes,w.food,w.names=call,recipes,food,names
    call("POST","/auth/register",{"email":email,"password":pw,"display_name":"驗收"},201)
    w.token=call("POST","/auth/login",{"email":email,"password":pw})["access_token"]
    try: yield w
    finally:
        with transaction() as s:
            s.execute(delete(RecipeCatalog).where(RecipeCatalog.source==source))
            s.execute(delete(RecipeCatalog).where(RecipeCatalog.source=="web_search",RecipeCatalog.title.contains(tag)))
            uid=s.scalar(text("SELECT id FROM users WHERE email=:e"),{"e":email})
            for stmt in ("DELETE FROM user_kitchenware WHERE user_id=:uid",*CLEANUP): s.execute(text(stmt),{"uid":uid})

def web_dish(title,n,foods,cuisine="台式",tools=()):
    """和真的網路食譜走同一個 to_row 檢查；不合格的會是 None。"""
    url=f"https://recipes.example/{n}"
    return to_row({"title":title,"source_url":url,"minutes":20,"difficulty":"easy","cuisine":cuisine,"kitchenware":list(tools),
                   "ingredients":[{"name":f,"quantity":1,"unit":"份"} for f in foods],"steps":["煮熟。"]},{url})

def test_pick_eight_returns_eight(world):   # W2-M4-01、W2-C-02
    w=world;w.food("牛番茄")
    w.recipes(*((f"番茄{i}號","台式",["牛番茄"]) for i in range(3)),*((f"別的{i}號","台式",["豬肉"]) for i in range(7)))
    for llm in (None,FakeQwen({})):   # AI 關掉也要 8 道
        w.llm=llm
        out=w.call("POST","/recipes/recommendations",{"servings":2,"count":8})
        assert len(out)==8 and len({r["title"] for r in out})==8
        assert set(w.names(out)[:3])=={"番茄0號","番茄1號","番茄2號"}   # 用得到庫存的排前面
        assert "湊滿道數" in out[-1]["reason"] and "還缺 1 樣：豬肉" in out[-1]["reason"]
    assert len(w.call("POST","/recipes/recommendations",{"servings":2,"count":10}))==10
    out=w.call("POST","/recipes/recommendations",{"servings":2,"count":8,"allow_missing":False})   # 不允許缺料：不用缺料的菜湊數
    assert set(w.names(out))=={"番茄0號","番茄1號","番茄2號"}
    w.call("POST","/recipes/recommendations",{"servings":2,"count":11},400)

def test_seed_has_all_eight_kitchenware(world):
    from backend.food_knowledge.domain.reference_lists import KITCHENWARE
    from scripts.seed import main
    main();main()   # 重跑不會重複
    have=[t["name"] for t in world.call("GET","/kitchenware")]
    assert "蒸籠" in have and all(have.count(n)==1 for n in KITCHENWARE)

def test_preference_switch(world):   # W2-M4-02
    w=world;w.food("牛番茄")
    w.recipes(("番茄湯","台式",["牛番茄"]),("五星菜","台式",["牛番茄","豬肉"]),("一星菜","台式",["牛番茄"]),("義式番茄","義式",["牛番茄","洋蔥"]))
    ask=lambda on:w.call("POST","/recipes/recommendations",{"servings":2,"count":4,"apply_preferences":on})
    assert {r["preferences"] for r in ask(True)}=={"no_data"}   # 打開但還沒有評分資料
    w.prefs=Preferences(frozenset({"義式"}),{dish_key(f"五星菜-{w.tag}"):5,dish_key(f"一星菜-{w.tag}"):1})
    off,on=ask(False),ask(True)
    assert {r["preferences"] for r in off}=={"off"} and {r["preferences"] for r in on}=={"applied"}
    assert "一星菜" in w.names(off) and w.names(off)[-1]!="番茄湯"
    assert w.names(on)[:3]==["五星菜","義式番茄","番茄湯"] and "一星菜" not in w.names(on)
    assert on[0]["reason"].startswith("你給過 5 星") and on[1]["cuisine"]=="義式"
    # 忌口優先於偏好：5 星菜含忌口一樣不出現
    w.call("POST","/family/members",{"name":"家人","allergens":["豬肉"]},201)
    assert "五星菜" not in w.names(ask(True))

def test_chat_tomato_is_not_ketchup(world):   # W2-M4-03
    w=world
    w.recipes(("番茄炒蛋","台式",["牛番茄","雞蛋"]),("糖醋肉","台式",["豬肉","番茄醬"]),("番茄風味肉","台式",["豬肉","番茄醬"]))
    w.llm=FakeQwen({"keywords_zh":["番茄醬"],"keywords_en":["ketchup"]})   # 小模型的錯誤回答
    out=w.call("POST","/recipes/chat",{"servings":2,"count":10,"message":"番茄可以做什麼"})
    mine=[t for r,t in zip(out["recipes"],w.names(out["recipes"])) if r["title"].endswith(w.tag)]
    assert out["understood"]=="番茄" and mine==["番茄炒蛋"]
    for llm in (None,FakeQwen(LLMError("timeout"))):   # AI 不能用：用關鍵字比對，而且說明原因
        w.llm=llm
        out=w.call("POST","/recipes/chat",{"servings":2,"count":10,"message":"番茄可以做什麼"})
        assert out["note"].startswith("AI 暫時無法使用，改用關鍵字比對；") and out["ranked_by"]=="rule"
        assert "番茄炒蛋" in w.names(out["recipes"]) and "番茄風味肉" not in w.names(out["recipes"])

def test_chat_says_when_restrictions_hide_dishes(world):
    w=world;w.food("牛番茄")
    w.recipes(("清炒蝦仁","台式",["蝦仁"]),("番茄蝦","台式",["牛番茄","白蝦"]),("番茄豆腐","台式",["牛番茄","板豆腐"]))
    ask=lambda text:w.call("POST","/recipes/chat",{"servings":2,"count":10,"message":text})
    assert "忌口" not in ask("有什麼蝦料理")["note"]
    w.call("POST","/family/members",{"name":"家人","allergens":["甲殼類"],"avoid_foods":["香菜"]},201)
    out=ask("有什麼蝦料理")
    assert "都含有家人的忌口或過敏（甲殼類），為了安全沒有列出；以下是一般推薦" in out["note"] and "香菜" not in out["note"]
    assert not {"清炒蝦仁","番茄蝦"}&set(w.names(out["recipes"]))
    out=ask("想吃蝦跟豆腐")   # 只有蝦被擋：列出豆腐，並說明蝦為什麼沒有
    assert "「蝦」的菜因為家人的忌口或過敏（甲殼類）沒有列出" in out["note"] and "番茄豆腐" in w.names(out["recipes"])
    assert not {"清炒蝦仁","番茄蝦"}&set(w.names(out["recipes"]))

def test_another_batch(world):
    w=world;w.food("牛番茄");w.recipes(*((f"番茄{i}號","台式",["牛番茄"]) for i in range(5)))
    for path,more in (("/recipes/recommendations",{}),("/recipes/chat",{"message":"番茄"})):
        def ask(seen,**kw):
            out=w.call("POST",path,{"servings":2,"count":2,**more,"exclude_titles":seen,**kw});return out if isinstance(out,list) else out["recipes"]
        for llm in (None,FakeQwen({"keywords_zh":["番茄"],"picks":[{"index":0}]})):
            w.llm=llm
            first=[r["title"] for r in ask([])];second=[r["title"] for r in ask(first)]
            assert len(first)==len(second)==2 and not set(first)&set(second)
    with transaction() as s: everything=list(s.scalars(text("SELECT title FROM recipe_catalog")))
    out=ask(everything[:200]) if len(everything)<=200 else []
    assert all("剛才推薦過" in r["reason"] for r in out)
    assert w.call("POST","/recipes/recommendations",{"servings":2,"exclude_titles":["x"]*201},400) is None
    with transaction() as s:   # 看過的菜名只用來挑菜，不存檔
        assert not s.scalar(text("SELECT count(*) FROM recipe_recommendations WHERE request_json::text LIKE '%exclude_titles%'"))

def test_chat_knows_current_settings(world):   # W2-M4-04
    w=world;w.recipes(("番茄湯","台式",["牛番茄"]))
    body={"servings":2,"count":5,"exclude_dislikes":True,"message":"我現在勾了什麼"}
    for llm in (None,FakeQwen({"intent":"settings"})):
        w.llm=llm;out=w.call("POST","/recipes/chat",body)
        assert out["recipes"]==[] and "你目前勾了：排除忌口" in out["note"] and "推薦 5 道" in out["note"]
    out=w.call("POST","/recipes/chat",{**body,"exclude_dislikes":False,"apply_preferences":True})
    assert "你目前勾了：套用偏好" in out["note"] and "沒勾：排除忌口" in out["note"]

def test_web_recipes_when_library_is_not_enough(world):   # W2-M4-05
    w=world;w.food("牛番茄")
    pot,oven=[next(t for t in w.call("GET","/kitchenware") if t["name"]==n)["id"] for n in ("炒鍋","烤箱")]
    w.call("PUT",f"/kitchenware/{pot}/ownership",{"owned":True})
    w.call("POST","/family/members",{"name":"家人","allergens":["甲殼類"]},201)
    good=web_dish(f"佛跳牆-{w.tag}",1,["牛番茄","豬腳"],tools=["炒鍋"])
    bad=[web_dish(f"佛跳牆蝦-{w.tag}",2,["白蝦"]),web_dish(f"佛跳牆烤-{w.tag}",3,["牛番茄"],tools=["烤箱"]),
         web_dish(f"佛跳牆法式-{w.tag}",4,["牛番茄"],cuisine="法式"),web_dish(f"番茄湯-{w.tag}",5,["牛番茄"])]
    w.web=FakeWeb([good,*bad]);w.llm=FakeQwen({"keywords_zh":["佛跳牆"]})
    out=w.call("POST","/recipes/chat",{"servings":2,"count":3,"message":"想吃佛跳牆"})
    assert w.names(out["recipes"])==["佛跳牆"]   # 忌口、沒有的廚具、清單外菜系、不相關的都不出現
    r=out["recipes"][0]
    assert (r["source"],r["source_url"],r["cuisine"])==("web_search","https://recipes.example/1","台式")
    assert out["note"].startswith("食譜庫不夠，另由 AI 上網找到 1 道（已檢查忌口、廚具與菜系）") and w.web.calls==[("dishes",["佛跳牆"])]
    assert w.call("GET",f"/recipes/{r['id']}")["title"]==r["title"]   # 存得起來，可以看詳細、按完成
    # 一般推薦：食譜庫不夠時也上網找，只送食材名稱（先拿掉剛才自動存進食譜庫的）
    forget(w)
    w.web=FakeWeb([good]);w.llm=None
    out=w.call("POST","/recipes/recommendations",{"servings":2,"count":3})
    assert "佛跳牆" in w.names(out) and w.web.calls==[("search",["牛番茄"])]
    # 食譜庫夠：不上網
    w.recipes(*((f"番茄{i}號","台式",["牛番茄"]) for i in range(3)));w.web=FakeWeb([good])
    out=w.call("POST","/recipes/recommendations",{"servings":2,"count":3})
    assert w.web.calls==[] and len(out)==3
    # 上網找不到（逾時、額度用完、都沒通過檢查）：照樣有規則推薦
    w.web=FakeWeb();w.llm=FakeQwen({"keywords_zh":["獅子頭"]})
    out=w.call("POST","/recipes/chat",{"servings":2,"count":3,"message":"想吃獅子頭"})
    assert len(out["recipes"])==3 and out["note"]=="找不到符合「獅子頭」的食譜，以下是一般推薦"
    assert w.web.calls==[("dishes",["獅子頭"])]   # 依描述找過就不再依庫存找第二次

def forget(w):
    with transaction() as s: s.execute(delete(RecipeCatalog).where(RecipeCatalog.source=="web_search",RecipeCatalog.title.contains(w.tag)))

def saved(w):
    with transaction() as s:
        return {r.title.removesuffix("-"+w.tag):r for r in s.scalars(select(RecipeCatalog).where(RecipeCatalog.source=="web_search",RecipeCatalog.title.contains(w.tag)))
                if s.expunge(r) is None}

def test_found_recipes_are_saved_once_and_reused(world):
    w=world;w.food("牛番茄")
    w.call("POST","/family/members",{"name":"家人","allergens":["甲殼類"]},201)
    rows=[web_dish(f"佛跳牆-{w.tag}",1,["番茄","豬腳","薑","鹽"]),web_dish(f"佛跳牆蝦-{w.tag}",2,["白蝦"]),web_dish(f"佛跳牆栗子-{w.tag}",3,["豬腳","栗子"])]
    w.web=FakeWeb(rows);w.llm=FakeQwen({"keywords_zh":["佛跳牆"]});ask={"servings":2,"count":3,"message":"想吃佛跳牆"}
    out=w.call("POST","/recipes/chat",ask)
    assert set(w.names(out["recipes"]))=={"佛跳牆","佛跳牆栗子"} and "已把上網找到的 2 道存進食譜庫" in out["note"]
    db=saved(w)
    assert set(db)=={"佛跳牆","佛跳牆蝦"}   # 主檔沒有栗子：給他看但不收；別人的忌口不影響收錄
    assert [i["name"] for i in db["佛跳牆"].ingredients]==["牛番茄","豬腳","老薑","鹽"]   # 存成主檔寫法
    assert db["佛跳牆"].source_url=="https://recipes.example/1" and "網路食譜" in db["佛跳牆"].source_license and db["佛跳牆"].source_text is None
    out=w.call("POST","/recipes/chat",ask)
    assert "存進食譜庫" not in out["note"] and len(saved(w))==2   # 不重複
    w.web=FakeWeb()   # 之後不上網也推薦得到，照樣標示來源、照樣擋忌口
    out=w.call("POST","/recipes/chat",ask);r=out["recipes"][0]
    assert w.names(out["recipes"])==["佛跳牆"] and (r["source"],r["source_url"])==("web_library","https://recipes.example/1")

def test_search_when_dishes_exist_but_none_match(world):
    w=world;w.food("牛番茄");w.food("雞腿")
    w.recipes(*((f"番茄雞{i}號","台式",["牛番茄","雞腿"]) for i in range(5)))
    good=web_dish(f"佛跳牆-{w.tag}",1,["豬腳"]);w.web=FakeWeb([good]);w.llm=FakeQwen({"keywords_zh":["佛跳牆","雞腿"]})
    out=w.call("POST","/recipes/chat",{"servings":2,"count":3,"message":"想吃佛跳牆或雞腿"})
    assert w.names(out["recipes"])[0]=="佛跳牆" and len(out["recipes"])==3   # 缺料也不會被齊全的菜擠掉
    w.web=FakeWeb([good]);w.llm=FakeQwen({"keywords_zh":["雞腿"]})
    w.call("POST","/recipes/chat",{"servings":2,"count":3,"message":"想吃雞腿"})
    assert w.web.calls==[]   # 有符合的就不上網

def test_misread_settings_intent_and_missing_tools(world):
    w=world;w.food("牛番茄");w.recipes(("番茄湯","台式",["牛番茄"]),("涼拌番茄","台式",["牛番茄"]))
    w.llm=FakeQwen({"intent":"settings"})   # 實測：Gemini 偶爾把「想喝湯」當成在問設定
    out=w.call("POST","/recipes/chat",{"servings":2,"count":1,"message":"想喝湯"})
    assert out["understood"]=="湯" and w.names(out["recipes"])==["番茄湯"]
    pot=next(t for t in w.call("GET","/kitchenware") if t["name"]=="炒鍋")["id"]
    w.call("PUT",f"/kitchenware/{pot}/ownership",{"owned":True})
    w.web=FakeWeb([web_dish(f"佛跳牆-{w.tag}",1,["豬腳"],tools=["蒸籠"])]);w.llm=FakeQwen({"keywords_zh":["佛跳牆"]})
    out=w.call("POST","/recipes/chat",{"servings":2,"count":1,"message":"想吃佛跳牆"})
    assert "佛跳牆" not in w.names(out["recipes"]) and "但需要你沒有（或沒勾選）的廚具：蒸籠" in out["note"]

def test_found_but_missing_ingredients_is_explained(world):
    w=world;w.food("牛番茄")
    w.web=FakeWeb([web_dish(f"佛跳牆湯-{w.tag}",1,["豬腳"])]);w.llm=FakeQwen({"keywords_zh":["佛跳牆"]})
    out=w.call("POST","/recipes/chat",{"servings":2,"count":3,"message":"想吃佛跳牆","allow_missing":False})
    assert "佛跳牆湯" not in w.names(out["recipes"]) and "上網找到 1 道，但都缺食材" in out["note"]
