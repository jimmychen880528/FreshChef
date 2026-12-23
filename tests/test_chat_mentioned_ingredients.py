"""對話裡說要用的庫存（asked_stock）與「冰箱有、這次沒勾」的標記與理由（不連資料庫）。"""
import pytest
from backend.recipe_chat import asked_stock
from backend.recipes import mark_unselected
from backend.llm_rerank import rule_reason

# chef 示範帳號的庫存品名（scripts 種子清單）
CHEF_STOCK=("雞蛋 板豆腐 豆漿 豬絞肉 雞腿 培根 牛肉片 鮭魚 蝦仁 牛番茄 小番茄 高麗菜 大白菜 茄子 紅蘿蔔 白蘿蔔 甜椒 西洋芹 青蔥 九層塔 "
            "香菜 辣椒 檸檬 洋蔥 大蒜 老薑 馬鈴薯 白米 麵粉 鹽 糖 食用油 醬油 米酒 黑胡椒 香油 太白粉 橄欖油 蠔油 白醋 味醂 魚露 白芝麻 "
            "奶油 咖哩粉 味噌 番茄醬 鮪魚罐頭").split()
# 刻意不自動勾的：一個字的常備調味料（「糖醋」「鹽酥雞」的糖、鹽不是要用它煮）。
SKIPPED=("鹽","糖")
STOCK=[{"id":n,"name":name} for n,name in enumerate(CHEF_STOCK,1)]
ID={f["name"]:f["id"] for f in STOCK}

def names(message,**kw):
    return [CHEF_STOCK[i-1] for i in asked_stock(message,STOCK,**kw)]

@pytest.mark.parametrize("name",[n for n in CHEF_STOCK if n not in SKIPPED])
def test_every_stock_name(name):
    assert names(f"我想煮{name}")==[name]

@pytest.mark.parametrize("name",SKIPPED)
def test_single_char_seasonings_not_added(name):
    assert names(f"我想煮{name}")==[]

@pytest.mark.parametrize("message,want",[
    ("今天我想煮鮭魚，家裡有5個人，幫我推薦7道食譜",["鮭魚"]),
    ("想煮豬肉",["豬絞肉"]),("想用三文魚",["鮭魚"]),
    ("番茄可以做什麼",["牛番茄","小番茄"]),("番茄炒蛋",["雞蛋","牛番茄","小番茄"]),
    ("想吃蔥爆牛肉",["牛肉片","青蔥"]),("想煮白菜",["大白菜"]),("想煮蝦",["蝦仁"]),("蒜泥白肉",["大蒜"]),
    ("想吃雞肉絲",["雞腿"]),               # 先認長的「雞肉絲」，不會再被認成豬肉的「肉絲」
    ("洋蔥炒蛋",["雞蛋","洋蔥"]),           # 洋蔥不是青蔥
    ("番茄醬炒飯",["番茄醬"]),              # 番茄醬不是番茄
    ("蝦米炒高麗菜",["高麗菜"]),            # 蝦米不是蝦仁
    ("想用醬油",["醬油"]),                  # 兩個字以上的調味料說出全名才算
])
def test_synonyms_and_lookalikes(message,want):
    assert names(message)==want

@pytest.mark.parametrize("message",["想吃肉","想吃海鮮","來點蔬菜","想吃魚","糖醋排骨","鹽酥雞","想吃雞"])
def test_generic_words_add_nothing(message):
    assert names(message)==[]

@pytest.mark.parametrize("message",["我不想吃鮭魚","不要豬肉，想吃雞","不要鮭魚跟蝦仁","昨天吃了鮭魚，今天隨便"])
def test_negated_or_past_not_added(message):
    assert names(message)==[]

def test_negation_keeps_the_rest():
    assert names("不要豬肉，想煮豆腐")==["板豆腐"]

def test_llm_keywords_and_avoid():
    # AI 的關鍵字只有這句話說到時才用（會合併 history）；AI 的 avoid 一定不加
    assert names("換成豆腐",keywords=["鮭魚","豆腐"])==["板豆腐"]
    assert names("想用三文魚",keywords=["鮭魚"])==["鮭魚"]
    assert names("想煮鮭魚",avoid=["鮭魚"])==[]
    assert names("番茄料理",avoid=["小番茄"])==["牛番茄"]

def recipe(*rows):
    return {"ingredients":[{"ingredient_id":i,"name":n,"available":a} for n,i,a in rows],"warnings":[]}

def test_mark_and_reason():
    r=recipe(("雞蛋",1,True),("鮭魚",None,False),("松露",None,False))
    marked=mark_unselected(r,[{"id":8,"name":"三文魚"}])   # 同義詞也算
    flags=[i.get("in_stock_unselected",False) for i in marked["ingredients"]]
    assert flags==[False,True,False] and [i["available"] for i in marked["ingredients"]]==[True,False,False]
    assert rule_reason(marked,{})=="還缺 1 樣：松露；鮭魚冰箱有但這次沒勾"
    only=mark_unselected(recipe(("雞蛋",1,True),("鮭魚",None,False)),[{"id":8,"name":"鮭魚"}])
    assert rule_reason(only,{})=="鮭魚冰箱有但這次沒勾"   # 不說「食材齊全」，也不說缺
    assert rule_reason(r,{})=="還缺 2 樣：鮭魚、松露"       # 沒標記時照舊
    assert mark_unselected(r,[])==r

@pytest.mark.parametrize("message,keywords,want",[
    ("我想煮牛番茄",["番茄"],["牛番茄"]),     # 指名品種：AI 回大類「番茄」也只加牛番茄（實測 Qwen）
    ("我想煮牛番茄",[],["牛番茄"]),
    ("我想煮小番茄",["番茄"],["小番茄"]),
    ("我想煮番茄",["番茄"],["牛番茄","小番茄"]), # 只說大類：兩個品種都加
    ("我想煮番茄",[],["牛番茄","小番茄"]),
    ("牛番茄和小番茄",["番茄"],["牛番茄","小番茄"]),
    ("我想煮大白菜",["白菜"],["大白菜"]),
])
def test_exact_variety_vs_general_word(message,keywords,want):
    assert names(message,keywords=keywords)==want
