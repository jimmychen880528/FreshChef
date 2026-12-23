"""隔離 PostgreSQL（只允許 5434/freshchef_test）：對話裡說要用、但沒勾的庫存自動算進來（applied.ingredient_ids），
以及「冰箱有、這次沒勾」的食材標記 in_stock_unselected。庫存＝chef 示範帳號的 48 樣，每一樣都測一次。"""
import os,secrets
from datetime import timedelta
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text,insert,delete
from backend.main import create_app
from backend.db import database_url,transaction
from backend.inventory_rules import today_tw
from backend.models import RecipeCatalog
from backend.clock import FixedClock,get_clock
from backend.llm_client import get_llm_client
from backend.recipe_sources import get_recipe_source
from backend.web_recipes import get_web_recipe_source
from backend import recipe_chat,llm_rerank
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
        rows.append(entry(999,"鮭魚蛋",["雞蛋","鮭魚",truffle]))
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
    return env["call"]("POST","/recipes/chat",data=data)

def dish(env,out,title):
    return next(r for r in out["recipes"] if r["title"]==f"{title}-{env['tag']}")

def added(out):
    return out["applied"].get("ingredient_ids")

@pytest.mark.parametrize("name",[n for n in CHEF_STOCK if n not in SKIPPED])
def test_every_stock_item_named_in_chat_is_counted(env,name):
    """AI 停用（關鍵字比對）：勾別的食材、說「我想煮N」→ N 自動算進來，而且用到 N 的菜裡 N 是有的。"""
    other="板豆腐" if name=="雞蛋" else "雞蛋"
    out=chat(env,f"我想煮{name}",[other])
    assert added(out)==[env["ids"][name]]
    assert out["note"].endswith(f"已幫你算進冰箱有的：{name}")
    food=next(i for i in dish(env,out,f"{name}料理")["ingredients"] if i["name"]==name)
    assert food["available"] is True and food["ingredient_id"]==env["ids"][name] and food["in_stock_unselected"] is False

def test_reported_salmon_case(env):
    out=chat(env,"今天我想煮鮭魚，家裡有5個人，幫我推薦7道食譜",["豬絞肉"])
    assert out["applied"]=={"servings":5,"count":7,"ingredient_ids":[env["ids"]["鮭魚"]]}
    salmon=dish(env,out,"鮭魚料理")
    assert salmon["ingredients"][0]["available"] is True and "鮭魚" not in salmon["missing_ingredients"]
    assert "缺" not in salmon["reason"].split("；")[0]

@pytest.mark.parametrize("message,ticked,want",[
    ("想煮豬肉",["雞蛋"],["豬絞肉"]),
    ("我想煮番茄",["雞蛋"],["牛番茄","小番茄"]),
    ("想吃蔥爆牛肉",["雞蛋"],["牛肉片","青蔥"]),
    ("我不想吃鮭魚，想煮板豆腐",["雞蛋"],["板豆腐"]),      # 否定的不加
    ("想煮鮭魚",["鮭魚"],None),                            # 已經勾了：沒有新增
])
def test_synonyms_negation_already_ticked(env,message,ticked,want):
    out=chat(env,message,ticked)
    assert added(out)==([env["ids"][n] for n in want] if want else None)
    if not want: assert "已幫你算進" not in out["note"]

def test_history_not_added(env):
    out=chat(env,"想煮板豆腐",["雞蛋"],history=["我想煮鮭魚"])
    assert added(out)==[env["ids"]["板豆腐"]]

def test_ai_keywords_from_history_not_added(env):
    """AI 會把 history 的鮭魚合併進關鍵字：這句話沒說，就不加。"""
    env["llm"][0]=FakeLLM({"keywords_zh":["鮭魚","豆腐"]})
    try: out=chat(env,"換成豆腐",["雞蛋"],history=["我想煮鮭魚"])
    finally: env["llm"][0]=None
    assert added(out)==[env["ids"]["板豆腐"]] and out["ranked_by"]=="ai"

def test_nothing_ticked_unchanged(env):
    out=chat(env,"我想煮鮭魚")
    assert "ingredient_ids" not in out["applied"] and "已幫你算進" not in out["note"]
    assert all(not i["in_stock_unselected"] for r in out["recipes"] for i in r["ingredients"])

def flags(env,recipe):
    return {i["name"]:(i["available"],i["in_stock_unselected"]) for i in recipe["ingredients"]}

def test_unselected_in_stock_flag(env):
    """冰箱有但沒勾：available 仍是 false（排序不變），in_stock_unselected=true；真的缺的不標。理由不說缺它。"""
    truffle=env["truffle"]
    out=env["call"]("POST","/recipes/recommendations",data={"servings":2,"count":10,"ingredient_ids":[env["ids"]["雞蛋"]]})
    r=next(x for x in out if x["title"]==f"鮭魚蛋-{env['tag']}")
    assert flags(env,r)=={"雞蛋":(True,False),"鮭魚":(False,True),truffle:(False,False)}
    assert f"還缺 1 樣：{truffle}" in r["reason"] and "鮭魚冰箱有但這次沒勾" in r["reason"]
    assert r["missing_ingredients"]==["鮭魚",truffle]   # 既有欄位不變：前端用 in_stock_unselected 分開顯示
    detail=env["call"]("GET",f"/recipes/{r['id']}")
    assert detail["ingredients"]==r["ingredients"]   # 詳細頁與料理日記也帶這個欄位（依推薦時的勾選與現在的庫存）
    # 對話推薦一樣標記（說的是別的菜，鮭魚沒被算進來）
    r=dish(env,chat(env,f"想吃{truffle}",["雞蛋"]),"鮭魚蛋")
    assert flags(env,r)=={"雞蛋":(True,False),"鮭魚":(False,True),truffle:(False,False)}
    # 鮭魚也勾了：是有的，不標（沒勾任何食材的情形見 test_nothing_ticked_unchanged）
    out=env["call"]("POST","/recipes/recommendations",data={"servings":2,"count":10,"ingredient_ids":[env["ids"]["雞蛋"],env["ids"]["鮭魚"]]})
    r=next(x for x in out if x["title"]==f"鮭魚蛋-{env['tag']}")
    assert flags(env,r)=={"雞蛋":(True,False),"鮭魚":(True,False),truffle:(False,False)}

def test_detail_and_history_use_current_stock(env):
    """GET /recipes/{id} 與料理日記：依推薦時的勾選＋「現在」的庫存。推薦時沒勾食材就全部 false。"""
    truffle=env["truffle"];call=env["call"]
    out=call("POST","/recipes/recommendations",data={"servings":2,"count":10,"ingredient_ids":[env["ids"]["雞蛋"]]})
    r=next(x for x in out if x["title"]==f"鮭魚蛋-{env['tag']}")
    assert flags(env,call("GET",f"/recipes/{r['id']}"))[truffle]==(False,False)
    extra=call("POST","/ingredients",201,{"name":truffle,"storage":"refrigerated","expiry_source":"label",
               "expiry_date":(today_tw()+timedelta(days=5)).isoformat()})["id"]
    try:
        assert flags(env,call("GET",f"/recipes/{r['id']}"))=={"雞蛋":(True,False),"鮭魚":(False,True),truffle:(False,True)}
        call("PUT",f"/recipes/{r['id']}/rating",data={"stars":4})
        mine=next(x for x in call("GET","/recipes/history") if x["id"]==r["id"])
        assert flags(env,mine)[truffle]==(False,True)
    finally:
        call("DELETE",f"/ingredients/{extra}")
    plain=next(x for x in call("POST","/recipes/recommendations",data={"servings":2,"count":10,"exclude_titles":[f"{n}料理-{env['tag']}" for n in CHEF_STOCK]})
               if x["title"]==f"鮭魚蛋-{env['tag']}")
    assert all(not i["in_stock_unselected"] for i in call("GET",f"/recipes/{plain['id']}")["ingredients"])

@pytest.mark.parametrize("message,keywords,want",[
    ("我想煮牛番茄",["番茄"],["牛番茄"]),("我想煮小番茄",["番茄"],["小番茄"]),("我想煮番茄",["番茄"],["牛番茄","小番茄"])])
def test_tomato_variety_ai_on(env,message,keywords,want):
    """實測：AI（Qwen）把「牛番茄」解析成大類「番茄」時，不能連小番茄一起勾。"""
    env["llm"][0]=FakeLLM({"keywords_zh":keywords})
    try: out=chat(env,message,["雞蛋"])
    finally: env["llm"][0]=None
    assert added(out)==[env["ids"][n] for n in want] and out["ranked_by"]=="ai"

@pytest.mark.parametrize("message,want",[("我想煮牛番茄",["牛番茄"]),("我想煮小番茄",["小番茄"]),("我想煮番茄",["牛番茄","小番茄"])])
def test_tomato_variety_ai_off(env,message,want):
    assert added(chat(env,message,["雞蛋"]))==[env["ids"][n] for n in want]
