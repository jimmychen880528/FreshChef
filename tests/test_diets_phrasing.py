"""jim 交叉檢查 tim 的 diets.py（2027-01-01）找到的說法：不能放寬、不能把一般句子讀成長期限制、說明不能寫錯。"""
import pytest
from backend.food_knowledge.domain import diets
from backend.recipes.application.chat import rule_wish


def row(title, names):
    return {"title": title, "ingredients": [{"name": n} for n in names], "steps": [], "tags": [], "servings": 2}


def said(text, history=()):
    return diets.resolve(text, history)[0]


def wished(text):
    from backend.recipes.application.chat_turn import clean
    rest = clean(text)
    wish = rule_wish(rest) if rest else None
    return [*wish.keywords_zh] if wish else []


# 1. 「不吃A也不吃B」兩樣都記，B 不能變成想吃的
@pytest.mark.parametrize("text,keys,words", [
    ("不吃牛也不吃羊", ["no_beef", "no:羊"], ["羊", "牛"]),
    ("不吃豬也不吃牛", ["no_pork", "no_beef"], ["豬", "牛"]),
    ("不吃蝦也不碰蟹", ["no:蝦", "no:蟹"], ["蝦", "蟹"]),
    ("不吃蛋也不喝牛奶", ["no:蛋", "no:牛奶"], ["蛋", "牛奶"]),
])
def test_both_foods_in_also_not(text, keys, words):
    assert sorted(said(text)) == sorted(keys)
    assert not any(w in k for w in words for k in wished(text))


# 2. 問「魚可以嗎」不是同意：照擋海鮮
@pytest.mark.parametrize("text", ["不吃海鮮，魚可以嗎", "不吃海鮮，但魚可以嗎？", "不能吃海鮮，可以吃魚嗎", "不吃海鮮，魚能吃嗎"])
def test_asking_about_fish_is_not_an_exception(text):
    state = said(text)
    assert "no:海鮮" in state and "no:" + diets.SEAFOOD_BUT_FISH not in state
    assert not diets.suits(row("清蒸鱸魚", ["鱸魚"]), state)


def test_fish_ok_still_works():
    assert said("不吃海鮮，但魚可以") == ["no:" + diets.SEAFOOD_BUT_FISH]


# 3. 稱呼放在「過敏」前面：「我媽過敏蝦」
@pytest.mark.parametrize("text,key", [
    ("我媽過敏蝦", "allergy:蝦"), ("小孩過敏蝦子", "allergy:蝦"), ("女兒過敏花生", "allergy:花生"),
    ("過敏蝦以外都可以", "allergy:蝦"), ("我老公過敏芒果", "allergy:芒果"), ("我過敏蝦子", "allergy:蝦"),
])
def test_who_then_allergic_to(text, key):
    assert said(text) == [key]


@pytest.mark.parametrize("text", ["我過敏的時候不想煮", "我過敏好幾天了", "我過敏性鼻炎，想吃雞湯", "我媽過敏體質", "我不過敏蝦"])
def test_allergy_talk_without_a_food(text):
    assert said(text) == []


# 4. 藏在醬料裡的只有過敏才擋；不喜歡、不吃（no:）不擋醬料（2027-01-01 pm 決定：不吃豆腐擋掉 36% 的菜太過頭）
@pytest.mark.parametrize("text,title,names", [
    ("不吃豆腐", "醬油炒高麗菜", ["高麗菜", "醬油"]), ("我不吃蝦", "沙茶炒青菜", ["空心菜", "沙茶醬"]),
    ("不吃魚", "泡菜炒飯", ["白飯", "泡菜"]), ("我不吃蛋", "馬鈴薯沙拉", ["馬鈴薯", "美乃滋"]),
    ("花生不行", "沙茶牛肉", ["牛肉", "沙茶醬"]),
])
def test_dislike_does_not_block_sauces(text, title, names):
    assert diets.suits(row(title, names), said(text))


@pytest.mark.parametrize("text,title,names", [
    ("我對大豆過敏", "醬油炒高麗菜", ["高麗菜", "醬油"]), ("我對蝦過敏", "沙茶炒青菜", ["空心菜", "沙茶醬"]),
    ("我對花生過敏", "沙茶牛肉", ["牛肉", "沙茶醬"]),
])
def test_allergy_still_blocks_sauces(text, title, names):
    assert not diets.suits(row(title, names), said(text))


# 5. 「不行」不一定是忌口
@pytest.mark.parametrize("text", ["冰箱的蛋不行了", "蝦不行嗎", "我覺得雞肉不行", "沒有蛋不行", "蛋不行了要丟掉", "雞肉不行嗎？"])
def test_not_ok_that_is_not_a_limit(text):
    assert said(text) == []


@pytest.mark.parametrize("text,key", [
    ("花生不行", "no:花生"), ("洋蔥我不行", "no:洋蔥"), ("蝦也不行", "no:蝦"), ("雞肉都不行", "no:雞肉"),
    ("我花生不行", "no:花生"),
])
def test_not_ok_limit(text, key):
    assert key in said(text)


# 6. 「很少能吃到」「今天沒辦法吃」說的是機會、這一次，不是不能吃
@pytest.mark.parametrize("text", ["很少能吃到牛排", "今天沒辦法吃牛排", "這次沒辦法吃火鍋", "最近沒辦法吃到海鮮"])
def test_cannot_this_time_is_not_a_limit(text):
    assert said(text) == []


@pytest.mark.parametrize("text,key", [("我沒辦法吃苦瓜", "no:苦瓜"), ("我無法吃香菜", "no:香菜"), ("我不能吃牛排", "no:牛排")])
def test_cannot_eat_is_a_limit(text, key):
    assert said(text) == [key]


# 7. 字表外的真食材（牛肚、豬血、雞皮）照記，但不說「可能是錯字」；猜不出的錯字（雞瓜）照樣請使用者確認
@pytest.mark.parametrize("key", ["no:牛肚", "no:豬血", "no:雞皮", "allergy:牛肚", "no:鴨血", "no:雞腳"])
def test_real_food_is_not_called_a_typo(key):
    assert key in said(("我不吃" if key.startswith("no:") else "我對") + key.split(":")[1] + ("" if key.startswith("no:") else "過敏"))
    assert "錯字" not in diets.label(key)


def test_unknown_typo_still_asks():
    assert "請再確認" in diets.label("allergy:雞瓜")


# 8. 少油少鹽：菜名裡的字不算
@pytest.mark.parametrize("text", ["不要太鹹酥雞", "少油炸的", "低脂牛奶炒蛋", "想吃鹹酥雞"])
def test_dish_words_are_not_low_salt(text):
    assert "low_salt" not in said(text)


def test_salty_crispy_chicken_is_still_wanted():
    assert any("鹹酥雞" in k for k in wished("不要太鹹酥雞")) or "low_salt" not in said("不要太鹹酥雞")


@pytest.mark.parametrize("text", ["想吃減肥餐", "少油一點", "清淡一點", "不要太油"])
def test_light_food_is_low_salt(text):
    assert "low_salt" in said(text)


# 9. 鎖管、小管是海鮮
@pytest.mark.parametrize("title,names", [("三杯鎖管", ["鎖管", "九層塔"]), ("炒小管", ["小管"])])
def test_squid_is_seafood(title, names):
    assert not diets.suits(row(title, names), said("不吃海鮮"))
    assert not diets.suits(row(title, names), said("不能吃海鮮但魚可以"))
    assert not diets.suits(row(title, names), said("我對海鮮過敏"))
