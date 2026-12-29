"""不喜歡／忌口只擋那樣食材本身、同義詞與它自己的品種；過敏照舊整類擋（主管 2026-12-24 決定，不連資料庫）。"""
import pytest
from backend.recipes.domain.rules import conflict

def hit(text,kind,name):
    return conflict([text],[{"kind":kind,"name":name}])

@pytest.mark.parametrize("kind",["dislike","avoid"])
@pytest.mark.parametrize("text,name,want",[
    # 蛋：兩個方向都不互擋；寫「蛋」＝所有蛋
    ("皮蛋","雞蛋",False),("鹹蛋","雞蛋",False),("鴨蛋","雞蛋",False),("鵪鶉蛋","雞蛋",False),("皮蛋豆腐","雞蛋",False),("鹹蛋黃","雞蛋",False),
    ("雞蛋","皮蛋",False),("番茄炒蛋","皮蛋",False),("把蛋打散","皮蛋",False),
    ("雞蛋","雞蛋",True),("把蛋打散","雞蛋",True),("蒸蛋","雞蛋",True),("蛋黃","雞蛋",True),("美乃滋","雞蛋",True),
    ("皮蛋","皮蛋",True),("皮蛋","蛋",True),("雞蛋","蛋",True),
    # 豆腐：品種照擋；同是黃豆做的、原料不擋
    ("板豆腐","豆腐",True),("嫩豆腐","豆腐",True),("凍豆腐","豆腐",True),("豆腐","板豆腐",True),
    ("豆漿","豆腐",False),("黃豆","豆腐",False),("豆干","豆腐",False),("板豆腐","豆漿",False),
    # 番茄：大類擋品種，品種不擋別的品種
    ("小番茄","番茄",True),("牛番茄","番茄",True),("小番茄","牛番茄",False),("番茄","牛番茄",True),("番茄","西紅柿",True),
    # 蝦：蝦仁＝蝦，蝦米是蝦做的照擋；別種蝦（泰國蝦）不擋蝦仁
    ("蝦米","蝦",True),("草蝦","蝦仁",True),("蝦米","蝦仁",True),("蝦仁","泰國蝦",False),("蝦仁","蝦醬",False),
    # 肉：絞肉是同一種肉；不同肉不互擋（以前「肉絲」「絞肉」讓牛肉擋到豬肉）
    ("牛絞肉","牛肉",True),("雞絞肉","雞肉",True),("豬絞肉","牛肉",False),("豬肉絲","雞肉",False),("雞腿","豬肉",False),("牛肉片","豬肉",False),
    ("排骨","豬肉",True),("培根","豬肉",True),("食用油","豬肉",False),
    # 用它做的東西照擋，反過來不擋
    ("起司","牛奶",True),("牛奶","起司",False),("芝麻","香油",False),("辣椒醬","辣椒",True),("辣椒醬","紅辣椒",True),("辣椒","辣椒醬",False),
    # 可以代替的：不喜歡鮪魚也不吃鮪魚罐頭（反之亦然）
    ("鮪魚罐頭","鮪魚",True),("鮪魚","鮪魚罐頭",True),("甜椒","青椒",True),
    # 既有的放寬照舊
    ("洋蔥","青蔥",False),("蔥花","青蔥",True),
])
def test_dislike_and_avoid_scope(kind,text,name,want):
    assert hit(text,kind,name) is want

@pytest.mark.parametrize("text,name",[("皮蛋","雞蛋"),("鹹蛋","雞蛋"),("雞蛋","皮蛋"),("蛋","皮蛋"),("小番茄","牛番茄"),
                                      ("豆漿","豆腐"),("牛絞肉","牛肉"),("蝦醬","蝦")])
def test_allergen_still_group_wide(text,name):
    """過敏寧可多擋：過敏皮蛋也擋食材寫「雞蛋」「蛋」的菜，過敏雞蛋擋皮蛋鹹蛋（只看步驟文字的「把蛋打散」照舊不算）。"""
    assert hit(text,"allergen",name)
