"""珠蔥＝青蔥（同義詞）；鮪魚罐頭↔鮪魚、甜椒↔青椒可以代替（不是同一種）：庫存能滿足食譜但要告訴使用者，忌口兩邊都擋，不連鎖。"""
import pytest
from backend.food_knowledge.domain.synonyms import same_food, substitute, substitute_map
from backend.recipes.domain.rules import conflict
from backend.recipes.application.validation import catalog_recipes
from backend.recipes.application.chat import asked_stock
from backend.recipes.application.candidates import priority_ids
from backend.recipes.application.rerank import rule_reason

DATA={"servings":2,"exclude_dislikes":True,"allow_missing":True,"difficulty":"all"}

def recipe_for(name,stock,restrictions=()):
    row={"title":f"{name}料理","difficulty":"easy","minutes":10,"servings":2,"tags":[],"steps":[f"{name}炒熟"],
         "required_kitchenware":[],"ingredients":[{"name":name,"quantity":1,"unit":"份"},{"name":"松露","quantity":1,"unit":"份"}]}
    foods=[{"id":n,"name":s,"expiry_date":None} for n,s in enumerate(stock,1)]
    out=catalog_recipes([row],DATA,foods,[],list(restrictions),require_stock=False)
    return out[0] if out else None

def test_green_onion_is_plain_synonym():
    assert same_food("珠蔥","青蔥") and same_food("珠蔥","蔥")
    r=recipe_for("蔥",["珠蔥"])
    food=r["ingredients"][0]
    assert food["available"] and food["ingredient_id"]==1 and food["name"]=="珠蔥" and "substitute" not in food
    assert not any("代替" in w for w in r["warnings"])

@pytest.mark.parametrize("stock,wanted",[("鮪魚罐頭","鮪魚"),("鮪魚","鮪魚罐頭"),("甜椒","青椒"),("青椒","甜椒"),("紅甜椒","青椒")])
def test_substitute_both_directions(stock,wanted):
    r=recipe_for(wanted,[stock])
    food=r["ingredients"][0]
    # 名稱保留食譜寫的（步驟讀得通）、ingredient_id 是庫存那一批（完成料理扣得到）、算有（分組與排序同一般命中）
    assert (food["name"],food["ingredient_id"],food["available"],food["substitute"])==(wanted,1,True,stock)
    assert f"可用{stock}代替{wanted}，份量與味道請自行調整。" in r["warnings"]
    assert rule_reason(r,{})==f"還缺 1 樣：松露；{wanted}用{stock}代替"

def test_same_food_preferred_over_substitute():
    food=recipe_for("鮪魚",["鮪魚罐頭","鮪魚"])["ingredients"][0]
    assert food["ingredient_id"]==2 and "substitute" not in food

def test_no_cascade():
    table=substitute_map((("甲","乙"),("乙","丙")))
    assert substitute("甲","乙",table) and substitute("乙","丙",table) and not substitute("甲","丙",table)
    assert not substitute("鮪魚罐頭","青椒") and not substitute("甜椒","辣椒") and not substitute("鮪魚","鮪魚")
    assert recipe_for("辣椒",["甜椒"])["ingredients"][0]["available"] is False

@pytest.mark.parametrize("a,b",[("芹菜","西洋芹"),("檸檬","檸檬汁")])
def test_unchanged_pairs(a,b):
    assert not same_food(a,b) and not substitute(a,b) and not substitute(b,a)
    food=recipe_for(b,[a])["ingredients"][0]
    assert food["ingredient_id"] is None and "substitute" not in food   # 檸檬汁是常備調味料，本來就算有，但不會扣到檸檬

@pytest.mark.parametrize("limit,dish",[("鮪魚","鮪魚罐頭"),("鮪魚罐頭","鮪魚"),("甜椒","青椒"),("青椒","甜椒")])
def test_restriction_blocks_both_names(limit,dish):
    for kind in ("allergen","avoid"):
        rule=[{"kind":kind,"name":limit}]
        assert conflict([dish],rule)
        assert recipe_for(dish,[dish],rule) is None   # 食譜寫哪一個都擋
        assert recipe_for(dish,[limit],rule) is None  # 也不會拿被擋的那個去代替

def test_chat_adds_substitute():
    stock=[{"id":1,"name":"鮪魚罐頭"},{"id":2,"name":"甜椒"},{"id":3,"name":"雞蛋"}]
    via={}
    assert asked_stock("我想煮鮪魚",stock,via=via)==[1] and via=={1:"鮪魚"}
    via={}
    assert asked_stock("青椒炒蛋",stock,via=via)==[2,3] and via=={2:"青椒"}
    assert asked_stock("不要鮪魚",stock)==[] and asked_stock("想煮鮪魚",stock,avoid=["鮪魚"])==[]
    via={}   # 同一種的有庫存時不拿代替的
    assert asked_stock("想煮鮪魚",[*stock,{"id":4,"name":"鮪魚"}],via=via)==[4] and via=={}

def test_substitute_counts_as_priority():
    """對話說「鮪魚」、用鮪魚罐頭代替：罐頭那一批是優先食材，食譜的「鮪魚」連到它，所以這道菜排前面。"""
    r=recipe_for("鮪魚",["鮪魚罐頭"])
    assert r["ingredients"][0]["ingredient_id"] in priority_ids([{"id":1,"name":"鮪魚罐頭"}],{"ingredient_ids":[1]})
