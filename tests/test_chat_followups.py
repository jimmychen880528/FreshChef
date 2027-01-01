"""實測對話找到的問題：描述過敏反應、只補條件的接話、只是回應。"""
import pytest
from backend.food_knowledge.api import diets
from backend.recipes.application.chat import ACK, Wish, carry, rule_wish

@pytest.mark.parametrize("said,food",[("我吃蝦會起疹子，今天想吃海鮮","蝦"),("吃到花生喉嚨會腫","花生"),("喝牛奶會拉肚子","牛奶"),("他只要吃螃蟹就全身發癢","螃蟹"),("吃蝦子會過敏","蝦")])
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

# 「不想吃海鮮」：主檔 200 樣以外的魚、蝦醬、蝦皮、蟹肉也要擋；名字像海鮮的蔬菜、素料不擋。
SEAFOOD_ROWS=[("吳郭魚湯",["吳郭魚","薑"]),("蒜炒空心菜",["空心菜","蝦醬"]),("蟹肉炒蛋",["蟹肉","雞蛋"]),("清蒸魚",["魚肉"]),
    ("鯽魚豆腐湯",["鯽魚","豆腐"]),("蝦皮炒高麗菜",["高麗菜","蝦皮"]),("小卷米粉",["小卷","米粉"]),("蚵仔煎",["蚵仔","雞蛋"])]
SEAFOOD_LOOKALIKES=[("魚香茄子",["茄子","豬絞肉"]),("鮑魚菇炒青江菜",["鮑魚菇","青江菜"]),("海鮮菇炒蛋",["海鮮菇","雞蛋"]),("番茄炒蛋",["番茄","雞蛋"])]
row=lambda t,names:{"title":t,"ingredients":[{"name":n} for n in names],"steps":[],"tags":[]}

@pytest.mark.parametrize("said",["不想吃海鮮","我不要海鮮","除了海鮮其他都可以"])
def test_no_seafood_in_chat_blocks_every_seafood(said):
    from backend.recipes.application.chat import chooser
    wish=rule_wish(said)
    kept={r["title"] for r in chooser(wish)([row(*x) for x in SEAFOOD_ROWS+SEAFOOD_LOOKALIKES])}
    assert kept=={t for t,_ in SEAFOOD_LOOKALIKES}-{"海鮮菇炒蛋"}  # 菜名寫著「海鮮」：原本的比對就擋（較嚴），不放寬

def test_no_seafood_limit_blocks_every_seafood():
    assert diets.resolve("不吃海鮮")[0]==["no:海鮮"]
    assert not [t for t,n in SEAFOOD_ROWS if diets.suits(row(t,n),["no:海鮮"])]
    assert all(diets.suits(row(t,n),["no:海鮮"]) for t,n in SEAFOOD_LOOKALIKES)

def chain(*talk):
    """照網站的順序一句一句解析（不用 AI），回傳最後一句的 Wish。"""
    *history,message=talk
    return carry(rule_wish(message),message,history)

def test_earlier_refusals_are_remembered():
    assert set(chain("想吃咖哩，不要雞肉","牛的也不要","有什麼肉可以").avoid)=={"雞肉","牛"}
    assert set(chain("想吃咖哩，不要雞肉","牛的也不要").avoid)=={"雞肉","牛"}
    assert chain("不要香菜","想吃麵").avoid==["香菜"]

def test_refusal_is_dropped_when_asked_for_again():
    assert chain("今天想吃魚","不要魚了，換豬肉","欸還是吃魚好了").avoid==[]
    assert chain("雞肉吃膩了","今天還是吃雞肉好了").avoid==[]

def test_never_mind_keeps_old_behaviour():
    # 說「算了」之後保留哪些條件還等使用者決定：這裡不延續「算了」之前說的不要。
    assert chain("想吃咖哩，不要雞肉","算了，想吃麵").avoid==[]
    assert chain("不要雞肉","算了","想吃麵").avoid==[]

# 沒有 AI 時：「甜湯」要找甜的湯，不是鹹湯。
def test_sweet_soup_without_ai():
    from backend.recipes.application.chat import chooser
    rows=[{"title":"紅豆湯","ingredients":[{"name":"紅豆"},{"name":"二砂糖"}],"steps":[],"tags":[]},
          {"title":"排骨湯","ingredients":[{"name":"排骨"},{"name":"鹽"}],"steps":[],"tags":[]},
          {"title":"雞肉玉米湯","ingredients":[{"name":"雞肉"},{"name":"玉米"},{"name":"糖"}],"steps":[],"tags":[]}]
    for said in ("想吃甜湯","想喝甜湯","甜的湯"):
        wish=rule_wish(said)
        assert wish.keywords_zh==["甜湯"]
        assert [r["title"] for r in chooser(wish)(rows)]==["紅豆湯"]

# 沒有 AI 時：身體不舒服的說法改找軟的、湯粥，不用辣和炸的；句子本身不能當成菜名。
@pytest.mark.parametrize("said,avoid",[("剛拔完智齒",{"辣","炸"}),("感冒喉嚨痛，吞東西很痛",{"辣","炸"}),
    ("拉肚子拉一整天了，煮什麼好",{"辣","炸"}),("小孩感冒沒胃口",{"辣","炸"}),("昨天喝太多，頭好痛",{"辣","炸","酒"})])
def test_body_conditions_without_ai(said,avoid):
    wish=rule_wish(said)
    assert set(wish.keywords_zh)=={"粥","湯"} and avoid<=set(wish.avoid)

def test_body_condition_keeps_named_food():
    wish=rule_wish("感冒了想喝雞湯")
    assert {"雞","湯"}<=set(wish.keywords_zh) and "粥" not in wish.keywords_zh and "辣" in wish.avoid

def test_body_condition_hints_stay_out_of_ai_answers():
    from backend.recipes.application.chat import repair
    assert repair(Wish(keywords_zh=["蒸蛋"]),"剛拔完智齒").keywords_zh==["蒸蛋"]

@pytest.mark.parametrize("said",["我媽牙齒不好又有糖尿病","小孩感冒沒胃口","拉肚子拉一整天了，煮什麼好"])
def test_body_condition_hints_are_not_shown(said):
    from backend.recipes.application.chat import understood
    wish=rule_wish(said)
    assert "辣" in wish.avoid and "不要" not in understood(wish,said)

def test_said_refusal_still_shown_with_body_condition():
    from backend.recipes.application.chat import understood
    said="感冒了，不要辣的"
    assert "不要辣" in understood(rule_wish(said),said)

# 「不要魚類／貝類／蝦蟹」這類大類：主檔以外的也要擋，其他種類的海鮮照常可以。
CLASS_ROWS={"fish":[("吳郭魚湯",["吳郭魚","薑"]),("鯽魚豆腐湯",["鯽魚","豆腐"]),("柴魚拌豆腐",["豆腐","柴魚片"]),("鹽烤鯖魚",["鯖魚","鹽"])],
    "shell":[("蚵仔煎",["蚵仔","雞蛋"]),("蒜蒸扇貝",["扇貝","大蒜"]),("九層塔炒海瓜子",["海瓜子","九層塔"]),("田螺湯",["田螺","薑"])],
    "crust":[("蟹肉炒蛋",["蟹肉","雞蛋"]),("胡椒蝦",["白蝦","黑胡椒"]),("沙公粥",["沙公","白米"])]}
CLASS_SAFE=[("魚香茄子",["茄子","豬絞肉"]),("鮑魚菇炒青江菜",["鮑魚菇","青江菜"]),("番茄炒蛋",["番茄","雞蛋"])]

@pytest.mark.parametrize("said,blocked",[("不要魚類",{"fish"}),("不想吃魚",{"fish"}),("不要貝類",{"shell"}),("不吃貝類",{"shell"}),
    ("不要甲殼類",{"crust"}),("不吃蝦蟹",{"crust"}),("不吃帶殼海鮮",{"shell","crust"})])
def test_seafood_classes_in_chat(said,blocked):
    from backend.recipes.application.chat import chooser
    rows=[row(*x) for k in CLASS_ROWS for x in CLASS_ROWS[k]]+[row(*x) for x in CLASS_SAFE]
    kept={r["title"] for r in chooser(rule_wish(said))(rows)}
    safe={t for t,_ in CLASS_SAFE}-({"鮑魚菇炒青江菜"} if said=="不想吃魚" else set())  # 原本的「魚」比對就擋鮑魚菇（較嚴），不放寬
    assert kept=={t for k in CLASS_ROWS if k not in blocked for t,_ in CLASS_ROWS[k]}|safe

@pytest.mark.parametrize("key,blocked",[("no:魚",{"fish"}),("no:帶殼海鮮",{"shell","crust"})])
def test_seafood_class_limits(key,blocked):
    for k,rows in CLASS_ROWS.items():
        assert all(diets.suits(row(t,n),[key])==(k not in blocked) for t,n in rows),k
    assert all(diets.suits(row(t,n),[key]) for t,n in CLASS_SAFE)

# 台式麻醬有些摻花生：說對花生過敏時擋「麻醬」；芝麻醬、胡麻醬寫明是芝麻，不擋（2026-12-31 pm 決定，使用者可改回）。
@pytest.mark.parametrize("names,ok",[(["麵條","麻醬","菠菜"],False),(["雞肉","小黃瓜","芝麻醬"],True),(["高麗菜","胡麻醬"],True)])
def test_sesame_paste_counts_for_peanut_allergy(names,ok):
    assert diets.suits(row("涼麵",names),["allergy:花生"])==ok
    assert diets.suits(row("涼麵",names),[])

# 「以你說的X為主」寫使用者說的字；冰箱的品名不同時括號補上（說雞肉、冰箱是雞腿）。優先食材的選法不變。
@pytest.mark.parametrize("message,stock,want",[
    ("還是吃雞肉好了",["雞腿"],{1:"雞肉"}),("想吃蛋",["雞蛋"],{1:"蛋"}),("想煮雞腿",["雞腿"],{1:"雞腿"}),
    ("我想煮番茄",["牛番茄","小番茄"],{1:"番茄",2:"番茄"}),("我想煮鮪魚",["鮪魚罐頭"],{1:"鮪魚"}),
])
def test_asked_stock_remembers_the_word_said(message,stock,want):
    from backend.recipes.application.chat import asked_stock
    said={}
    rows=[{"id":i,"name":n} for i,n in enumerate(stock,1)]
    assert asked_stock(message,rows,said=said)==sorted(want) and said==want

@pytest.mark.parametrize("spoken,used,note",[
    (["雞肉"],["雞腿"],"以你說的雞肉為主（用冰箱的雞腿）"),(["雞腿"],["雞腿"],"以你說的雞腿為主"),
    (["番茄"],["牛番茄","小番茄"],"以你說的番茄為主（用冰箱的牛番茄、小番茄）"),
    (["鮭魚","豆腐"],["鮭魚","板豆腐"],"以你說的鮭魚、豆腐為主（用冰箱的鮭魚、板豆腐）"),
])
def test_focus_note_uses_the_word_said(spoken,used,note):
    from backend.recipes.application.chat import focus_note
    assert focus_note(spoken,used)==note

# 「我弟吃素，但蛋跟牛奶可以」：飲食限制的例外不是想吃的條件，不能變成「找素食、牛奶」；真的說想吃才算。
@pytest.mark.parametrize("said,want",[
    ("我弟吃素，但蛋跟牛奶可以",[]),("我吃素，蛋奶可以",[]),("吃素，蛋可以吃",[]),("我吃素，不過可以吃蛋",[]),
    ("我弟吃素，但蛋跟牛奶可以，想吃豆腐",["豆腐"]),("我吃素，蛋可以，想吃蛋",["蛋"]),
])
def test_diet_exceptions_are_not_wishes(said,want):
    from backend.recipes.application.chat_turn import clean
    wish=rule_wish(clean(said))   # 什麼都不剩時是 None：照一般推薦
    assert (wish.keywords_zh if wish else [])==want

def test_exception_words_kept_without_a_diet():
    assert "蛋" in diets.without_words("蛋跟牛奶可以嗎")

# 說到幼兒、小孩、一兩歲：整桌加「不要辣」；同一句有人不辣、有人要辣（n19）：保留不要辣。只會更嚴，不靠 AI 也成立。
@pytest.mark.parametrize("talk",[
    ["一歲半的可以跟我們一起吃的"],["小孩要吃的，不要太硬"],["家裡有兩歲的寶寶"],["小朋友也要吃"],
    ["小孩要不辣，老公要很辣，可以一鍋搞定嗎"],["想吃咖哩","小孩也要吃"],
])
def test_children_mean_not_spicy(talk):
    from backend.recipes.application.chat import mild
    wish=mild(Wish(keywords_zh=["咖哩"],styles=["一鍋到底","辣"]),talk)
    assert "辣" in wish.avoid and "辣" not in wish.styles and "一鍋到底" in wish.styles and wish.keywords_zh==["咖哩"]

@pytest.mark.parametrize("talk",[["想吃辣的"],["我二十五歲，想吃辣"],["不要辣的","也不是完全不能辣啦，小辣可以"],["老公要很辣"]])
def test_spicy_left_alone_without_children(talk):
    from backend.recipes.application.chat import mild
    wish=Wish(styles=["辣"])
    assert mild(wish,talk)==wish

def test_children_spicy_rule_keeps_other_refusals():
    from backend.recipes.application.chat import mild
    wish=mild(Wish(avoid=["牛肉","香菜","蔥","蒜","薑"]),["小孩要吃"])
    assert wish.avoid[:5]==["牛肉","香菜","蔥","蒜","薑"] and "辣" in wish.avoid

# 「謝謝，找到了」只是道謝：AI 重新解析上一句時新加的條件（兒童餐、軟嫩）不採用；說過的字和「不要」照留。
def test_thanks_does_not_take_new_ai_conditions():
    from backend.recipes.application.chat import only_said
    ai=Wish(keywords_zh=["軟嫩","兒童餐"],styles=["不辣","軟"],keywords_en=["soft","kid friendly"],avoid=["辣"])
    kept=only_said(ai,["小孩要吃的，不要辣、要軟一點"])
    assert kept==Wish(styles=["軟"],avoid=["辣"])

def test_thanks_keeps_conditions_that_were_said():
    from backend.recipes.application.chat import only_said
    ai=Wish(keywords_zh=["咖哩"],keywords_en=["curry"],max_minutes=30,avoid=["辣"])
    assert only_said(ai,["想吃咖哩，半小時內，不要辣"])==ai

# 交叉檢查 2：小孩只算到換成大人為止；「孩子的爸」不是小孩；有人不辣有人要辣只看這句。
@pytest.mark.parametrize("talk,mild_on",[
    (["小孩要吃的，不要辣、要軟一點","謝謝，找到了","另外我自己宵夜想吃重口味的"],False),
    (["孩子的爸要吃麻辣鍋"],False),(["小孩的媽想吃辣"],False),
    (["小孩要吃的","再來"],True),(["一歲半的可以跟我們一起吃的","有沒有湯"],True),
    (["老公要吃辣的","小孩也要吃"],True),(["小孩要吃","大人想吃辣的"],False),
    (["小孩要不辣，老公要很辣","有沒有湯"],True),   # 小孩還在桌上
    (["我要辣，她要不辣","有沒有湯"],False),(["我要辣，她要不辣"],True),
])
def test_children_only_until_talk_turns_to_adults(talk,mild_on):
    from backend.recipes.application.chat import mild
    assert ("辣" in mild(Wish(styles=["辣"]),talk).avoid)==mild_on

# 交叉檢查 3：「不能吃蛋」不是吃素的例外
def test_cannot_eat_egg_is_not_an_exception():
    assert diets._EXCEPTION.search("我吃素，不能吃蛋") is None and diets._EXCEPTION.search("不可以吃蛋") is None
    assert "no:蛋" in diets.resolve("我吃素，不能吃蛋")[0]

# 交叉檢查 4：不想吃海鮮也擋 XO 醬（只會更嚴）
@pytest.mark.parametrize("names",[["XO醬","白飯"],["xo醬","蘿蔔糕"]])
def test_no_seafood_blocks_xo_sauce(names):
    assert not diets.suits(row("XO醬炒",names),["no:海鮮"])
    from backend.recipes.application.chat import chooser
    assert chooser(Wish(avoid=["海鮮"]))([row("炒飯",names)])==[]

# 交叉檢查 5：想吃豬肉不配到牛肉絲、雞肉絲（只改想吃的配對；不要豬肉照舊擋得比較寬）
@pytest.mark.parametrize("names,ok",[(["洋蔥","牛肉絲"],False),(["雞肉絲","小黃瓜"],False),(["肉絲","青椒"],True),(["豬肉絲","青椒"],True)])
def test_pork_wish_skips_other_meat_strips(names,ok):
    from backend.recipes.application.chat import hit
    assert hit(row("炒"+names[-1]+names[0],names),"豬肉")==ok

# 交叉檢查 6：不開火（瓦斯沒了）要延續到後面幾句，像 remember() 一樣；「算了」重置。
@pytest.mark.parametrize("message,history,cold",[
    ("那有什麼可以做",["想吃雞腿","瓦斯剛好沒了"],True),
    ("有沒有雞肉的",["今天熱到不想開火"],True),
    ("瓦斯沒了",["想吃雞腿"],True),
    ("那有什麼可以做",["瓦斯剛好沒了","算了，瓦斯修好了"],False),
    ("算了，想吃火鍋",["瓦斯剛好沒了"],False),
    ("有沒有雞肉的",["想喝湯"],False),
])
def test_no_fire_is_remembered(message,history,cold):
    from backend.recipes.application.chat import keep_cold
    wish=keep_cold(Wish(keywords_zh=["雞腿"],styles=["電鍋"]),message,history)
    assert ("涼拌" in wish.styles)==cold and wish.keywords_zh==["雞腿"] and "電鍋" in wish.styles

def test_no_fire_does_not_repeat_cold_dish():
    from backend.recipes.application.chat import keep_cold
    wish=keep_cold(Wish(keywords_zh=["雞腿","涼拌"],styles=["免瓦斯"]),"瓦斯剛好沒了",["想吃雞腿"])
    assert wish.styles==["免瓦斯"] and wish.keywords_zh==["雞腿","涼拌"]

# jim 最後一版 1：「不太能吃蛋」「不太敢吃蛋」是限制，不是例外；送給 AI 的字也要留著（只會更嚴）
@pytest.mark.parametrize("said",["我吃素，不太能吃蛋","我吃素，不太敢吃蛋","我吃素，很少能吃蛋","我吃素，沒辦法吃蛋"])
def test_hardly_eat_egg_is_a_limit(said):
    assert "no:蛋" in diets.resolve(said)[0]
    assert "蛋" in diets.without_words(said) or diets._EXCEPTION.search(said) is None

def test_but_can_eat_egg_is_still_an_exception():
    assert "no:蛋" not in diets.resolve("我吃素，但可以吃蛋")[0]
    assert "蛋" not in diets.without_words("我吃素，但可以吃蛋")

# jim 最後一版 2：只有明確換成大人自己吃，才結束小孩的不要辣
@pytest.mark.parametrize("later",["我要5道","媽媽也要來","我想清淡一點","爸爸媽媽也要來"])
def test_child_stays_at_table(later):
    from backend.recipes.application.chat import child_at_table
    assert child_at_table(["小孩要吃的",later])

@pytest.mark.parametrize("later",["我自己宵夜想吃重口味的","大人吃的要辣","給老公吃的","宵夜我自己吃"])
def test_adult_switch_ends_child(later):
    from backend.recipes.application.chat import child_at_table
    assert not child_at_table(["小孩要吃的",later])

# jim 最後一版 3：瓦斯修好、可以開火了就不再只找涼拌
@pytest.mark.parametrize("now",["瓦斯修好了","可以開火了","瓦斯來了"])
def test_fire_back_ends_cold(now):
    from backend.recipes.application.chat import keep_cold
    assert keep_cold(Wish(keywords_zh=["雞腿"]),now,["想吃雞腿","瓦斯剛好沒了"]).styles==[]
    assert keep_cold(Wish(keywords_zh=["雞腿"]),"那有什麼",["瓦斯剛好沒了",now]).styles==[]

# 使用者實測：「但是我不想額外去買食材」要只給食材齊全的菜
@pytest.mark.parametrize("said",["但是我不想額外去買食材","不要再去買菜","不想跑一趟買","不想出門採買","懶得買","家裡沒有的就不要","不想多買東西",
                                 "我不想再買東西","不用特地去買","不想另外買材料","懶得出門買菜"])
def test_no_shopping_means_stock_only(said):
    from backend.recipes.application.chat import stock_only
    assert stock_only(said)

@pytest.mark.parametrize("said",["不想買太貴的","不要買到過期","可以去買","缺一點沒關係","可以另外買","家裡沒有的也可以","不想買冷凍的"])
def test_other_buying_talk_is_not_stock_only(said):
    from backend.recipes.application.chat import stock_only
    assert not stock_only(said)

def test_no_shopping_is_remembered_and_shown():
    from backend.recipes.application.chat import stock_only, without_stock_words
    talk=["想吃溫暖的","不要酸菜","不要蜆"]
    assert stock_only("但是我不想額外去買食材",talk) and stock_only("換一批",[*talk,"但是我不想額外去買食材"])
    assert "買" not in without_stock_words("但是我不想額外去買食材")

@pytest.mark.parametrize("said",["但是我不想額外去買食材","不過用冰箱有的就好","可是我不想去買"])
def test_stock_sentence_leaves_nothing_to_search(said):
    from backend.recipes.application.chat_turn import clean
    assert clean(said)==""   # 什麼都不剩：延續上一句想吃的，只改成食材齊全

# jim 盤點的過敏忌口說法（2026-12-31）：只會更嚴
FISH_OK="no:海鮮（魚可以）"
@pytest.mark.parametrize("said,key",[("洋蔥我不行","no:洋蔥"),
    ("我過敏蝦子","allergy:蝦"),("女兒蛋過敏","allergy:蛋"),("吃到蝦會過敏","allergy:蝦"),
    ("花生不行","no:花生"),("蛋奶都不行","no:蛋"),("蛋奶都不行","no:牛奶"),
    ("不吃蛋也不喝牛奶","no:蛋"),("不吃蛋也不喝牛奶","no:牛奶"),("不能吃海鮮但魚可以",FISH_OK),
])
def test_more_ways_to_say_a_limit(said,key):
    assert key in diets.resolve(said)[0]

@pytest.mark.parametrize("said,word",[("我過敏蝦子","蝦"),("花生不行","花生"),("蛋奶都不行","蛋"),("不吃蛋也不喝牛奶","蛋")])
def test_limit_words_are_not_wishes(said,word):
    from backend.recipes.application.chat_turn import clean
    wish=rule_wish(clean(said)) if clean(said) else None
    assert not wish or not any(word in k for k in wish.keywords_zh)

def test_allergy_said_by_reaction_is_remembered():
    assert "allergy:蝦" in diets.resolve("想吃海鮮",["吃到蝦會過敏"])[0]

def test_peanut_allergy_blocks_hidden_peanut():
    # 2027-01-01 pm 決定：醬料裡藏的過敏原只有過敏（allergy:）才擋，忌口（no:）不擋醬料，和 HEAD 一樣
    state=diets.resolve("想吃沙茶",["我對花生過敏"])[0]
    assert not diets.suits(row("沙茶牛肉",["牛肉","沙茶醬"]),state)

def test_fish_is_not_abalone_mushroom():
    from backend.recipes.application.chat import hit
    assert not hit(row("鮑魚菇炒青菜",["鮑魚菇","青江菜"]),"魚") and hit(row("清蒸鱸魚",["鱸魚"]),"魚")

@pytest.mark.parametrize("said",["我吃素，蛋可以不要嗎","我吃素，蛋能不加嗎","我吃素，蛋可以少一點嗎","我吃素，蛋可以換掉嗎","我吃素，蛋能不放嗎"])
def test_asking_to_leave_egg_out_is_not_an_exception(said):
    assert diets._EXCEPTION.search(said) is None

@pytest.mark.parametrize("said",["我吃素，蛋可以不要嗎","我吃素，蛋能不加嗎","我吃素，蛋可以少一點嗎","蛋可以換掉嗎"])
def test_asking_to_leave_out_is_avoid(said):
    from backend.recipes.application.chat_turn import clean
    wish=rule_wish(clean(said))
    assert "蛋" in wish.avoid and "蛋" not in wish.keywords_zh

def test_allergic_constitution_is_not_a_food():
    assert diets.resolve("我過敏體質想吃雞")[0]==[]

# 2027-01-01 使用者同意：「不能吃海鮮但魚可以」只放寬忌口的魚；過敏照擋
FISH_OK="no:海鮮（魚可以）"

@pytest.mark.parametrize("said",["不能吃海鮮但魚可以","不吃海鮮，但魚可以","海鮮不行但魚可以","不能吃海鮮，但可以吃魚","我不吃海鮮，魚的話沒關係"])
def test_no_seafood_but_fish_ok(said):
    state=diets.resolve(said)[0]
    assert state==[FISH_OK]
    assert diets.suits(row("清蒸鱸魚",["鱸魚"]),state) and diets.suits(row("鮭魚炒飯",["鮭魚","白飯"]),state)
    for t,names in (("蝦仁炒蛋",["蝦仁","雞蛋"]),("三杯中卷",["中卷"]),("炒魷魚",["魷魚"]),("海鮮粥",["白飯"])):  # 忌口不擋醬料（蠔油），見 test_peanut_allergy_blocks_hidden_peanut
        assert not diets.suits(row(t,names),state), t
    _,avoid=diets.limits(state)
    names={a["name"] for a in avoid}
    assert {"蝦仁","魷魚","章魚","蛤蜊"}<=names and not names&{"鱸魚","鮭魚","魚","鮪魚"}
    assert "魚" not in diets.without_words(said)
    assert "不吃海鮮（魚可以）" in diets.label(FISH_OK)

def test_fish_exception_carries_to_next_turn():
    state=diets.resolve("想吃魚",["不能吃海鮮但魚可以"],[FISH_OK])[0]
    assert state==[FISH_OK] and diets.valid(FISH_OK)

@pytest.mark.parametrize("said",["對海鮮過敏但魚可以","我海鮮過敏，魚可以"])
def test_seafood_allergy_still_blocks_fish(said):
    state=diets.resolve(said)[0]
    assert "allergy:海鮮" in state and FISH_OK not in state
    from backend.recipes.domain.rules import conflict
    allergic,_=diets.limits(state)
    assert conflict(["清蒸鱸魚","鱸魚"],allergic)

@pytest.mark.parametrize("said",["不能吃海鮮","不吃海鮮，魚也不行","不能吃海鮮，魚不可以"])
def test_no_seafood_without_exception_blocks_fish(said):
    state=diets.resolve(said)[0]
    assert FISH_OK not in state and "no:海鮮" in state
    assert not diets.suits(row("清蒸鱸魚",["鱸魚"]),state)

# jim 清單 #21、#22：清淡、減肥、不要太油太鹹 → 少油少鹽
@pytest.mark.parametrize("said",["清淡一點","我在減肥","想吃低卡的","不要太油","不要太鹹","最近在減重，晚餐想吃清淡的"])
def test_light_food_means_low_oil_low_salt(said):
    assert "low_salt" in diets.resolve(said)[0]
    from backend.recipes.application.chat_turn import clean
    rest=clean(said)
    wish=rule_wish(rest) if rest else None
    assert not wish or not {"油","鹹","低卡","在減肥","清淡"}&{*wish.keywords_zh,*wish.avoid}

@pytest.mark.parametrize("said",["不要太清淡","不想吃清淡的","想吃重口味","不要油炸","油雞"])
def test_not_light_food(said):
    assert "low_salt" not in diets.resolve(said)[0]

# jim 清單 #23：高蛋白不是鹹蛋的蛋白
PROTEIN=["肉","雞蛋","豆腐","魚"]
@pytest.mark.parametrize("said",["健身要高蛋白","想吃高蛋白的","蛋白質多一點"])
def test_high_protein_means_protein_foods(said):
    wish=rule_wish(said)
    assert wish.keywords_zh==PROTEIN
    from backend.recipes.application.chat import repair
    assert repair(Wish(keywords_zh=["蛋白"]),said).keywords_zh==PROTEIN
    assert repair(Wish(keywords_zh=["高蛋白"]),said).keywords_zh==PROTEIN

def test_high_protein_does_not_pick_salted_egg():
    from backend.recipes.application.chat import asked_stock, hit
    stock=[{"id":1,"name":"鹹蛋"},{"id":2,"name":"雞胸肉"}]
    assert 1 not in asked_stock("健身要高蛋白",stock,PROTEIN)
    assert not any(hit(row("鹹蛋苦瓜",["鹹蛋","苦瓜"]),k) for k in PROTEIN if k!="雞蛋") and not hit(row("鹹蛋苦瓜",["鹹蛋","苦瓜"]),"雞蛋")

def test_protein_with_a_named_food_keeps_the_food():
    assert rule_wish("想吃高蛋白的雞肉料理").keywords_zh==["雞肉"]

def test_egg_white_is_still_egg_white():
    assert "蛋白" in rule_wish("蛋白可以做什麼").keywords_zh

# jim 清單 #24：長輩、牙口不好 → 軟、燉、蒸、湯，不要炸（比照小孩，只會更嚴）
@pytest.mark.parametrize("talk",[["給長輩吃要軟一點"],["牙口不好的老人家"],["阿嬤要來吃飯","想吃雞肉"],["爺爺咬不動"]])
def test_elders_mean_soft(talk):
    from backend.recipes.application.chat import mild
    wish=mild(Wish(keywords_zh=["雞肉"],styles=["炸","辣"]),talk)
    assert "炸" in wish.avoid and "炸" not in wish.styles and "辣" in wish.styles
    assert {"燉","蒸"}<=set(wish.styles) and len(wish.styles)<=3
    assert mild(Wish(),talk)!=Wish()

@pytest.mark.parametrize("talk",[["想吃炸雞"],["長輩要來","我自己宵夜想吃炸的"],["我牙口很好"]])
def test_no_elder_no_soft(talk):
    from backend.recipes.application.chat import mild
    wish=Wish(keywords_zh=["雞肉"],styles=["炸"])
    assert mild(wish,talk)==wish

def test_elder_words_are_not_dishes():
    from backend.recipes.application.chat_turn import clean
    for said in ("給長輩吃要軟一點","牙口不好的老人家"):
        wish=rule_wish(clean(said)) if clean(said) else None
        assert not wish or not any(w in k for k in wish.keywords_zh for w in ("長輩","老人","牙口","軟一"))

# jim 清單 #18：一家五口、兩大一小是人數
@pytest.mark.parametrize("said,n",[("我們一家五口",5),("兩大一小",3),("一家三口想吃火鍋",3),("2大2小",4),("三口之家",3),("我們家四口人",4)])
def test_family_size_is_servings(said,n):
    from backend.recipes.application.chat import amounts, without_amounts
    assert amounts(said)["servings"]==n
    assert not any(w in without_amounts(said) for w in ("五口","兩大一小","三口","2大2小","四口"))

@pytest.mark.parametrize("said",["想吃一口酥","大小都可以","吃一口就好","兩大塊雞排"])
def test_not_family_size(said):
    from backend.recipes.application.chat import amounts
    assert "servings" not in amounts(said)

def test_elder_styles_do_not_repeat_keywords():
    from backend.recipes.application.chat import mild
    wish=mild(Wish(keywords_zh=["粥","湯"]),["我媽牙齒不好"])
    assert "湯" not in wish.styles and {"燉","蒸"}<=set(wish.styles)

@pytest.mark.parametrize("state,kept",[(["vegan"],["豆腐"]),(["ovo_lacto"],["雞蛋","豆腐"]),(["allergy:魚"],["肉","雞蛋","豆腐"]),([],["肉","雞蛋","豆腐","魚"])])
def test_protein_foods_follow_diets(state,kept):
    from backend.recipes.application.chat import allowed_protein, PROTEIN_FOODS
    assert allowed_protein(Wish(keywords_zh=list(PROTEIN_FOODS)),"蛋白質多一點",state).keywords_zh==kept
    assert allowed_protein(Wish(keywords_zh=["雞蛋"]),"想吃雞蛋",["vegan"]).keywords_zh==["雞蛋"]   # 沒說高蛋白：照原本的

# 2027-01-01：過敏、忌口打錯字（雞旦）：另外加上還原的名稱，原字也留著；只會更嚴
@pytest.mark.parametrize("said,keys",[
    ("我對雞旦過敏",["allergy:雞旦","allergy:雞蛋"]),("我雞旦過敏",["allergy:雞蛋"]),("對牛乃過敏",["allergy:牛奶"]),
    ("對花身過敏",["allergy:花生"]),("對芒菓過敏",["allergy:芒果"]),("對奇異菓過敏",["allergy:奇異果"]),
    ("不能吃雞旦",["no:雞蛋"]),("雞旦不行",["no:雞蛋"]),
])
def test_typo_in_a_limit_adds_the_real_name(said,keys):
    state=diets.resolve(said)[0]
    assert set(keys)<=set(state), state

def test_typo_limit_blocks_and_is_explained():
    state=diets.resolve("我對雞旦過敏")[0]
    from backend.recipes.domain.rules import conflict
    allergic,_=diets.limits(state)
    assert conflict(["番茄炒蛋","雞蛋","番茄"],allergic) and not conflict(["白斬雞","雞腿"],allergic)
    shown=[diets.label(k) for k in diets.shown(state)]
    assert shown==["對雞蛋過敏（你打的是「雞旦」）"]

def test_ambiguous_typo_adds_every_close_name():
    state=diets.resolve("對花升過敏")[0]   # 升→生；另有「花枝」只差一字：查表只剩花生
    assert "allergy:花生" in state and "allergy:花枝" not in state
    state=diets.resolve("對蝦人過敏")[0]   # 人→仁
    assert "allergy:蝦仁" in state

def test_too_many_guesses_adds_none_but_asks():
    state=diets.resolve("對雞瓜過敏")[0]   # 雞丁、雞肉、雞腿…都只差一字，查表也分不出：不猜，請使用者確認
    assert state==["allergy:雞瓜"]
    assert "請再確認" in diets.label("allergy:雞瓜")

@pytest.mark.parametrize("said",["我對雞蛋過敏","對花生過敏","不能吃牛肉"])
def test_real_names_are_not_typos(said):
    state=diets.resolve(said)[0]
    assert len(state)==1 and "你打的是" not in diets.label(state[0])

def test_typo_never_loosens():
    assert "no:雞蛋" in diets.resolve("可以吃雞旦了",["不能吃雞蛋"])[0]
    assert "allergy:雞蛋" in diets.resolve("我對雞旦不過敏",["我對雞蛋過敏"])[0]

def test_particle_is_not_a_typo():
    assert diets.resolve("不是不吃雞肉啦，只是這禮拜吃到膩")[0]==[]
    assert "no:雞肉" in diets.resolve("我不吃雞肉啦")[0]

@pytest.mark.parametrize("said,key",[("我對酪梨過敏","allergy:酪梨"),("不能吃秋葵","no:秋葵")])
def test_real_but_unlisted_food_is_not_a_typo(said,key):
    state=diets.resolve(said)[0]
    assert state==[key] and "你打的是" not in diets.label(key)

@pytest.mark.parametrize("said,key",[('我不能吃"豬肉"',"no_pork"),("我對「花生」過敏","allergy:花生"),("不吃（牛肉）","no_beef"),("不能吃「香菜」","no:香菜")])
def test_quoted_name_is_the_name(said,key):
    assert diets.resolve(said)[0]==[key]

def test_typo_note_names_the_real_food():
    note=diets.note(diets.resolve("我對雞旦過敏")[0])
    assert "已排除過敏的雞蛋（你打的是「雞旦」）" in note

# 2027-01-01：柔魚、墨魚不是「魚」；烏賊、軟絲、鎖管、小管的忌口不能漏掉；同是魷魚類的互相擋（只會更嚴）
SQUIDS=["柔魚","墨魚","烏賊","軟絲","鎖管","小管","魷魚","透抽","中卷","小卷","花枝"]
@pytest.mark.parametrize("w",SQUIDS)
def test_squid_limits_are_squid(w):
    assert diets.resolve(f"我對{w}過敏")[0]==[f"allergy:{w}"]
    assert diets.resolve(f"不吃{w}")[0]==[f"no:{w}"]
    assert diets.label(f"allergy:{w}")==f"對{w}過敏"

@pytest.mark.parametrize("w",["柔魚","烏賊","透抽"])
def test_squid_allergy_blocks_the_whole_squid_family(w):
    state=[f"allergy:{w}"]
    for t,names in (("三杯中卷",["中卷"]),("炒魷魚",["魷魚"]),("烤鎖管",["鎖管"]),("墨魚麵",["墨魚汁","義大利麵"]),("鹽酥柔魚",["柔魚"])):
        assert not diets.suits(row(t,names),state), (w,t)
    assert diets.suits(row("清蒸鱸魚",["鱸魚"]),state)   # 魚不是魷魚類

# jim 改 typos 後：真的食材不再被猜成別的
@pytest.mark.parametrize("w",["胡椒粉","紅椒粉","花椒粉","香菜末"])
def test_real_powders_are_not_typos(w):
    state=diets.resolve(f"我對{w}過敏")[0]
    assert state==[f"allergy:{w}"], state
    assert diets.label(state[0])==f"對{w}過敏"


# 交叉檢查：兩字掃描不改句子中間的日常用字（但、淡、於、線、痘）
from backend.recipes.application.chat import fix_typos, missing_ok, stock_only, tools_only

@pytest.mark.parametrize("s",["想吃雞但要快一點","喜歡脆皮但要健康","想吃清淡白飯配的菜","鹹淡適中就好","想要淡黃色的湯",
    "吃膩了，想吃飯但白飯吃膩了","太鹹但下飯的","最近長痘想吃清爽的","住海線想吃海產","對於類似的菜都可以"])
def test_everyday_words_are_not_typos(s):
    assert fix_typos(s)==(s,[])

@pytest.mark.parametrize("s,fixed",[("想吃雞旦","想吃雞蛋"),("高力菜怎麼煮","高麗菜怎麼煮"),("氣乍鍋可以做什麼","氣炸鍋可以做什麼"),
    ("豆付","豆腐"),("想喝牛乃","想喝牛奶"),("番茄炒雞旦","番茄炒雞蛋"),("雞旦炒飯","雞蛋炒飯"),("洋聰炒蛋","洋蔥炒蛋")])
def test_real_typos_still_fixed(s,fixed):
    assert fix_typos(s)[0]==fixed

def test_typo_only_at_word_edges():
    assert fix_typos("最近雞旦吃很多")[0]=="最近雞旦吃很多"  # 夾在詞中間（近雞旦吃…）不猜

def test_allergy_guesses_unchanged():
    assert "allergy:雞蛋" in diets.resolve("我對雞旦過敏")[0] and "allergy:花生" in diets.resolve("我對花身過敏")[0]

# 有了別的廚具：否定、假設不算；同一句「只有電鍋，可以用電鍋」不算
@pytest.mark.parametrize("later",["還沒買到烤箱，想吃雞肉","沒有借到炒鍋","如果買了烤箱","要是有烤箱就好了","沒買到烤箱"])
def test_not_getting_a_tool_keeps_only_tools(later):
    assert tools_only(later,["我只有電鍋"])==(["電鍋"],["電鍋"])

def test_using_the_only_tool_is_not_a_new_tool():
    assert tools_only("家裡只有電鍋，可以用電鍋煮的就好")==(["電鍋"],["電鍋"])
    assert tools_only("想吃雞肉",["家裡只有電鍋，可以用電鍋煮的就好"])==(["電鍋"],["電鍋"])

# 可以缺料：反過來的說法、問句不算
@pytest.mark.parametrize("s",["缺的可以不要","沒有的可以不要推","缺一點可以不","缺的不要","沒有的可以不用"])
def test_not_missing_ok_phrases(s):
    assert not missing_ok(s)

def test_asking_about_missing_keeps_stock_only():
    assert stock_only("缺一點也可以嗎？",["用冰箱有的食材"]) and stock_only("缺一點可以不",["用冰箱有的食材"])
    assert not stock_only("缺一點也可以",["用冰箱有的食材"])

# 簡單煮、簡單弄句尾可帶語助詞；「很快就到家」不是趕時間
@pytest.mark.parametrize("s",["簡單煮就好了","簡單弄一下吧","簡單煮的就好","簡單煮一下啦","簡單弄就好喔"])
def test_simple_with_particles_is_quick(s):
    assert rule_wish(s).max_minutes==20

@pytest.mark.parametrize("s",["我很快就到家，想吃雞肉","很快就下班了，想吃牛肉"])
def test_soon_home_is_not_quick(s):
    w=rule_wish(s)
    assert w is None or w.max_minutes is None

@pytest.mark.parametrize("s",["很快就能吃的","很快就好的","要很快的"])
def test_fast_dish_is_quick(s):
    assert rule_wish(s).max_minutes==20
