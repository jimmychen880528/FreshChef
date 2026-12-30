"""實測對話找到的問題：描述過敏反應、只補條件的接話、只是回應。"""
import pytest
from backend.food_knowledge.api import diets
from backend.integrations.llm.client import LLMError
from backend.recipes.application.chat import ACK, Wish, carry, parse, rule_wish

@pytest.mark.parametrize("said,food",[("我吃蝦會起疹子，今天想吃海鮮","蝦"),("吃到花生喉嚨會腫","花生"),("喝牛奶會拉肚子","牛奶"),("他只要吃螃蟹就全身發癢","螃蟹"),("吃蝦子會過敏","蝦子")])
def test_reactions_count_as_allergy(said,food):
    assert diets.resolve(said)[0]==[f"allergy:{food}"]
    assert food not in diets.without_words(said)

@pytest.mark.parametrize("said",["吃太多會不舒服","想吃海鮮","吃蝦不會起疹子","感冒喉嚨腫，想喝湯","昨天吃火鍋拉肚子拉一整天"])
def test_not_every_discomfort_is_an_allergy(said):
    assert not [k for k in diets.resolve(said)[0] if k.startswith("allergy:")]

def test_adding_a_condition_keeps_the_dish():
    keep=lambda message,before: carry(rule_wish(message),message,[before]).keywords_zh
    assert keep("不要太油","想喝湯")==["湯"] and keep("15 分鐘內","想吃雞肉")==["雞肉"]
    assert keep("太辣了，不要辣","想吃辣的")==[] and keep("不要魚了","今天想吃魚")==[]
    assert keep("改吃豆腐","想喝湯")==["豆腐"]
    assert carry(Wish(),"隨便",["想喝湯"]).keywords_zh==[]

def test_acknowledgements():
    assert all(ACK.match(x) for x in ("好","謝謝！","OK","再來","然後呢？")) and not any(ACK.match(x) for x in ("好想喝湯","謝謝，換雞肉","再來一道青菜"))

@pytest.mark.parametrize("said,words,avoid",[
    ("今天好冷喔想喝點熱的",["湯"],[]),("要有湯的，麵不要，飯也不要",["湯"],["麵","飯"]),("牛的也不要",[],["牛"]),
    ("有沒有蕃茄義大利麵ㄚ 我不粗牛",["番茄","麵"],["牛"]),("想吃咖哩但不要馬鈴薯跟紅蘿蔔",["咖哩"],["馬鈴薯","紅蘿蔔"]),
    ("熱到不想開火",["涼拌"],[]),("除了海鮮其他都可以",[],["海鮮"]),("中秋不想烤肉了",["中秋"],["烤肉"]),
    ("我超愛香菜的呢，愛到看到就想吐",[],["香菜"]),("雞肉吃膩了",[],["雞肉"]),
])
def test_rules_without_ai(said,words,avoid):
    wish=rule_wish(said)
    assert (wish.keywords_zh,wish.avoid)==(words,avoid)

def test_rules_minutes_and_mild():
    assert rule_wish("半小時內可以煮好的").max_minutes==30
    assert "辣" not in (getattr(rule_wish("也不是完全不能辣啦，小辣可以"),"keywords_zh",None) or [])

@pytest.mark.parametrize("before,now,words",[("想喝點熱的","有沒有雞肉的",{"雞肉","湯"}),("冰箱的雞腿快過期了","用烤的",{"雞腿","烤"}),("想吃麵","牛肉的",{"牛肉","麵"}),("想喝湯","想吃辣的",{"辣"}),("想吃雞肉","有沒有豆腐的",{"豆腐"})])
def test_patch_adds_to_previous(before,now,words):
    assert set(carry(rule_wish(now),now,[before]).keywords_zh)==words
