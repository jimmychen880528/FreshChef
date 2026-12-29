"""對話裡的飲食限制：聽懂、否定、疊加、延續，以及篩選不能漏掉不能吃的。"""
import pytest
from backend.food_knowledge.domain import diets as d
from backend.recipes.application.chat import Wish, repair, rule_wish, asked_stock

def row(title,*names,steps=(),**more): return {"title":title,"ingredients":[{"name":n} for n in names],"steps":list(steps),"tags":[],"servings":2,**more}
def said(text,history=(),known=()): return d.resolve(text,history,known)[0]

@pytest.mark.parametrize("text,keys",[
    ("我是穆斯林",["halal"]),("我想吃清真的湯",["halal"]),("猶太朋友要來",["kosher"]),("印度教朋友來吃飯",["no_beef"]),("我不吃牛",["no_beef"]),
    ("家裡有孕婦",["pregnant"]),("痛風可以吃什麼",["gout"]),("我有糖尿病",["low_sugar"]),("高血壓，想吃豆腐",["low_salt"]),("乳糖不耐",["dairy_free"]),
    ("不能吃麩質",["gluten_free"]),("不喝酒",["no_alcohol"]),("酒精過敏",["no_alcohol"]),("腎臟病能吃什麼",["kidney"]),("吃海鮮素",["pesc"]),
    ("我是穆斯林不能吃豬肉",["halal","no_pork"]),("不敢吃香菜",["no:香菜"]),("我對蝦、蟹和花生過敏",["allergy:蝦","allergy:蟹","allergy:花生"]),
    ("花生過敏",["allergy:花生"]),("我對酪梨過敏",["allergy:酪梨"]),
    ("我想吃素",["plain"]),("有沒有素食",["plain"]),("不吃肉吃素",["plain"]),("全素晚餐",["vegan"]),("蛋奶素",["ovo_lacto"]),("蛋素",["ovo"]),("奶素",["lacto"]),("五辛素",["allium"]),
    # 沒有限制、或明確說沒有
    ("我不是穆斯林",[]),("我沒有懷孕",[]),("今天不吃素",[]),("葷素都可以",[]),("我對花生不過敏",[]),("我對花粉過敏",[]),("會不會過敏",[]),("味素少一點",[]),
    ("想吃素雞",[]),("可不可以吃牛肉",[]),("能不能做牛肉麵",[]),("不能沒有牛肉",[]),("不要豬肉",[]),("番茄炒蛋",[]),("糖醋排骨",[])])
def test_understand(text,keys): assert said(text)==keys

def test_stack_cancel_and_carry_over():
    assert said("我吃素",["我對花生過敏"],["halal"])==["halal","allergy:花生","plain"]
    assert said("我不是穆斯林",(),["halal","allergy:蝦"])==["allergy:蝦"]        # 取消一種不影響別的
    assert said("改成全素",(),["plain"])==["vegan"]
    assert said("我可以吃牛肉了",["我不能吃牛肉"])==[]
    assert said("想吃牛肉",(),["no_beef"])==["no_beef"]                         # 想吃不等於取消限制
    assert said("可以吃牛肉嗎",(),["no_beef"])==["no_beef"]
    assert said("取消飲食限制",(),["halal","allergy:蝦"])==[]
    assert said("想喝湯",["a"]*5,["halal"])==["halal"]                          # 超過 5 則以後靠前端帶回來的 diets

def test_model_only_tightens_and_needs_a_hint():
    state,off=d.resolve("印尼看護一起吃");d.from_model(["halal"],"印尼看護一起吃",state,off);assert state==["halal"]
    state,off=d.resolve("想喝湯");d.from_model(["halal"],"想喝湯",state,off);assert state==[]
    state,off=d.resolve("我不是穆斯林，不吃牛");d.from_model(["halal"],"我不是穆斯林，不吃牛",state,off);assert state==["no_beef"]

def test_forbidden_food_is_never_a_wish():
    """回歸：以前「不能吃牛肉」「對海鮮過敏」會變成想吃牛肉、海鮮。"""
    for text in ("我不能吃牛肉","不可以吃牛肉","不敢吃牛肉"):
        assert rule_wish(text).keywords_zh==[] and rule_wish(text).avoid==["牛肉"]
        w=repair(Wish(keywords_zh=["牛肉"]),text);assert w.keywords_zh==[] and "牛肉" in w.avoid
    assert rule_wish("可不可以吃牛肉").keywords_zh==["牛肉"]
    for text in ("我對海鮮過敏","我是穆斯林不能吃豬肉"): assert d.without_words(text).strip()==""
    assert "湯" in d.without_words("我對蝦過敏，想喝湯") and "蝦" not in d.without_words("我對蝦過敏，想喝湯")
    assert asked_stock("我不能吃牛肉，想喝湯",[{"id":1,"name":"牛肉片"}])==[]

BLOCK={"halal":("豬絞肉","絞肉","培根","香腸","米酒","味醂","紅酒","高湯","豬油","鴨血","貢丸"),
       "kosher":("豬肉片","蝦仁","花枝","蛤蜊","鰻魚","蠔油","白帶魚"),"no_beef":("牛肉片","牛油","咖哩塊","牛腩"),"no_pork":("排骨","火腿","絞肉"),
       "pregnant":("米酒","旗魚","鮪魚","苜蓿芽"),"gout":("豬肝","雞高湯","乾香菇","牡蠣","啤酒"),"low_sugar":("糖","冰糖","蜂蜜"),
       "gluten_free":("麵粉","醬油","麵包粉","味噌","烏龍麵"),"dairy_free":("奶油","起司粉","鮮奶"),"no_alcohol":("米酒","清酒"),
       "plain":("豬絞肉","蛤蜊","牛肉片","蝦米","柴魚高湯","高湯","蠔油","沙茶醬","魚露","培根","泰式綠咖哩醬"),"jain":("馬鈴薯","雞蛋","大蒜","雞腿"),
       "pesc":("雞腿","豬肉片","雞高湯"),"vegan":("雞蛋","牛奶","青蔥","蜂蜜"),"allium":("雞蛋","牛奶"),"ovo_lacto":("青蔥",),"ovo":("牛奶","青蔥"),"lacto":("雞蛋","青蔥")}
ALLOW={"halal":("牛肉片","雞胸肉","羊肉片","雞高湯","雞絞肉","鮭魚","雞蛋"),"kosher":("牛肉片","鮭魚","奶油"),"no_beef":("牛奶","牛番茄","牛蒡","雞腿","豬肉片"),
       "no_pork":("牛絞肉","雞絞肉","雞高湯"),"pregnant":("鮭魚","雞腿","雞蛋"),"gout":("雞胸肉","板豆腐","雞蛋"),"low_sugar":("牛肉片",),"gluten_free":("白米","玉米","鹽"),
       "dairy_free":("豆漿","椰漿"),"no_alcohol":("烏醋",),"plain":("素雞","素蠔油","雞蛋","牛奶","鮑魚菇","蔬菜高湯","板豆腐"),"jain":("牛奶","高麗菜"),
       "pesc":("鮭魚","蝦仁","柴魚高湯"),"vegan":("板豆腐",),"allium":("青蔥",),"ovo_lacto":("雞蛋","牛奶"),"ovo":("雞蛋",),"lacto":("牛奶",)}
@pytest.mark.parametrize("key",BLOCK)
def test_filters(key):
    for n in BLOCK[key]: assert not d.suits(row("家常菜",n),[key]),(key,n)
    for n in ALLOW[key]: assert d.suits(row("家常菜",n),[key]),(key,n)

def test_recipe_level_checks():
    assert not d.suits(row("奶油雞","雞腿","奶油"),["kosher"])                 # 肉和奶分別可以，同一道不行
    assert not d.suits(row("炒青菜","高麗菜",steps=["起鍋前淋米酒"]),["halal"])   # 只寫在步驟裡
    assert not d.suits(row("炒冬粉","冬粉",safety_text="材料：蝦仁"),["plain"])   # 網路食譜原文
    assert not d.suits(row("Soup","豆腐",needs_translation=True),["halal"])
    assert d.suits(row("魚香茄子","茄子"),["plain"])
    assert not d.suits(row("涼拌豆腐","板豆腐","醬油"),["plain","gluten_free"])   # 疊加時每一種都要符合

def test_allergy_sauces():
    for a,names in (("海鮮",("沙茶醬","蠔油","魚露","柴魚高湯","蛤蜊")),("蝦",("沙茶醬","泰式綠咖哩醬")),("花生",("沙茶醬",)),("黃豆",("醬油",)),("蛋",("美乃滋",))):
        for n in names: assert not d.suits(row("家常菜",n),["allergy:"+a]),(a,n)
        assert d.suits(row("家常菜","高麗菜","鹽"),["allergy:"+a])
    assert said("小麥過敏")==["gluten_free"]

def test_short_food_word_survives_with_a_diet():
    assert repair(Wish(avoid=["魚"]),"，想吃魚").keywords_zh==["魚"]
    assert repair(Wish(avoid=["印尼","辣"]),"和印尼看護一起吃，不要辣").avoid==["辣"]
    assert d.shown(["halal","no_pork"])==["halal"]

def test_sauces_and_broths_in_official_recipes():
    for k,names in (("halal",("XO醬","滷肉湯汁","滷汁","高湯塊","紅糟醬")),("no_pork",("XO醬","滷肉湯汁","高湯塊")),("plain",("滷汁","高湯塊","XO醬")),
                    ("no_alcohol",("紅糟醬",)),("pregnant",("紅糟醬",)),("gluten_free",("烤肉醬","蒜蓉醬","壺底蔭油","粉蒸粉")),("gout",("雞湯塊",))):
        for n in names: assert not d.suits(row("家常菜",n),[k]),(k,n)
    assert d.suits(row("家常菜","素XO醬"),["halal"])

def test_every_diet_has_label_and_note():
    for k in d.KEYS: assert d.label(k) and d.note([k])
    assert "不等於清真認證" in d.note(["halal"]) and "沒有替你篩選" in d.note(["kidney"])
    assert d.valid("allergy:蝦") and not d.valid("keto") and not d.valid("allergy:")
