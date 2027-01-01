"""對話推薦讀口語（2027-01-01 口語盤點 #17、#19、#20、#25、#27～#31）：時間、只有某些廚具、錯字、可以缺料、說明顯示。"""
import pytest
from backend.recipes.application.chat import (
    amounts, carry, fix_typos, keep_time, missing_ok, one_pot, rule_wish, stock_only, tools_only, typo_of,
    without_amounts, without_stock_words, Wish,
)
from backend.recipes.application.chat_turn import clean
from backend.assistant.domain.routing import restore
from backend.food_knowledge.api import KITCHENWARE, known_names


def minutes(message, history=()):
    wish = rule_wish(clean(message))
    if wish is not None and history:
        wish = carry(wish, message, list(history))
    return wish and (wish.max_minutes, wish.keywords_zh)


# #17：說了時間（中文數字、幾個小時）或「快一點、懶得煮」→ 時間上限；模糊的說法當成 20 分鐘，不變成「快一」「懶得」這類關鍵字
@pytest.mark.parametrize("message,limit", [
    ("快一點的", 20), ("十分鐘就能吃", 10), ("懶得煮", 20), ("今天好累不想花時間", 20), ("下班很晚了簡單弄", 20),
    ("半小時搞定的", 30), ("二十五分鐘內", 25), ("十五分鐘", 15), ("兩個小時", 120), ("一個半小時內", 90), ("1小時", 60),
    ("趕時間", 20), ("沒什麼時間", 20),
])
def test_time_phrases_become_a_time_limit(message, limit):
    assert minutes(message) == (limit, [])


@pytest.mark.parametrize("message,limit,keywords", [
    ("想吃快炒", None, ["炒"]), ("今天晚餐想吃雞肉", None, ["雞肉"]), ("二十五分鐘內的雞肉", 25, ["雞肉"]), ("很快樂", None, ["很快樂"]),
])
def test_time_words_leave_other_words_alone(message, limit, keywords):
    wish = rule_wish(message)
    assert (wish.max_minutes, wish.keywords_zh) == (limit, keywords)  # 「快炒」不是趕時間，「晚餐」不是下班很晚


# 「剩 15 分鐘」→「要熱的」：時間上限延續到下一句；說「算了」「不趕了」就不延續
def test_time_limit_carries_to_the_next_turn():
    assert keep_time(Wish(), "要熱的", ["剩 15 分鐘"]).max_minutes == 15
    assert minutes("想吃雞肉", ["剩 15 分鐘"]) == (15, ["雞肉"])
    assert minutes("想吃雞肉", ["剩 15 分鐘", "想喝湯"]) == (15, ["雞肉"])
    assert minutes("10 分鐘內", ["剩 15 分鐘"]) == (10, [])  # 這次說的時間為準


@pytest.mark.parametrize("vague", ["快一點的", "懶得煮", "簡單弄", "今天好累不想花時間"])
def test_vague_time_is_only_for_that_turn(vague):
    assert minutes(vague) == (20, [])
    assert minutes("想吃雞肉", [vague]) == (None, ["雞肉"])
    assert minutes("想吃雞肉", [f"{vague}，15分鐘內"]) == (15, ["雞肉"])  # 同一句說了幾分鐘的照樣延續


@pytest.mark.parametrize("message,keywords", [("簡單煮個湯", ["湯"]), ("想簡單做個蛋餅", None)])
def test_simple_dish_is_not_hurry(message, keywords):
    wish = rule_wish(message)
    assert wish.max_minutes is None and (keywords is None or wish.keywords_zh == keywords)


@pytest.mark.parametrize("message,history", [
    ("算了，想吃雞肉", ["剩 15 分鐘"]), ("想吃雞肉", ["剩 15 分鐘", "算了"]), ("不趕了，想吃雞肉", ["剩 15 分鐘"]),
    ("想吃雞肉", ["剩 15 分鐘", "時間很多了"]), ("想吃雞肉", ["想喝湯"]),
])
def test_time_limit_stops_after_never_mind(message, history):
    assert minutes(message, history)[0] is None


# #19、#20：「只有電鍋」是這次的廚具限制；「不想洗太多鍋子」偏好一鍋到底；都不是菜名
@pytest.mark.parametrize("message,said,tools", [
    ("只有電鍋", ["電鍋"], ["電鍋"]), ("家裡只有電鍋跟微波爐", ["電鍋", "微波爐"], ["電鍋", "微波爐"]),
    ("宿舍只有快煮鍋", ["快煮鍋"], ["湯鍋"]), ("我只能用電子鍋和氣炸鍋", ["電子鍋", "氣炸鍋"], ["電鍋", "氣炸鍋"]),
])
def test_only_these_tools(message, said, tools):
    assert tools_only(message) == (said, tools) and without_stock_words(message) == ""


def test_only_tools_carries_until_never_mind():
    assert tools_only("想吃雞肉", ["只有電鍋"]) == (["電鍋"], ["電鍋"])
    assert tools_only("想吃雞肉", ["只有電鍋", "算了"]) is None
    assert tools_only("家裡只有電鍋，想吃雞肉") and without_stock_words("家裡只有電鍋，想吃雞肉") == "想吃雞肉"


@pytest.mark.parametrize("message", ["想用電鍋煮", "電鍋可以做什麼", "我有烤箱", "沒有烤箱", "只有雞肉",
                                     "我不是只有電鍋，還有炒鍋", "以前只有電鍋，現在有炒鍋了", "之前家裡只有電鍋"])
def test_mentioning_a_tool_is_not_only_tools(message):
    assert tools_only(message) is None


def test_not_only_tools_is_not_stripped():
    assert without_stock_words("我不是只有電鍋，還有炒鍋") == "我不是只有電鍋，還有炒鍋"


@pytest.mark.parametrize("later", ["借到炒鍋了", "現在有炒鍋了", "買了烤箱", "炒鍋修好了", "可以用烤箱了"])
def test_getting_another_tool_stops_only_tools(later):
    assert tools_only("想吃雞肉", ["只有電鍋", later]) is None and tools_only(later, ["只有電鍋"]) is None
    assert without_stock_words(later) == ""  # 不是菜名


@pytest.mark.parametrize("message", ["不想洗太多鍋子", "懶得洗鍋子", "一鍋到底的"])
def test_one_pot(message):
    assert one_pot(message) and without_stock_words(message) == ""


@pytest.mark.parametrize("message", ["想吃火鍋", "不想洗菜", "鍋子壞了"])
def test_not_one_pot(message):
    assert not one_pot(message)


# #25：錯字和小幫手同一套檢查；兩個字的要是常見同音錯字；說不要、過敏的那段不改
@pytest.mark.parametrize("message,fixed,pairs", [
    ("想吃雞旦", "想吃雞蛋", [("雞旦", "雞蛋")]), ("高力菜怎麼煮", "高麗菜怎麼煮", [("高力菜", "高麗菜")]),
    ("雞旦炒飯", "雞蛋炒飯", [("雞旦", "雞蛋")]), ("想吃洋聰炒蛋", "想吃洋蔥炒蛋", [("洋聰", "洋蔥")]), ("雞退", "雞腿", [("雞退", "雞腿")]),
])
def test_typos_are_fixed(message, fixed, pairs):
    assert fix_typos(message) == (fixed, pairs)
    assert rule_wish(fixed) is not None


@pytest.mark.parametrize("message", [
    "我對雞旦過敏", "不要雞旦", "雞旦不行", "高麗菜捲", "虱目魚粥", "炒干絲", "蘿蔔湯", "瘦肉粥", "炒珍菇", "雞肉飯", "元旦想吃牛肉麵",
    "巧克力", "想吃雞肉", "牛柔",  # 牛柔：柔→肉 在同音表，但「牛乳」「牛排」不是同音，只有牛肉一個候選才改（這裡確認）
])
def test_words_that_are_not_fixed(message):
    if message == "牛柔":
        assert fix_typos(message) == ("牛肉", [("牛柔", "牛肉")])
        return
    assert fix_typos(message) == (message, [])


def test_same_check_as_the_assistant():
    words = (*KITCHENWARE, *known_names())
    assert restore("高力菜", words) == "高麗菜" == typo_of("高力菜")
    assert restore("吵鍋", words) == "炒鍋" == typo_of("吵鍋")  # 炒鍋、湯鍋、電鍋都差一字，只有「吵→炒」是同音錯字
    assert typo_of("雞旦") == "雞蛋" and typo_of("雞蛋") is None and typo_of("花生") is None


# 三個字以上也要差的那個字是同音、形近錯字：真的食材（胡椒粉、紅椒粉、花椒粉、香菜末）不改成辣椒粉、花生粉、香菜葉
@pytest.mark.parametrize("word", ["胡椒粉", "紅椒粉", "花椒粉", "香菜末", "柔魚", "想吃柔魚", "胡椒粉炒蛋"])
def test_real_foods_are_not_typos(word):
    words = (*KITCHENWARE, *known_names())
    assert restore(word, words) is None and typo_of(word) is None and fix_typos(word) == (word, [])


@pytest.mark.parametrize("typed,fixed", [("高力菜", "高麗菜"), ("高麗采", "高麗菜"), ("氣乍鍋", "氣炸鍋"), ("馬玲薯", "馬鈴薯"), ("紅羅蔔", "紅蘿蔔")])
def test_sound_alike_typos_are_still_fixed(typed, fixed):
    assert restore(typed, (*KITCHENWARE, *known_names())) == fixed == typo_of(typed)


# #27：可以缺料不是菜名
@pytest.mark.parametrize("message", ["缺一點材料也可以", "少一兩樣沒關係", "缺料沒關係", "沒有的也可以", "少幾樣食材也行"])
def test_missing_is_ok(message):
    assert missing_ok(message) and not stock_only(message) and without_stock_words(message) == ""


@pytest.mark.parametrize("message", ["少油也可以", "少一點鹽", "缺錢", "用冰箱有的就好", "不缺料也可以", "缺一點材料也可以嗎",
                                     "缺料也可以？", "少一兩樣沒關係嗎？", "缺料沒關係吧？"])
def test_not_missing_ok(message):
    assert not missing_ok(message)


def test_missing_ok_follows_the_last_mention():
    assert not missing_ok("想吃雞肉", ["缺一點材料也可以", "只用冰箱有的"])
    assert missing_ok("想吃雞肉", ["只用冰箱有的", "缺一點材料也可以"])


# #29：簡體也認得；#30：三菜一湯＝4 道，不變成「三菜一」；#31：能對到既有規則的就對，對不到的不變成怪關鍵字
def test_simplified_chinese():
    assert rule_wish("想吃鸡肉").keywords_zh == ["雞肉"]


@pytest.mark.parametrize("message,count", [("煮三菜一湯", 4), ("兩菜一湯", 3), ("四菜一湯就好", 5)])
def test_dishes_and_soup(message, count):
    assert amounts(message) == {"count": count} and without_amounts(message) == ""


@pytest.mark.parametrize("message,keywords", [("熱呼呼的", ["湯"]), ("想吃熱騰騰的", ["湯"]), ("甜的", ["甜湯"]),
                                              ("想吃甜點", ["甜湯"]), ("下飯", ["下飯"]), ("重口味", ["重口味"])])
def test_vague_wishes_map_to_rules(message, keywords):
    assert rule_wish(message).keywords_zh == keywords


@pytest.mark.parametrize("message,keywords", [("熱呼呼的炒飯", ["飯"]), ("酸甜的", None), ("不要太甜的", None)])
def test_vague_wishes_do_not_override_a_dish(message, keywords):
    wish = rule_wish(message)
    assert "湯" not in wish.keywords_zh and "甜湯" not in wish.keywords_zh
    assert keywords is None or set(keywords) <= set(wish.keywords_zh)


@pytest.mark.parametrize("message", ["宵夜吃啥", "坐月子", "小孩要吃的", "快過期的先用掉"])
def test_no_odd_keywords(message):
    wish = rule_wish(clean(message)) if clean(message) else None
    assert wish is None or not wish.keywords_zh
