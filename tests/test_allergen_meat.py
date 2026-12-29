"""過敏：同一種肉照舊整組擋（含品種與加工品），不同的肉不再因為「肉絲」「絞肉」這類通用詞互擋（主管 2026-12-24 核可，不連資料庫）。"""
import pytest
from backend.recipes.domain.rules import conflict, oil_allergy_note

def allergic(text,name):
    return conflict([text],[{"kind":"allergen","name":name}])

@pytest.mark.parametrize("text,name",[
    ("豬絞肉","牛肉"),("豬肉片","牛肉"),("豬肉絲","牛肉"),("豬五花","牛肉"),
    ("雞腿","豬肉"),("雞胸肉","豬肉"),("牛肉片","豬肉"),("牛腩","豬肉"),("雞里肌肉","豬肉"),("牛絞肉","豬肉"),("雞絞肉","豬肉"),
    ("豬絞肉","雞肉"),("豬肉片","雞肉"),("豬絞肉","羊肉"),
    ("牛肉絲炒青椒","豬肉"),("雞里肌肉炒飯","豬肉"),   # 句子裡別種肉的名稱先遮掉
])
def test_other_meat_not_blocked(text,name):
    assert not allergic(text,name)

@pytest.mark.parametrize("text,name",[
    ("牛絞肉","牛肉"),("牛肉片","牛肉"),("牛腱","牛肉"),("牛排","牛肉"),("牛肉絲炒青椒","牛肉"),
    ("豬絞肉","豬肉"),("排骨","豬肉"),("培根","豬肉"),("香腸","豬肉"),("豬油","豬肉"),("豬肉絲炒青椒","豬肉"),("五花肉","豬肉"),
    ("雞腿","雞肉"),("雞絞肉","雞肉"),("雞翅","雞肉"),
    ("絞肉","牛肉"),("肉絲","雞肉"),("瘦肉片","牛肉"),   # 看不出是哪種肉：照舊從嚴擋
    ("豬絞肉","絞肉"),("牛絞肉","絞肉"),               # 過敏只寫「絞肉」：全部照擋
])
def test_same_meat_and_ambiguous_still_blocked(text,name):
    assert allergic(text,name)

@pytest.mark.parametrize("text,name",[
    ("皮蛋","雞蛋"),("鹹蛋","雞蛋"),("雞蛋","皮蛋"),("蛋","皮蛋"),("雞蛋","蛋"),
    ("蝦仁","蝦"),("蝦米","蝦"),("蝦皮","蝦"),("蝦醬","蝦"),
    ("板豆腐","大豆"),("豆漿","大豆"),("豆干","大豆"),("毛豆","大豆"),
    ("起司","牛奶"),("奶油","牛奶"),("花生醬","花生"),
])
def test_eggs_shrimp_soy_dairy_unchanged(text,name):
    assert allergic(text,name)

def test_oil_allergy_note_unchanged():
    assert oil_allergy_note(["食用油"],[{"kind":"allergen","name":"花生"}])=="家庭成員有花生過敏：請確認食用油不是花生油。"
    assert oil_allergy_note(["食用油"],[{"kind":"allergen","name":"牛肉"}]) is None
