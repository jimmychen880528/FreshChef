"""對話推薦（不開 AI）讀口語：除了／以外、後置的不要、少辣、換一個、接話（2026-12-31 口語盤點 #8～#16）。"""
import pytest
from backend.recipes.application.chat import MORE, Wish, carry, chooser, remember, rule_wish
from backend.recipes.application.chat_turn import clean


def said(message, history=()):
    wish = rule_wish(message)
    if wish is not None and history:
        wish = carry(wish, message, list(history))
    return (wish.keywords_zh, wish.avoid, wish.max_minutes) if wish else None


# #8～#10：X 是不要的，不是想吃的
@pytest.mark.parametrize("message,avoid", [
    ("除了牛肉都可以", "牛肉"), ("牛肉以外都行", "牛肉"), ("除了牛肉以外都可以", "牛肉"), ("什麼都吃，除了羊肉", "羊肉"),
    ("洋蔥我不行", "洋蔥"), ("紅蘿蔔就免了", "紅蘿蔔"), ("洋蔥不要", "洋蔥"), ("香菜真的不行", "香菜"),
])
def test_except_and_trailing_no_are_avoided(message, avoid):
    keywords, avoided, _ = said(message)
    assert avoid in avoided and avoid not in keywords


def test_except_keeps_the_broader_food_from_before():
    assert said("鮭魚以外的", ["想吃魚"]) == (["魚"], ["鮭魚"], None)


# 「除了X（以外）」後面接「還、也、要、再」：兩個都要，X 不是不要的
@pytest.mark.parametrize("message", ["除了雞肉還想吃牛肉", "除了雞肉以外還想吃牛肉", "除了雞肉還要牛肉", "除了雞肉也要牛肉",
                                     "除了雞肉，還想吃牛肉", "雞肉以外還要牛肉", "除了雞肉之外再來點牛肉"])
def test_besides_x_also_y_wants_both(message):
    keywords, avoided, _ = said(message)
    assert {"雞肉", "牛肉"} <= set(keywords) and not avoided


# #11：少辣、微辣不是想吃辣
@pytest.mark.parametrize("message", ["少辣", "微辣", "我要微辣", "微辣就好", "我想吃牛肉，少辣", "不要太辣哦"])
def test_mild_spicy_means_no_spicy(message):
    keywords, avoided, _ = said(message)
    assert "辣" in avoided and not any("辣" in k for k in keywords)


# 只認「少辣」「微辣」：「一點辣」是想吃辣，「小辣椒」「微辣椒」是食材
@pytest.mark.parametrize("message,want", [("想吃一點辣的", "辣"), ("小辣椒炒肉", "小辣椒"), ("微辣椒炒蛋", "辣椒")])
def test_a_little_spicy_and_chili_are_not_no_spicy(message, want):
    keywords, avoided, _ = said(message)
    assert want in keywords and "辣" not in avoided


def test_mild_spicy_is_fine_is_not_a_condition():
    assert said("微辣也可以") is None


# 每個「不要」各自成一個字，不會變成「不要牛肉」；也不截成 5 個
def test_each_no_is_its_own_word_and_none_are_dropped():
    _, avoided, _ = said("不要雞肉、不要牛肉、不要蝦、不要蛋、不要香菜、不要豬肉")
    assert avoided == ["雞肉", "牛肉", "蝦", "蛋", "香菜", "豬肉"]
    history = ["不要雞肉", "不要牛肉", "不要蝦", "不要蛋", "不要香菜"]
    assert set(remember(rule_wish("也不要豬肉"), "也不要豬肉", history).avoid) == {"豬肉", *(h[2:] for h in history)}


def test_six_avoids_still_filter():
    rows = [{"title": t, "tags": [], "steps": [], "ingredients": [{"name": t}]} for t in ("香菜", "豆腐")]
    assert [r["title"] for r in chooser(Wish.model_construct(avoid=["雞肉", "牛肉", "蝦", "蛋", "辣", "香菜"]))(rows)] == ["豆腐"]


# #12～#13：換一個＝換一批，延續上一句
@pytest.mark.parametrize("message", ["換一個", "再推薦別的", "還有別的嗎", "其他的呢", "有沒有其他的", "換一批", "換"])
def test_asks_for_more(message):
    assert MORE.match(message) and clean(message) == ""


@pytest.mark.parametrize("message", ["推薦", "換雞肉", "再推薦雞肉的", "其他人要有肉", "一個人吃"])
def test_not_asking_for_more(message):
    assert not MORE.match(message)


# #14～#15：接話時保留上一句想吃的
def test_that_one_without_spicy_keeps_beef():
    keywords, avoided, _ = said("剛剛那個不要辣", ["想吃辣的牛肉"])
    assert keywords == ["牛肉"] and avoided == ["辣"]


def test_not_so_long_keeps_soup_and_sets_a_time_limit():
    assert said("那有沒有不用煮那麼久的", ["想喝湯"]) == (["湯"], [], 30)


# tim 補的兩句（#11）：問句尾巴不是不要的東西；「太辣不行」不是想吃辣
@pytest.mark.parametrize("message", ["這道可以不要辣嗎", "可以不要放辣嗎", "不要辣好嗎", "太辣不行", "太辣我不行", "太辣的受不了"])
def test_no_spicy_questions_and_too_spicy(message):
    keywords, avoided, _ = said(message)
    assert avoided == ["辣"] and not any("辣" in k for k in keywords)
