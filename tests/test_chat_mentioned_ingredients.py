"""對話裡說要用的庫存（asked_stock）與優先食材的排序（不連資料庫）。"""
import pytest
from backend.recipes.application.chat import asked_stock
from backend.recipes.application.candidates import priority_ids, priority_foods
from backend.recipes.application.rerank import rule_reason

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

def recipe(*rows,**kw):
    return {"title":"菜","tool_ids":[],"ingredients":[{"ingredient_id":i,"name":n,"available":a} for n,i,a in rows],"warnings":[],**kw}

def test_priority_ids_cover_all_batches_of_the_food():
    foods=[{"id":1,"name":"鮭魚"},{"id":2,"name":"三文魚"},{"id":3,"name":"雞蛋"}]
    assert priority_ids(foods,{"ingredient_ids":[2]})=={1,2}      # 食譜連到最早到期的那一批，同一種都算
    assert priority_ids(foods,{})==set() and priority_ids(foods,{"ingredient_ids":[]})==set()

def test_priority_foods_group_batches_by_food():
    """用到幾種主食材用標準名算：同一種食材的兩批（鮭魚、三文魚）只算一種。"""
    foods=[{"id":1,"name":"鮭魚"},{"id":2,"name":"三文魚"},{"id":3,"name":"雞蛋"},{"id":4,"name":"板豆腐"}]
    got=priority_foods(foods,{"ingredient_ids":[2,4]})
    assert set(got)=={1,2,4} and got[1]==got[2]!=got[4]

def test_reason_has_no_unticked_wording():
    assert rule_reason(recipe(("雞蛋",1,True),("松露",None,False)),{})=="還缺 1 樣：松露"
    assert rule_reason(recipe(("雞蛋",1,True)),{})=="食材齊全"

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
