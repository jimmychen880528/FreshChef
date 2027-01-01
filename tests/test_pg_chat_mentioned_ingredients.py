"""隔離 PostgreSQL（只允許 5434/freshchef_test）：可用庫存全部算有；勾選（或對話裡說的）食材是這次的優先食材，
用到它的菜排在同一組最前面。對話不改表單（不回 applied.ingredient_ids），note 說「以你說的…為主」。
庫存＝chef 示範帳號的 48 樣，每一樣都測一次。"""
import os,secrets
from datetime import timedelta
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text,insert,delete
from backend.main import create_app
from backend.kernel.db import database_url, transaction
from backend.kernel.clock import today_tw
from backend.models import RecipeCatalog
from backend.kernel.clock import FixedClock, get_clock
from backend.integrations.llm.client import get_llm_client
from backend.recipes.infrastructure.mealdb_source import get_recipe_source
from backend.recipes.infrastructure.web_recipes import get_web_recipe_source
from backend.recipes.application import chat as recipe_chat
from backend.recipes.application import rerank as llm_rerank
from tests.test_chat_mentioned_ingredients import CHEF_STOCK,SKIPPED

pytestmark=pytest.mark.skipif(os.getenv("FRESHCHEF_PG_TEST")!="1",reason="須明確啟用獨立 PostgreSQL 驗收")

CLEANUP=("DELETE FROM recipe_ratings WHERE user_id=:uid","DELETE FROM recipe_kitchenware WHERE recipe_id IN (SELECT id FROM recipes WHERE user_id=:uid)",
         "DELETE FROM recipe_steps WHERE recipe_id IN (SELECT id FROM recipes WHERE user_id=:uid)",
         "DELETE FROM recipe_ingredients WHERE user_id=:uid","DELETE FROM recipes WHERE user_id=:uid",
         "DELETE FROM recipe_recommendations WHERE user_id=:uid","DELETE FROM notifications WHERE user_id=:uid",
         "DELETE FROM ingredient_categories WHERE ingredient_id IN (SELECT id FROM ingredients WHERE user_id=:uid)",
         "DELETE FROM ingredients WHERE user_id=:uid","DELETE FROM user_sessions WHERE user_id=:uid",
         "DELETE FROM family_settings WHERE user_id=:uid","DELETE FROM users WHERE id=:uid")

class FakeLLM:
    """解析需求時回固定的 wish（模擬 AI 把 history 的食材合併進來）；排序照候選順序。"""
    name="ollama:fake"
    def __init__(self,wish):self.wish=wish
    def chat_json(self,system,user):
        if system==recipe_chat.SYSTEM: return self.wish
        if system==llm_rerank.SYSTEM: return {"picks":[{"index":i} for i in range(min(user["count"],len(user["candidates"])))]}
        raise AssertionError("未預期的 LLM 呼叫")

@pytest.fixture(scope="module")
def env():
    url=database_url()
    assert (url.host,url.port,url.database,url.username)==("127.0.0.1",5434,"freshchef_test","freshchef_test")
    tag=secrets.token_hex(6);pw=secrets.token_urlsafe(18);email=f"mention-{tag}@example.invalid";source=f"test-{tag}"
    truffle=f"松露-{tag}"
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("JWT_SECRET_KEY",secrets.token_hex(32));mp.setenv("AI_ENABLED","0")
        app=create_app();client=TestClient(app);today=today_tw();llm=[None]
        app.dependency_overrides[get_clock]=lambda:FixedClock(today)
        app.dependency_overrides[get_llm_client]=lambda:llm[0]
        app.dependency_overrides[get_recipe_source]=lambda:None
        app.dependency_overrides[get_web_recipe_source]=lambda:None
        def entry(n,title,names):
            return dict(source=source,external_id=str(n),source_url="https://example.org/"+tag,source_license="test",
                        title=f"{title}-{tag}",cuisine_tag="測試",tags=[],steps=["煮熟"],required_kitchenware=[],servings=2,
                        minutes=10,difficulty="easy",ingredients=[{"name":x,"quantity":1,"unit":"份"} for x in names])
        rows=[entry(n,f"{name}料理",[name]) for n,name in enumerate(CHEF_STOCK)]
        rows+=[entry(999,"鮭魚蛋",["雞蛋","鮭魚",truffle]),entry(998,"蔥蒜鮭魚",["鮭魚","青蔥","大蒜"])]
        with transaction() as s: s.execute(insert(RecipeCatalog),rows)
        def call(method,path,status=200,data=None):
            r=client.request(method,"/api/v1"+path,json=data,headers={"Authorization":"Bearer "+token[0]} if token else {})
            assert r.status_code==status,(method,path,r.status_code,r.text)
            return r.json().get("data")
        token=[]
        try:
            call("POST","/auth/register",201,{"email":email,"password":pw,"display_name":"驗收"})
            token.append(call("POST","/auth/login",data={"email":email,"password":pw})["access_token"])
            expiry=(today+timedelta(days=5)).isoformat()
            ids={name:call("POST","/ingredients",201,{"name":name,"storage":"refrigerated","expiry_source":"label",
                                                     "expiry_date":expiry})["id"] for name in CHEF_STOCK}
            yield dict(call=call,ids=ids,tag=tag,llm=llm,truffle=truffle)
        finally:
            with transaction() as s:
                s.execute(delete(RecipeCatalog).where(RecipeCatalog.source==source))
                uid=s.scalar(text("SELECT id FROM users WHERE email=:e"),{"e":email})
                if uid is not None:
                    for stmt in CLEANUP: s.execute(text(stmt),{"uid":uid})

def chat(env,message,ticked=None,**extra):
    data={"servings":2,"count":10,"message":message,**extra}
    if ticked is not None: data["ingredient_ids"]=[env["ids"][n] for n in ticked]
    out=env["call"]("POST","/recipes/chat",data=data)
    assert "ingredient_ids" not in out["applied"]   # 對話不改表單的勾選
    assert all("in_stock_unselected" not in i for r in out["recipes"] for i in r["ingredients"])
    return out

def recommend(env,ticked=None,**extra):
    data={"servings":2,"count":10,**extra}
    if ticked is not None: data["ingredient_ids"]=[env["ids"][n] for n in ticked]
    return env["call"]("POST","/recipes/recommendations",data=data)

def short(env,recipes):
    return [r["title"].rsplit("-",1)[0] for r in recipes if r["title"].endswith(env["tag"])]

def dish(env,recipes,title):
    return next(r for r in recipes if r["title"]==f"{title}-{env['tag']}")

# 說明寫使用者說的字；和冰箱的品名不同時括號補上（2026-12-31）
SAID={"想煮豬肉":["豬肉"],"我想煮番茄":["番茄"],"想吃蔥爆牛肉":["牛肉","蔥"]}

def focus(names,said=None):
    text=f"以你說的{'、'.join(said or names)}為主"
    return text if not said or said==names else f"{text}（用冰箱的{'、'.join(names)}）"

@pytest.mark.parametrize("name",[n for n in CHEF_STOCK if n not in SKIPPED])
def test_every_stock_item_named_in_chat_is_priority(env,name):
    """AI 停用（關鍵字比對）：勾別的食材、說「我想煮N」→ N 是這次的優先食材（note 說明），用到 N 的菜排第一，N 是有的。"""
    other="板豆腐" if name=="雞蛋" else "雞蛋"
    out=chat(env,f"我想煮{name}",[other])
    assert out["note"].endswith(focus([name]))
    first=out["recipes"][0]
    food=next(i for i in first["ingredients"] if i["name"]==name)
    assert food["available"] is True and food["ingredient_id"]==env["ids"][name]

def test_reported_salmon_case(env):
    """勾豬絞肉、說「我想煮鮭魚」：鮭魚的菜排前面；鮭魚、青蔥、大蒜都是有的（冰箱有就算，不管有沒有勾）。"""
    out=chat(env,"今天我想煮鮭魚，家裡有5個人，幫我推薦7道食譜",["豬絞肉"])
    assert out["applied"]=={"servings":5,"count":7} and out["note"].endswith(focus(["鮭魚"]))
    titles=short(env,out["recipes"])
    assert set(titles[:2])=={"鮭魚料理","蔥蒜鮭魚"} and all("鮭魚" in t for t in titles)
    onion=dish(env,out["recipes"],"蔥蒜鮭魚")
    assert all(i["available"] for i in onion["ingredients"]) and onion["missing_ingredients"]==[]
    assert onion["reason"].startswith("食材齊全")

def test_all_stock_counts_and_ticked_rank_first(env):
    truffle=env["truffle"]
    # 沒勾＝全部庫存：鮭魚蛋只缺松露
    egg=dish(env,recommend(env,count=10,exclude_titles=[f"{n}料理-{env['tag']}" for n in CHEF_STOCK]),"鮭魚蛋")
    assert [(i["name"],i["available"]) for i in egg["ingredients"]]==[("雞蛋",True),("鮭魚",True),(truffle,False)]
    assert egg["missing_ingredients"]==[truffle] and egg["reason"].startswith(f"還缺 1 樣：{truffle}")
    assert all("in_stock_unselected" not in i for i in egg["ingredients"])
    assert all("in_stock_unselected" not in i for i in env["call"]("GET",f"/recipes/{egg['id']}")["ingredients"])
    # 勾鮭魚：鮭魚是主食材，用到它的菜全部排前面——齊全的兩道，再來是缺松露的鮭魚蛋，其他齊全的菜只能排在它後面補足
    out=recommend(env,["鮭魚"]);titles=short(env,out)
    assert set(titles[:2])=={"鮭魚料理","蔥蒜鮭魚"} and titles[2]=="鮭魚蛋" and len(titles)==10
    filler="用到鮭魚的只有 3 道，其餘為其他推薦"
    assert all((filler in r["reason"])==(i>=3) for i,r in enumerate(out))
    # 勾豬絞肉：豬絞肉的菜排第一；勾的只是優先，不是只能用它（其他齊全的菜照樣推薦）
    titles=short(env,recommend(env,["豬絞肉"]))
    assert titles[0]=="豬絞肉料理" and len(titles)==10

@pytest.mark.parametrize("message,ticked,want",[
    ("想煮豬肉",["雞蛋"],["豬絞肉"]),
    ("我想煮番茄",["雞蛋"],["牛番茄","小番茄"]),
    ("想吃蔥爆牛肉",["雞蛋"],["牛肉片","青蔥"]),
    ("我不想吃鮭魚，想煮板豆腐",["雞蛋"],["板豆腐"]),      # 否定的不算
    ("想煮鮭魚",["鮭魚"],["鮭魚"]),
    ("我想煮牛番茄",None,["牛番茄"]),                      # 沒勾也一樣以說的為主
])
def test_named_foods_become_priority(env,message,ticked,want):
    assert chat(env,message,ticked)["note"].endswith(focus(want,SAID.get(message)))

def test_history_not_used(env):
    out=chat(env,"想煮板豆腐",["雞蛋"],history=["我想煮鮭魚"])
    assert out["note"].endswith(focus(["板豆腐"])) and short(env,out["recipes"])[0]=="板豆腐料理"

def test_ai_keywords_from_history_not_used(env):
    """AI 會把 history 的鮭魚合併進關鍵字：這句話沒說，就不算優先。"""
    env["llm"][0]=FakeLLM({"keywords_zh":["鮭魚","豆腐"]})
    try: out=chat(env,"換成豆腐",["雞蛋"],history=["我想煮鮭魚"])
    finally: env["llm"][0]=None
    assert out["note"].endswith(focus(["板豆腐"],["豆腐"])) and out["ranked_by"]=="ai"

def test_no_food_named_uses_form_ticks(env):
    """沒說到任何庫存：沿用表單勾選當優先食材（note 不說「以你說的」）；都沒有＝照舊。"""
    out=chat(env,"隨便",["豬絞肉"])
    assert "以你說的" not in out["note"] and short(env,out["recipes"])[0]=="豬絞肉料理"
    assert "以你說的" not in chat(env,"隨便")["note"]

@pytest.mark.parametrize("message,keywords,want",[
    ("我想煮牛番茄",["番茄"],["牛番茄"]),("我想煮小番茄",["番茄"],["小番茄"]),("我想煮番茄",["番茄"],["牛番茄","小番茄"])])
def test_tomato_variety_ai_on(env,message,keywords,want):
    """實測：AI（Qwen）把「牛番茄」解析成大類「番茄」時，不能連小番茄一起算。"""
    env["llm"][0]=FakeLLM({"keywords_zh":keywords})
    try: out=chat(env,message,["雞蛋"])
    finally: env["llm"][0]=None
    assert out["note"].endswith(focus(want,SAID.get(message))) and out["ranked_by"]=="ai"

@pytest.mark.parametrize("message,want",[("我想煮牛番茄",["牛番茄"]),("我想煮小番茄",["小番茄"]),("我想煮番茄",["牛番茄","小番茄"])])
def test_tomato_variety_ai_off(env,message,want):
    out=chat(env,message,["雞蛋"])
    assert out["note"].endswith(focus(want,SAID.get(message))) and short(env,out["recipes"])[0]==f"{want[0]}料理"
