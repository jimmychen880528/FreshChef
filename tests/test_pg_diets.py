"""隔離 PostgreSQL（只允許 5434/freshchef_test）：對話說的飲食限制，指名、一般推薦與補滿道數的菜都要符合，而且不存進資料庫。"""
import json
from sqlalchemy import text
from backend.kernel.db import transaction
from test_pg_chat_blocked_main import env,chat,pytestmark   # 同一套隔離環境（AI 關閉）

def add(env):
    env["add"](("肉末豆腐",["板豆腐","豬絞肉"]),("豆腐蛤蜊湯",["板豆腐","蛤蜊"]),("豆腐牛肉",["板豆腐","牛肉片"]),("米酒雞",["雞腿","米酒"]),
               ("高湯豆腐",["板豆腐","高湯"]),("涼拌豆腐",["板豆腐","鹽"]),("烤雞腿",["雞腿","鹽"]))
def names(r): return {i["name"] for i in r["ingredients"]}
def none_of(out,*bad):
    assert out["recipes"]
    for r in out["recipes"]: assert not set(bad)&names(r),r["title"]

def test_restrictions_hold_everywhere(env):
    add(env)
    for m in ("我想吃素","有什麼素食料理","吃素，想吃豆腐","吃素，想吃佛跳牆"): none_of(chat(env,m,count=10),"豬絞肉","蛤蜊","牛肉片","高湯","雞腿")
    for m in ("我是穆斯林","清真的豆腐料理","我是穆斯林不能吃豬肉"): none_of(chat(env,m,count=10),"豬絞肉","高湯","米酒")
    none_of(chat(env,"我不能吃牛肉",count=10),"牛肉片")
    none_of(chat(env,"我對海鮮過敏，想吃豆腐",count=10),"蛤蜊")
    out=chat(env,"我對蛋過敏",count=10);none_of(out,"雞蛋","皮蛋");assert out["diets"]==["allergy:蛋"] and "對蛋過敏" in out["understood"]
    none_of(chat(env,"清真，不能吃牛，想吃豆腐",count=10,exclude_dislikes=False),"豬絞肉","高湯","牛肉片")   # 和「排除忌口」開關無關

def test_carry_over_cancel_and_validation(env):
    add(env)
    first=chat(env,"我是穆斯林",count=10);assert first["diets"]==["halal"]
    none_of(chat(env,"想吃豆腐",count=10,diets=first["diets"],history=["想吃豆腐"]*5),"豬絞肉","高湯")   # 超過 5 則仍記得
    out=chat(env,"我吃素",count=10,history=["想吃豆腐"]);none_of(out,"豬絞肉");assert "豆腐" in out["understood"]
    out=chat(env,"我不是穆斯林，想吃豆腐",count=10,diets=["halal"]);assert out["diets"]==[]
    assert any("豬絞肉" in names(r) for r in out["recipes"])
    env["call"]("POST","/recipes/chat",400,{"servings":2,"message":"湯","diets":["keto"]})

def test_not_stored(env):
    add(env);chat(env,"我是穆斯林，懷孕了，對蝦過敏")
    with transaction() as s: saved=list(s.scalars(text("SELECT request_json FROM recipe_recommendations")))
    assert saved and not any(w in json.dumps(saved,ensure_ascii=False) for w in ("halal","pregnant","allergy","diets"))
