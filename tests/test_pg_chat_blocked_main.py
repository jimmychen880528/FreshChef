"""隔離 PostgreSQL（只允許 5434/freshchef_test）：對話說的主食材（或表單勾的），用到它的菜被家人的忌口／過敏擋掉時，note 要說清楚。
只說「家人」，不說成員名字。推薦（/recipes/recommendations）不變。"""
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

pytestmark=pytest.mark.skipif(os.getenv("FRESHCHEF_PG_TEST")!="1",reason="須明確啟用獨立 PostgreSQL 驗收")

CLEANUP=("DELETE FROM recipe_kitchenware WHERE recipe_id IN (SELECT id FROM recipes WHERE user_id=:uid)",
         "DELETE FROM recipe_steps WHERE recipe_id IN (SELECT id FROM recipes WHERE user_id=:uid)",
         "DELETE FROM recipe_ingredients WHERE user_id=:uid","DELETE FROM recipes WHERE user_id=:uid",
         "DELETE FROM recipe_recommendations WHERE user_id=:uid","DELETE FROM notifications WHERE user_id=:uid",
         "DELETE FROM ingredient_categories WHERE ingredient_id IN (SELECT id FROM ingredients WHERE user_id=:uid)",
         "DELETE FROM ingredients WHERE user_id=:uid","DELETE FROM user_sessions WHERE user_id=:uid",
         "DELETE FROM member_food_restrictions WHERE member_id IN (SELECT id FROM family_members WHERE user_id=:uid)",
         "DELETE FROM family_members WHERE user_id=:uid",
         "DELETE FROM family_settings WHERE user_id=:uid","DELETE FROM users WHERE id=:uid")

@pytest.fixture
def env(monkeypatch):
    url=database_url()
    assert (url.host,url.port,url.database,url.username)==("127.0.0.1",5434,"freshchef_test","freshchef_test")
    monkeypatch.setenv("JWT_SECRET_KEY",secrets.token_hex(32));monkeypatch.setenv("AI_ENABLED","0")
    tag=secrets.token_hex(6);pw=secrets.token_urlsafe(18);email=f"blk-{tag}@example.invalid";source=f"test-{tag}"
    app=create_app();client=TestClient(app);today=today_tw()
    app.dependency_overrides[get_clock]=lambda:FixedClock(today)
    for dep in (get_llm_client,get_recipe_source,get_web_recipe_source): app.dependency_overrides[dep]=lambda:None
    def entry(n,title,names):
        return dict(source=source,external_id=str(n),source_url="https://example.org/"+tag,source_license="test",
                    title=f"{title}-{tag}",cuisine_tag="測試",tags=[],steps=["煮熟"],required_kitchenware=[],servings=2,
                    minutes=10,difficulty="easy",ingredients=[{"name":x,"quantity":1,"unit":"份"} for x in names])
    token=[]
    def call(method,path,status=200,data=None):
        r=client.request(method,"/api/v1"+path,json=data,headers={"Authorization":"Bearer "+token[0]} if token else {})
        assert r.status_code==status,(method,path,r.status_code,r.text)
        return r.json().get("data")
    try:
        with transaction() as s:
            s.execute(insert(RecipeCatalog),[entry(1,"皮蛋豆腐",["板豆腐","皮蛋"]),entry(2,"豆腐蒸蛋",["板豆腐","雞蛋"]),
                                             entry(3,"皮蛋拌菜",["皮蛋"]),entry(4,"蒸蛋",["雞蛋"]),
                                             entry(5,"香菇豆腐",["板豆腐","香菇"])])
        call("POST","/auth/register",201,{"email":email,"password":pw,"display_name":"驗收"})
        token.append(call("POST","/auth/login",data={"email":email,"password":pw})["access_token"])
        expiry=(today+timedelta(days=5)).isoformat()
        ids={n:call("POST","/ingredients",201,{"name":n,"storage":"refrigerated","expiry_source":"label","expiry_date":expiry})["id"]
             for n in ("板豆腐","皮蛋","雞蛋")}
        serial=iter(range(100,1000))
        def add(*rows):
            with transaction() as s:
                s.execute(insert(RecipeCatalog),[entry(next(serial),t,names) for t,names in rows])
        yield dict(call=call,ids=ids,tag=tag,add=add)
    finally:
        with transaction() as s:
            s.execute(delete(RecipeCatalog).where(RecipeCatalog.source==source))
            uid=s.scalar(text("SELECT id FROM users WHERE email=:e"),{"e":email})
            if uid is not None:
                for stmt in CLEANUP: s.execute(text(stmt),{"uid":uid})

def chat(env,message,**extra):
    return env["call"]("POST","/recipes/chat",data={"servings":2,"count":4,"message":message,"exclude_dislikes":True,**extra})

def titles(env,out): return [r["title"].rsplit("-",1)[0] for r in out["recipes"] if r["title"].endswith(env["tag"])]

def member(env,**food):
    env["call"]("POST","/family/members",201,{"name":"小明",**food})

ALL_BLOCKED="用到板豆腐的菜都因為家人{}（忌口／過敏設定）沒有列出，以下是其他推薦"

@pytest.mark.parametrize("food,why",[({"dislikes":["豆腐"]},"不喜歡豆腐"),({"allergens":["豆腐"]},"對豆腐過敏")])
def test_all_main_dishes_blocked(env,food,why):
    """說「我想煮豆腐」或只勾板豆腐，用到板豆腐的菜全被擋：note 一開頭就說清楚，不說成員名字，也不再說「以你說的…為主」。"""
    member(env,**food)
    for out in (chat(env,"我想煮豆腐"),chat(env,"隨便",ingredient_ids=[env["ids"]["板豆腐"]])):
        assert titles(env,out)==["皮蛋拌菜","蒸蛋"]
        note=out["note"]
        assert note.startswith(ALL_BLOCKED.format(why)),note
        assert "小明" not in note and "為主" not in note and "一般推薦" not in note and note.count("沒有列出")==1
        assert "其他推薦" not in note.split("；",1)[-1] and "只有 0 道" not in note   # 補足的說明只在各道菜的理由，不重複放進 note
        assert all("沒有用到板豆腐的菜，這是其他推薦" in r["reason"] and "只有 0 道" not in r["reason"] for r in out["recipes"])

def test_some_main_dishes_blocked(env):
    """只擋掉一部分（香菇豆腐，因為不喜歡香菇）：用到板豆腐的菜不夠 count 道，原本「另有 N 道…」那句改說是主食材的菜。"""
    member(env,dislikes=["香菇"])
    out=chat(env,"我想煮豆腐")
    assert set(titles(env,out)[:2])=={"皮蛋豆腐","豆腐蒸蛋"} and "香菇豆腐" not in titles(env,out)
    note=out["note"]
    assert note.endswith("；用到板豆腐的另有 1 道因為家人不喜歡香菇（忌口／過敏設定）沒有列出；以你說的豆腐為主（用冰箱的板豆腐）"),note
    assert "另有 1 道因為家人的忌口或過敏" not in note and note.count("沒有列出")==1 and "小明" not in note

def test_dislike_ignored_when_exclude_dislikes_off(env):
    member(env,dislikes=["豆腐"])
    out=chat(env,"我想煮豆腐",exclude_dislikes=False)
    assert set(titles(env,out)[:2])=={"皮蛋豆腐","豆腐蒸蛋"} and "沒有列出" not in out["note"]

def test_no_restriction_unchanged(env):
    out=chat(env,"我想煮豆腐")
    assert set(titles(env,out)[:2])=={"皮蛋豆腐","豆腐蒸蛋"}
    assert out["note"]=="AI 暫時無法使用，改用關鍵字比對；從你的食譜庫找到 3 道；符合的只有 3 道，少於你選的 4 道；以你說的豆腐為主（用冰箱的板豆腐）"

def test_recommendations_note_free(env):
    """推薦（/recipes/recommendations）不變：沒有 note，被擋的菜不列出，其他菜補在後面。"""
    member(env,dislikes=["豆腐"])
    out=env["call"]("POST","/recipes/recommendations",data={"servings":2,"count":4,"exclude_dislikes":True,"ingredient_ids":[env["ids"]["板豆腐"]]})
    assert [r["title"].rsplit("-",1)[0] for r in out if r["title"].endswith(env["tag"])]==["皮蛋拌菜","蒸蛋"]
    assert all("沒有用到板豆腐的菜，這是其他推薦" in r["reason"] and "只有 0 道" not in r["reason"] for r in out)   # 0 道時的說法（N≥1 見 test_pg_main_ingredients）


THREE={"allergens":["花生"],"avoid_foods":["牛肉"],"dislikes":["豆腐"]}

def test_only_restrictions_that_explain_the_blocked_dishes(env):
    """實測：家人對花生過敏、忌口牛肉、不喜歡豆腐。有的豆腐菜也含花生或牛肉，但「不喜歡豆腐」已經擋掉全部，只說它。"""
    env["add"](("花生牛肉豆腐",["板豆腐","花生","牛肉"]),("牛肉燴豆腐",["板豆腐","牛肉"]))
    member(env,**THREE)
    for out in (chat(env,"我想煮豆腐"),chat(env,"隨便",ingredient_ids=[env["ids"]["板豆腐"]])):
        assert out["note"].startswith(ALL_BLOCKED.format("不喜歡豆腐")+"；"),out["note"]
        assert "花生" not in out["note"] and "牛肉" not in out["note"]

def test_partial_lists_only_needed_restrictions(env):
    """部分被擋：香菇豆腐與香菇牛肉豆腐都被「不喜歡香菇」擋掉（後者也含牛肉，但不必再說）；花生無關。
    另一道只被牛肉擋掉時，兩個都要說（照設定的先後：過敏、忌口、不喜歡）。"""
    env["add"](("香菇牛肉豆腐",["板豆腐","香菇","牛肉"]))
    member(env,allergens=["花生"],avoid_foods=["牛肉"],dislikes=["香菇"])
    note=chat(env,"我想煮豆腐")["note"]
    assert "；用到板豆腐的另有 2 道因為家人不喜歡香菇（忌口／過敏設定）沒有列出；" in note and "花生" not in note and "牛肉" not in note,note
    env["add"](("牛肉豆腐煲",["板豆腐","牛肉"]))
    note=chat(env,"我想煮豆腐")["note"]
    assert "；用到板豆腐的另有 3 道因為家人忌口牛肉、不喜歡香菇（忌口／過敏設定）沒有列出；" in note and "花生" not in note,note

def test_general_held_sentence_only_relevant(env):
    """較早的說法（沒有主食材，說的不是庫存，例如香菇）：「「香菇」的菜因為家人的忌口或過敏（…）」也只列擋掉它們需要的限制。"""
    env["add"](("香菇牛肉豆腐",["板豆腐","香菇","牛肉"]),("花生香菇",["香菇","花生"]))
    member(env,allergens=["花生"],avoid_foods=["牛肉"],dislikes=["香菇"])
    note=chat(env,"想吃香菇")["note"]
    assert "家人的忌口或過敏（香菇）" in note and "花生" not in note and "牛肉" not in note,note

def recommend_titles(env):
    out=env["call"]("POST","/recipes/recommendations",data={"servings":2,"count":10,"exclude_dislikes":True})
    return {r["title"].rsplit("-",1)[0] for r in out if r["title"].endswith(env["tag"])}

EGG_DISHES={"豆腐蒸蛋","蒸蛋"};PIDAN_DISHES={"皮蛋豆腐","皮蛋拌菜"}

@pytest.mark.parametrize("field",["dislikes","avoid_foods"])
def test_dislike_pidan_keeps_egg_dishes(env,field):
    """不喜歡／忌口只擋那樣食材：不喜歡皮蛋照樣推薦雞蛋的菜，不喜歡雞蛋照樣推薦皮蛋的菜。"""
    member(env,**{field:["皮蛋"]})
    got=recommend_titles(env)
    assert EGG_DISHES<=got and not PIDAN_DISHES&got

@pytest.mark.parametrize("field",["dislikes","avoid_foods"])
def test_dislike_egg_keeps_pidan_dishes(env,field):
    member(env,**{field:["雞蛋"]})
    got=recommend_titles(env)
    assert PIDAN_DISHES<=got and not EGG_DISHES&got

@pytest.mark.parametrize("name",["皮蛋","雞蛋"])
def test_allergen_blocks_every_egg(env,name):
    member(env,allergens=[name])
    assert not (EGG_DISHES|PIDAN_DISHES)&recommend_titles(env)

def test_dislike_tofu_still_blocks_tofu_varieties(env):
    env["add"](("嫩豆腐蒸蛋",["嫩豆腐","雞蛋"]))
    member(env,dislikes=["豆腐"])
    got=recommend_titles(env)
    assert not {"皮蛋豆腐","豆腐蒸蛋","香菇豆腐","嫩豆腐蒸蛋"}&got and {"皮蛋拌菜","蒸蛋"}<=got

def test_note_uses_new_scope(env):
    """說明也照新範圍：不喜歡皮蛋擋掉皮蛋豆腐，用到板豆腐的還有豆腐蒸蛋，所以是「另有」而不是「都」。"""
    member(env,dislikes=["皮蛋"])
    out=chat(env,"我想煮豆腐")
    assert "豆腐蒸蛋" in titles(env,out) and "皮蛋豆腐" not in titles(env,out)
    assert "用到板豆腐的另有 1 道因為家人不喜歡皮蛋（忌口／過敏設定）沒有列出" in out["note"],out["note"]

def test_allergen_beef_keeps_pork_dishes(env):
    """過敏牛肉：牛絞肉、牛肉片的菜不列出；豬絞肉、豬肉片的菜照常推薦（以前「肉絲」「絞肉」讓它們也被擋）。過敏豬肉同理不擋雞腿。"""
    env["add"](("豬絞肉蒸蛋",["豬絞肉","雞蛋"]),("豬肉片炒蛋",["豬肉片","雞蛋"]),("牛絞肉蒸蛋",["牛絞肉","雞蛋"]),
               ("牛肉片炒蛋",["牛肉片","雞蛋"]),("雞腿蒸蛋",["雞腿","雞蛋"]))
    def got():
        out=env["call"]("POST","/recipes/recommendations",data={"servings":2,"count":10,"allow_missing":True})
        return {r["title"].rsplit("-",1)[0] for r in out if r["title"].endswith(env["tag"])}
    member(env,allergens=["牛肉"])
    titles=got()
    assert {"豬絞肉蒸蛋","豬肉片炒蛋","雞腿蒸蛋"}<=titles and not {"牛絞肉蒸蛋","牛肉片炒蛋"}&titles
    member(env,allergens=["豬肉"])   # 第二位家人：現在牛肉、豬肉都過敏
    titles=got()
    assert "雞腿蒸蛋" in titles and not {"豬絞肉蒸蛋","豬肉片炒蛋","牛絞肉蒸蛋","牛肉片炒蛋"}&titles
