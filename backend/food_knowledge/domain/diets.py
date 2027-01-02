"""對話裡說的飲食限制（吃素、清真、懷孕、痛風、對X過敏、不能吃X…）：由程式認、由程式擋。

分工：AI 只幫忙聽懂程式認不出的說法（Wish.diets），什麼能吃一律由這裡的固定規則決定，不靠模型。
- 只做文字比對，看不出商品的隱藏成分，所以每種限制都附提醒。寧可少列，不可列出不能吃的。
- 狀態是一個字串清單：TABLE 的代號，或「allergy:花生」「no:香菜」。前端每次帶回來（history 只留 5 則，會忘記），
  不寫進資料庫與 log（信仰、懷孕、病史是敏感資料）。
- 規則來源見 docs/features/archive/recommendation/diets.md。清真與潔食只是避開禁忌食材，不等於認證。
"""

import re
from functools import lru_cache
from .synonyms import norm
from .health import is_low_oil_low_salt
from .reference_lists import ALLERGEN_CATEGORIES
from .food_names import FOOD_CLASSES, food_names
from .typos import SOUND_ALIKE, one_off

# ── 食材用字 ──────────────────────────────────────────────
# 素雞、素蠔油：是食材名稱，不是「我吃素」
_FAKE = r"(?:[絞碎]?肉|雞|鴨|鵝|魚|蝦|排|火腿|香腸|培根|肚|蠔油|沙茶|高湯|美乃滋|沙拉醬|xo醬)"
# 含有葷食用字、但不是葷食的詞：先拿掉再比對。
_FINE = re.compile(
    r"素"
    + _FAKE
    + r"|素食高湯|(?:昆布|蔬菜|香菇|蘑菇|玉米|番茄)高湯|植物肉|未來肉|雞蛋|牛奶|牛乳|羊奶|羊乳|牛番茄|牛蒡|牛油果|牛肝菌|牛軋|雞油菌|雞腿菇|"
    r"肉桂|肉[豆荳]蔻|[果茄瓜椰桃梨]肉|鮑魚菇|海鮮菇|蟹味菇|魚香|魚腥草|蝦夷蔥|雞尾酒|無蛋|蛋白質|蕎麥"
)
_LAND = r"[豬牛羊雞鴨鵝]|肉(?!魚)|排骨|大骨|火腿|培根|香腸|熱狗|貢丸|五花|里肌|蹄膀|腩|臘味|田雞|高湯|咖哩塊|油蔥酥|吉利丁|明膠|高鮮|滷汁"
# 看得出是海鮮的用字（「不想吃海鮮」擋這些）；_SHELL、_FISH 再加上一般配方含海鮮的醬料（吃素、過敏也擋這些）。
_SHELL_SEEN = r"蝦|蟹|蟳|沙公|沙母|蚵|蛤|蜊|蜆|蚌|牡蠣|干貝|扇貝|瑤柱|淡菜|海瓜子|蟶子|九孔|鮑|花枝|透抽|軟絲|[小中]卷|鎖管|小管|烏賊|魷|章魚|海參|海膽|海鮮"
_SHELL = _SHELL_SEEN + r"|蠔油|沙茶|xo醬|泡菜|泰式(?:紅|綠|黃)?咖哩醬|泰式酸辣醬"  # 後面幾樣醬料的一般配方含蝦、蠔
_FISH_SEEN = r"魚|[鮭鮪鱈鯖鰻鯛鱸鰹鱒鯷鯧鱔]|甜不辣|黑輪|竹輪"
_FISH = _FISH_SEEN + r"|伍斯特|烏斯特"
# XO 醬的一般配方有火腿；滷汁看不出滷過什麼
_PORK = r"豬|火腿|培根|香腸|臘肉|臘腸|臘味|午餐肉|貢丸|魚丸|肉鬆|肉燥|肉羹|排骨|大骨|五花|蹄膀|松阪|二層肉|梅花肉|胛心|叉燒|熱狗|油蔥酥|吉利丁|明膠|xo醬|滷肉|滷汁"
# 只寫「絞肉」「肉絲」：看不出是哪種肉，多半是豬肉，照擋。只用在菜名與食材（步驟裡的「肉絲」多半指前面的牛肉絲）。
_PORK_MAYBE = r"(?<![雞牛羊鴨鵝魚蝦蟹腿胸腩腱翅])(?:絞肉|肉絲|肉片|肉末|肉丁|肉塊|肉醬|肉餡|肉丸)|(?<![雞牛羊])里肌|(?<![雞牛羊柴魚布])高湯"
_BLOOD = r"豬血|鴨血|米血|血糕|血旺"
_ALCOHOL = r"酒|味醂|威士忌|白蘭地|伏特加|醉|紅糟"
_DAIRY = r"牛奶|鮮奶|奶油|奶粉|起司|乳酪|優格|優酪|煉乳|鮮乳|牛乳|羊乳|羊奶|乳清"
_EGG = r"蛋|美乃滋|沙拉醬|千島"
_ALLIUM = r"[蔥蒜韭]|蕗蕎"
_ROOT = r"馬鈴薯|洋芋|地瓜|番薯|芋|蘿蔔|薑|蓮藕|山藥|牛蒡|甜菜|大頭菜"
_RAW = r"生魚片|刺身|沙西米|生蠔|生牛肉|生拌|溏心|糖心|溫泉蛋|半熟|生蛋|生食|韃靼|泡菜|苜蓿芽"
_BIG_FISH = r"旗魚|鮪|鯊|油魚"
_PURINE = (
    r"肝(?!連)|腰子|腎|[豬雞鴨]心|肚(?!子)|[大小]腸|腸旺|胗|內臟|高湯|湯塊|滷肉|滷汁|大骨|雞精|雞晶|乾香菇|鯧|鰱|虱目|吳郭|烏魚(?!子)|小魚乾|吻仔|丁香魚|沙丁|"
    r"干貝|扇貝|蛤|蜊|蜆|蚌|蟶子|海瓜子|牡蠣|蚵|淡菜"
)
_SUGAR = r"糖|蜂蜜|味醂|煉乳|甜麵醬|甜辣醬|照燒醬|可樂|汽水|果醬|蜜餞"
_GLUTEN = (
    r"麵|小麥|大麥|黑麥|燕麥|麥芽|麥片|吐司|水餃|餛飩|饅頭|餅乾|醬油|蠔油|味噌|大醬|豆瓣|辣椒醬|沙茶|伍斯特|咖哩塊|照燒|啤酒|"
    r"貢丸|魚丸|香腸|火腿|午餐肉|甜不辣|黑輪|竹輪|素雞|酥炸粉|"
    r"烤肉醬|豆醬|蒜[蓉泥]醬|和風醬|蔭油|xo醬|湯塊|雞粉|雞晶|滷汁|滷肉|蒸肉粉|粉蒸粉|五香豆干"
)  # 醬油、味噌與加工肉品一般含小麥
_NO_ALCOHOL_WORDS = re.compile("無酒精|去酒味|酒家菜")
_NO_EGG = re.compile("(?:無蛋|素)(?:美乃滋|沙拉醬)|無蛋|蛋白質")
_NO_SUGAR = re.compile("代糖|無糖|赤藻糖醇|糖心")


def _names(row):
    """菜名與食材；網路食譜連「可能含」標記與網頁原文一起看。"""
    tags = [t for t in row.get("tags") or () if isinstance(t, str)]
    return [
        norm(str(t))
        for t in (
            row.get("title", ""),
            *(i.get("name", "") for i in row.get("ingredients") or ()),
            *(t.split(":", 1)[1] for t in tags if t.startswith("可能含:")),
            *filter(None, [row.get("safety_text")]),
        )
    ]


def _steps(row):
    return [norm(str(t)) for t in row.get("steps") or ()]


def _has(texts, pattern, fine=None):
    p = re.compile(pattern, re.I)
    return any(p.search(fine.sub(" ", t) if fine else t) for t in texts)


def _tagged(row, *categories):
    return any(f"過敏原:{c}" in (row.get("tags") or ()) for c in categories)


# ── 各種限制的檢查：回傳 True＝可以列出 ──────────────────────
def _no_meat(r):
    return not _has([*_names(r), *_steps(r)], f"{_LAND}|{_SHELL}|{_FISH}", _FINE) and not _tagged(r, "魚類", "甲殼類")


def _no_egg(r):
    return not _has(_names(r), _EGG, _NO_EGG)


def _no_dairy(r):
    return not _has(_names(r), _DAIRY) and not _tagged(r, "牛奶羊奶")


def _no_allium(r):
    return not _has(_names(r), _ALLIUM)


_BROTH = re.compile(_FINE.pattern + "|(?:柴魚|鰹魚|魚骨)高湯|雞油菌")


def _no_land(r):
    return not _has([*_names(r), *_steps(r)], _LAND, _BROTH)


def _no_alcohol(r):
    return not _has([*_names(r), *_steps(r)], _ALCOHOL, _NO_ALCOHOL_WORDS)


def _no_pork(r):
    return not _has(_names(r), f"{_PORK}|{_PORK_MAYBE}|{_BLOOD}", _FINE) and not _has(_steps(r), _PORK, _FINE)


def _no_beef(r):
    return not _has([*_names(r), *_steps(r)], "牛|咖哩塊|吉利丁|明膠", _FINE)


def _halal(r):
    return _no_pork(r) and _no_alcohol(r) and not _has(_names(r), _BLOOD + "|田雞")


def _kosher(r):
    if not _no_pork(r) or _has(_names(r), _BLOOD + "|田雞|鰻|鯰|鯊|魟|旗魚|白帶魚|油魚|土虱"):
        return False
    if _has([*_names(r), *_steps(r)], _SHELL, _FINE) or _tagged(r, "甲殼類"):
        return False
    return _no_dairy(r) or not _has(_names(r), "[雞鴨鵝牛羊]|肉(?!魚)", _FINE)  # 肉（含禽肉、肉高湯）與奶不同時出現


def _jain(r):
    return (
        _no_meat(r)
        and _no_egg(r)
        and _no_allium(r)
        and _no_alcohol(r)
        and not _has(_names(r), _ROOT + "|蜂蜜|[香洋蘑草鮑]菇|菇")
    )


def _pregnant(r):
    return (
        _no_alcohol(r)
        and not _has([*_names(r), *_steps(r)], _RAW)
        and not _has(_names(r), _BIG_FISH)
        and "沙拉" not in str(r.get("title", ""))
    )


def _gout(r):
    return _no_alcohol(r) and not _has(_names(r), _PURINE, _FINE)


def _low_sugar(r):
    return not _has(_names(r), _SUGAR, _NO_SUGAR)


def _gluten_free(r):
    return not _has(_names(r), _GLUTEN) and not _has(_steps(r), "麵粉|醬油") and not _tagged(r, "含麩質穀物")


def _all(*checks):
    return lambda r: all(c(r) for c in checks)


_DOCTOR = "這不是醫療建議，請依醫師或營養師指示"
_LABELS = "醬料等加工品請自行看成分標示"
# 代號 → (名稱, 檢查, 畫面說明, 提醒)
TABLE = {
    "plain": ("素食", _no_meat, "已排除肉、海鮮與葷高湯，可能含蛋、奶、蔥蒜（要更嚴格可以說「全素」）", _LABELS),
    "vegan": (
        "全素",
        _all(_no_meat, _no_egg, _no_dairy, _no_allium, lambda r: not _has(_names(r), "蜂蜜")),
        "已排除肉、海鮮、蛋、奶與蔥蒜韭",
        _LABELS,
    ),
    "allium": ("五辛素", _all(_no_meat, _no_egg, _no_dairy), "已排除肉、海鮮、蛋與奶，可能含蔥蒜", _LABELS),
    "ovo_lacto": ("蛋奶素", _all(_no_meat, _no_allium), "已排除肉、海鮮與蔥蒜韭", _LABELS),
    "ovo": ("蛋素", _all(_no_meat, _no_dairy, _no_allium), "已排除肉、海鮮、奶與蔥蒜韭", _LABELS),
    "lacto": ("奶素", _all(_no_meat, _no_egg, _no_allium), "已排除肉、海鮮、蛋與蔥蒜韭", _LABELS),
    "pesc": ("海鮮素", _no_land, "已排除肉類與肉高湯，可能含海鮮、蛋、奶", _LABELS),
    "jain": ("耆那教飲食", _jain, "已排除肉、海鮮、蛋、酒、蜂蜜、菇類、蔥蒜與根莖類", _LABELS),
    "halal": (
        "清真",
        _halal,
        "已排除豬肉、酒類（含米酒、味醂）、血製品與來源不明的高湯",
        "不等於清真認證：雞牛羊肉請用清真認證的，醬油、味噌可能含微量酒精，海鮮依教派不同",
    ),
    "kosher": (
        "猶太潔食",
        _kosher,
        "已排除豬肉、貝蝦蟹、花枝類、無鱗魚，且肉與奶不同道",
        "不等於潔食認證：肉類與酒請用有認證的，廚具也要分開",
    ),
    "no_beef": ("不吃牛", _no_beef, "已排除牛肉與牛油類", _LABELS),
    "no_pork": ("不吃豬", _no_pork, "已排除豬肉、豬肉加工品與來源不明的高湯", _LABELS),
    "no_alcohol": ("不含酒", _no_alcohol, "已排除酒類（含米酒、味醂）", _LABELS),
    "pregnant": ("孕期", _pregnant, "已排除酒類、生食與半熟蛋、生菜沙拉，以及旗魚、鮪魚等大型魚", _DOCTOR),
    "gout": ("痛風", _gout, "已排除內臟、肉湯高湯、酒類、乾香菇與高普林的魚貝", _DOCTOR),
    "low_sugar": (
        "不加糖",
        _low_sugar,
        "已排除加糖、蜂蜜與甜醬的菜；沒有計算飯麵等醣量，糖尿病仍要自己控制份量",
        _DOCTOR,
    ),
    "low_salt": ("少油少鹽", is_low_oil_low_salt, "只列估算後少油少鹽的菜", _DOCTOR),
    "gluten_free": (
        "無麩質",
        _gluten_free,
        "已排除麵食、麵粉，以及一般含小麥的醬油、味噌與加工肉品",
        "乳糜瀉患者請認明無麩質標示，並注意交叉接觸",
    ),
    "dairy_free": ("無乳製品", _no_dairy, "已排除牛奶、奶油、起司等乳製品", _LABELS),
    "kidney": (
        "腎臟病（無法篩選）",
        lambda r: True,
        "腎臟病要計算鉀、磷與蛋白質，這裡判斷不了，以下沒有替你篩選",
        _DOCTOR,
    ),
}
KEYS = tuple(TABLE)
MEATLESS = ("plain", "vegan", "allium", "ovo_lacto", "ovo", "lacto", "pesc")  # 同時只有一種，後說的取代先說的
SHARED = "shared"  # 有人吃素、其他人要吃葷：葷素都列並標示。只放寬吃素這一項，過敏與其他限制仍然整桌都排除
_AS_ALLERGEN = {"gluten_free": "含麩質穀物", "dairy_free": "牛奶羊奶"}  # 另外用過敏的規則再擋一次（同義詞、衍生品）

# ── 聽懂 ────────────────────────────────────────────────
_NOT_WORD = r"(?<![因元味樸朴維毒激色葉葷])"  # 因素、味素、維生素、葷素都可以
_VEG = re.compile(
    r"(?:(?:全|純|蛋奶|奶蛋|蛋|奶|五辛|方便|鍋邊|[吃茹煮做想來點])素(?:食者?|菜|料理|的)?"
    r"|"
    + _NOT_WORD
    + r"素(?:食者?|菜|料理|的)|"
    + _NOT_WORD
    + r"素(?=[湯麵飯粥餐鍋])|蔬食|[全純]植物|vegan|vegetarian)(?!"
    + _FAKE
    + ")",
    re.I,
)
_CANT = r"(?:不(?:能|可以?|要|想)?(?:吃|喝|含|有|加|碰)*|無|戒|對)"
SAY = [
    (k, re.compile(p, re.I))
    for k, p in (
        ("pesc", r"(?:吃)?(?:海鮮素|魚素)|pescatarian"),
        ("jain", "耆那教?徒?"),
        ("halal", "清真|穆斯林|回教徒?|伊斯蘭教?徒?|halal"),
        ("kosher", "猶太(?:教徒?|人|潔食)?|潔食|kosher"),
        ("no_beef", "印度教徒?"),
        ("pregnant", "懷孕|孕婦|孕期|有身孕|備孕|準媽媽"),
        ("gout", "痛風|尿酸(?:過?高)?|[高低]?普林"),
        ("low_sugar", r"糖尿病?|血糖(?:過?高)?|[控戒減]糖|[無少低]糖|不(?:要)?加糖"),
        (
            "low_salt",
            "高血壓|血壓(?:過?高)|低鈉|少油少鹽|[少低減]鹽|(?<![不太])清淡|減肥|減重|瘦身|低卡|低熱量"
            "|低脂(?![鮮牛羊]?奶|優格|優酪|起司|乳酪)|少油(?![炸煎])"
            "|不(?:要|想要?)?太(?:油|鹹)(?![炸煎條飯麵菜蔥豆雞酥])",  # 「清淡一點」「在減肥」「不要太油」（jim #21、#22）
            # 菜名、食材裡的字不算：低脂牛奶、少油炸（＝少吃油炸）、鹹酥雞

        ),
        ("gluten_free", _CANT + "?麩質(?:過敏|不耐)?|乳糜瀉|無麩|gluten[- ]?free"),
        ("dairy_free", _CANT + "?乳糖(?:不耐症?)?|[無不]含?(?:乳製品|奶製品)"),
        (
            "no_alcohol",
            "(?:對)?酒精?(?:會)?過敏|無酒精|戒酒|(?<!要)(?<!能)不(?:能|可以?|要)?(?:喝|碰|加|放|含|沾)+酒精?",
        ),
        ("kidney", "腎臟病|腎病|洗腎|腎功能不(?:好|全)|透析"),
    )
]
_NO = re.compile(r"(?:(?<!要)不(?:想|要|用|必|是|算)?|別|(?<!有)沒有?|非)(?:再|要|想|吃|煮|做|用|是|在|有)*$")
_RESET = re.compile(
    "(?:取消|不用管|不管|清除)(?:所有|全部|我的|這些)*(?:飲食)?(?:限制|禁忌|忌口)|葷素(?:都|皆)|沒有(?:任何)?飲食限制"
)
_CLAUSE = re.compile(r"[^，,。；;！!？?\n]+[，,。；;！!？?\n]?")
_ASKING = re.compile("[嗎呢?？]|什麼|甚麼|哪|不可以|不能")
_OTHERS = re.compile(
    r"(?:其[他它]|其餘|剩下)的?(?:家人|朋友|客人|大家|人|[一二兩三四五六七八九\d]+[個位]人?)?(?:還是|都|也|就)*"
    r"(?:(?:想|要|可以|能|會|得)*(?:有|吃)(?:點|些|一點)?([^，,。；;！!？?\s不]{0,6}?(?:肉|葷|海鮮|魚|蝦|雞|鴨|牛排|豬排)[^，,。；;！!？?\s的]{0,3})的?|(?:不是|不|沒有?)吃素的?)"
)
_ALL_VEG = re.compile(r"(?:大家|全家|所有人|全部的?人|我們)(?:都|全部|一起)+(?:是|要|想)*吃[全蛋奶]*素")
# 「我媽過敏蝦」：稱呼要放進「過敏X」那段，否則「X過敏」那段會先把「我媽」當成 X 吃掉
_KIN = "媽媽?|爸爸?|老媽|老爸|老公|老婆|先生|太太|小孩|孩子|兒子|女兒|女友|男友|朋友|家人|阿嬤|阿公|奶奶|爺爺|外婆|外公|弟弟?|妹妹?|哥哥?|姊姊?|姐姐?|寶寶|同事|室友"
_ALLERGY = re.compile(
    r"對([^，,。；;！!？?\s過]{1,16}?)(?:都|會|有|嚴重|很)*過敏"
    r"|(?<![不沒])(?:我|他|她|你|妳)?的?(?:" + _KIN + r")?(?:會|有)?過敏(?!原)([^，,。；;！!？?\s的想要吃喝]{1,12})"  # 「我過敏蝦子」「我媽過敏蝦」
    r"|([^，,。；;！!？?\s過對]{1,12}?)(?:會|有)?過敏(?!原)"
)
_NOT_ALLERGIC = re.compile(
    r"(?:不|沒有?)(?:會|再)?對([^，,。；;！!？?\s過]{1,16}?)過敏|對([^，,。；;！!？?\s過]{1,16}?)(?:已經)?(?:不|沒有?)(?:會|再)?過敏"
)
# 「不能吃」是長期限制，要記住；「不要」「不想吃」只管這一次（recipe_chat.NEGATIVE → Wish.avoid）。
_CANNOT = re.compile(
    r"(?<![能可以敢要])(?<!不是)(?:不(?:能|可以?|敢|太敢|太能|太可以|大能)(?:再)?(?:吃|喝|碰|有)+|(?:很少能|沒辦法|無法)(?:吃|喝|碰)+(?!到)|不[吃碰]|從來?不[吃碰]|忌(?:吃|食)|討厭)"
    r"((?:(?![也又]不[吃碰])[^，,。；;！!？?\s的吃想]){1,16})"  # 「不吃牛也不吃羊」：名稱停在「也不吃」前，後面的「不吃羊」另外算（「也不喝牛奶」由 _SPLIT 分開）
)
_NOT_OK = re.compile(
    r"([^，,。；;！!？?\s的不]{1,12}?)(?:我|他|她|我們|他們)?(?:都|也|真的|實在)*(?:不行|不OK|不ok|碰不得|吃不得|不能碰)"
    r"(?![了嗎呢吧?？]|啦?[?？])"  # 「蛋不行了」是壞掉、「蝦不行嗎」是在問
)
# 「今天沒辦法吃牛排」是這一次；「很少能吃到牛排」說的是機會（_CANNOT 的「吃」後面不能接「到」）。這些不是長期不能吃；
# 「很少能吃蛋」「沒辦法吃蛋」照樣是限制。
_THIS_TIME = re.compile("今天|今晚|今日|這次|這餐|這頓|這週|這禮拜|這星期|現在|最近|等一下|晚點|明天|待會")


def _cannot_counts(text, m) -> bool:
    """這個「不能吃X」算長期限制：「沒辦法吃、無法吃」前面同一段有今天、這次這類說法時不算。"""
    if not re.match("很少能|沒辦法|無法", m.group(0)):
        return True
    start = max(text.rfind(c, 0, m.start()) for c in "，,。；;！!？?\n") + 1
    return not _THIS_TIME.search(text[start : m.start()])


def _not_ok_counts(m) -> bool:
    """「花生不行」算忌口；「我覺得雞肉不行」是評語、「沒有蛋不行」是一定要有蛋。"""
    return not re.search("覺得|認為|感覺|好像|^沒", m.group(1))
_CAN = re.compile(r"(?<!不)(?:可以|能|改|想|要)(?:開始|再)?吃([^，,。；;！!？?\s的了]{1,8})")
_SPLIT = re.compile("[、和跟與或及]|還有|以及|[也又]不?(?:吃|喝|碰)?|但是?|不過|可是")  # 「蛋也不喝牛奶」「海鮮但魚可以」
_WHO = (
    r"(?:(?:因為|適合|給|我們?|家人|大家|全家|家裡|家中|其中[一二兩三][個位]人?|爸爸?|媽媽?|爸媽|先生|太太|老公|老婆|女友|男友|朋友|同事|客人|小孩|孩子|兒子|女兒|長輩|奶奶|爺爺|阿公|阿嬤|她|他|有人|有個|有位|一位|其中)+"
    r"(?:目前|現在|也|都|不?是|有|沒有?|不|在|得了?|信|會|正在|體質)*|(?:有沒有|沒有?|不是?|是|有))?"
)
_TAIL = r"(?:的)?(?:患者|病人|朋友|同事|客人|人|友|族|飲食|餐|食物|食品|不耐症?|體質)?(?:也?可以吃的?|也?能吃的?|適合的?|要?(?:來|一起)(?:我?們?家)?(?:吃飯|作客|聚餐))?"

_NOT_FOOD = re.compile("花粉|塵|灰|毛|貓|狗|藥|金屬|乳膠|陽光|冷空氣|香水|什麼|甚麼|哪|任何|東西|這|那|體質|皮膚|症")


# 魷魚類：主檔只收了魷魚、透抽、中卷、花枝；柔魚、墨魚不能因為尾字當成「魚」，烏賊、軟絲、鎖管、小管的忌口不能漏掉。
SQUIDS = ("柔魚", "墨魚", "烏賊", "軟絲", "鎖管", "小管", "魷魚", "透抽", "中卷", "小卷", "花枝")
_SQUID = r"柔魚|墨魚|烏賊|軟絲|鎖管|小管|魷|透抽|[小中]卷|花枝"
_QUOTES = re.compile("[\"'“”‘’「」『』()（）\\[\\]【】〈〉《》]")


@lru_cache(maxsize=1)
def _known():
    # fmt: off
    return frozenset(norm(n) for n in (
        *food_names(), *ALLERGEN_CATEGORIES, *(v for x in ALLERGEN_CATEGORIES.values() for v in x), "蝦", "蟹", "蛋",
        "魚", "奶", "蔥", "蒜", "薑", "牛", "羊", "豬", "雞", "鴨", "鵝", "菇", "芋頭", "堅果", "海鮮", "甲殼",
        "帶殼海鮮", "麩質", "牛奶", "奇異果", "鳳梨", "草莓", "芒果", "水蜜桃", "香蕉", "蜂蜜", "芹菜", "小麥",
        "貝類", "酒", "酒精", "肉", "肉類", "葷", "葷食", "內臟", *SQUIDS,
    ))
    # fmt: on


# ── 過敏、忌口打錯字（「雞旦」）：和小幫手 routing.restore 同一套（字數相同、只差一個字）。只用在加限制，不用在取消。
# 兩個字的名稱只差一字的很多（雞旦：雞蛋、雞肉、雞腿…），而且食材表沒收的真食材也會像錯字（酪梨／鳳梨）：
# 差的那個字要是常見的同音、形近字（typos.SOUND_ALIKE，和對話推薦同一張表；胡椒粉 ≠ 辣椒粉）。還是有幾個就全部加上（過敏寧可多擋），
# 超過 MAX_GUESSES 個就不猜（全擋會擋掉半個食譜庫，限制的數量也有上限），畫面請使用者再確認。
MAX_GUESSES = 3


@lru_cache(maxsize=256)
def guesses(typed) -> tuple:
    """打錯的名稱可能是哪些（已排序）；認得的字、猜不出來或太多個都回空的。"""
    known = _known()
    if typed in known or len(typed) < 2:
        return ()
    hits = sorted(n for n in known if one_off(typed, n))
    alike = [n for n in hits if any(SOUND_ALIKE.get(a) == b for a, b in zip(typed, n) if a != b)]
    hits = alike  # 只認常見的同音、形近錯字（酪梨不是鳳梨打錯、胡椒粉不是辣椒粉打錯；2027-01-01 三個字以上也一樣）
    return tuple(hits) if len(hits) <= MAX_GUESSES else ()


def unsure(typed) -> bool:
    """不認得、又和好幾個名稱只差一個字（猜不出是哪個）。"""
    return typed not in _known() and not guesses(typed) and sum(one_off(typed, n) for n in _known()) > MAX_GUESSES


def _fixed(text):
    """限制裡不認得的字：還原的名稱（從長的後段開始找：「我雞旦」→ 雞旦 → 雞蛋）與打的字。"""
    part = norm(text.strip())
    for n in range(len(part), 1, -1):
        typed = part[-n:]
        if guesses(typed) or unsure(typed):
            return typed, list(guesses(typed))
    return None, []


def _lead(text):
    """「過敏X」的 X：整段認不出時取開頭認得的名稱（「蝦以外都可以」→ 蝦）。"""
    if not text or _foods(text):
        return text
    return next((text[:n] for n in range(len(text) - 1, 0, -1) if norm(text[:n]) in _known()), text)


def _foods(text, loose=False, tail=False, fix=False):
    """「蝦、蟹跟花生醬」→ 認得的食材或過敏原類別。loose（明說「對X過敏」）時不認得的也留下來比對，不能默默忽略；花粉、塵蟎除外。
    fix（加限制時）：打錯的字另外加上還原的名稱，打的字也留著（只會更嚴）。"""
    known = _known()
    out = []
    for part in _SPLIT.split(_QUOTES.sub("", text)):  # 「花生」、"豬肉"：引號括號不是名稱的一部分
        if norm(part.strip()) in ("蛋奶", "奶蛋"):  # 「蛋奶都不行」
            out += ["蛋", "牛奶"]
            continue
        part = norm(
            re.sub(r"(?<=蝦)子$", "", part.strip())  # 「蝦子」就是蝦
        )
        part = norm(
            re.sub("^(?:吃|喝|碰|任何|所有|一切)|(?:類|製品|之類|都|等|了|食物|料理|的東西|[啦喔耶吧呢啊哦欸])+$", "", part.strip())
        )
        hit = (
            part
            if part in known
            else next((part[-n:] for n in range(len(part) - 1, 0, -1) if part[-n:] in known and (n >= 2 or tail)), None)
        )  # tail：「女兒蛋過敏」「吃到蝦會過敏」只看最後的食材

        if hit:
            out.append(hit)
            continue
        typed, real = _fixed(part) if fix and part and not _NOT_FOOD.search(part) else (None, [])
        if loose and part and not _NOT_FOOD.search(part):
            out.append(part)
        elif typed:
            out.append(typed)
        elif fix and _PART.fullmatch(part):
            out.append(part)  # 「不吃鴨血」：字表外的部位名照記
        out += real
    return out


# fmt: off
_CANNOT_KEYS = {
    "牛": "no_beef", "牛肉": "no_beef", "豬": "no_pork", "豬肉": "no_pork", "酒": "no_alcohol", "酒精": "no_alcohol",
    "麩質": "gluten_free", "小麥": "gluten_free", "麵粉": "gluten_free", "葷": "plain", "葷食": "plain", "肉": "pesc",
    "肉類": "pesc",
}
# fmt: on
_SAME = {"奶": "牛奶"}


def _veg_kind(word):
    word = word.lower()
    return (
        "vegan"
        if re.search("[全純]素|植物|vegan", word)
        else "allium"
        if "五辛" in word
        else "ovo_lacto"
        if re.search("蛋奶|奶蛋", word)
        else "ovo"
        if "蛋素" in word
        else "lacto"
        if "奶素" in word
        else "plain"
    )


def _add(state, key):
    if key in MEATLESS:
        state[:] = [k for k in state if k not in MEATLESS]
    if key not in state:
        state.append(key)


# 沒說「過敏」但描述了反應：「吃蝦會起疹子」「喝牛奶會拉肚子」。AI 忙碌時也要認得，所以由程式認；認得的食材才算。
_REACTION = re.compile(
    r"(?:只要|每次|一)?(?:吃|喝|碰|沾)(?:到|了)?([^，,。；;！!？?\s不會就都]{1,8}?)"
    r"(?:就|都|會|很|嚴重|全身|皮膚|喉嚨|嘴巴|嘴唇|嘴|臉|眼睛|身體|肚子|發|起|長|變|呼吸|一直|開始|立刻|馬上)*"
    r"(?:紅?疹子?|癢|腫|氣?喘|困難|拉肚子|不舒服)"
)


def _reactions(text):
    return _REACTION.sub(lambda m: f"，對{m.group(1)}過敏，" if _foods(m.group(1)) else m.group(0), text)


# 「不能吃海鮮但魚可以」：只放寬忌口（no:）裡的魚；過敏照擋（2027-01-01 使用者同意）。
SEAFOOD_BUT_FISH = "海鮮（魚可以）"
_FISH_OK = re.compile(
    r"(?:但是?|不過|可是)?(?:魚|魚類)(?:的話|類)?(?:都|也|就)?"
    + r"(?<!不)(?:可以|能|ok|沒關係|沒問題)(?!不)(?:吃)?|(?<![不沒別])(?:可以|能)吃魚(?:類)?",
    re.I,
)


def _asked(text, m) -> bool:
    """m 後面到這一段結束有嗎、呢、問號：是在問（「魚可以嗎」「可以吃魚嗎？」）。"""
    end = re.search(r"[，,。；;！!？?\n]|$", text[m.end() :])
    return bool(re.search(r"[嗎呢?？]", text[m.end() : m.end() + end.end()]))


def _fish_ok(state, text):
    """說了「魚可以」才放寬；問「魚可以嗎」不算同意，照擋海鮮。"""
    if any(not _asked(text, m) for m in _FISH_OK.finditer(text)) and re.search("|".join(SEAFOOD_WORDS), text):
        no = ["no:" + w for w in SEAFOOD_WORDS]
        if any(k in state for k in no):
            state[:] = [k for k in state if k not in no]
            _add(state, "no:" + SEAFOOD_BUT_FISH)


def _apply(state, off, text):
    """依一句話更新 state；off 記下明確說「不是／沒有」的代號，AI 也不能再加回來。"""
    text = _reactions(text)
    others = _OTHERS.search(text)
    if others:
        text = _OTHERS.sub(" ", text)  # 「其他人要吃肉」說的不是吃素的那位，不能取消吃素
    if _ALL_VEG.search(text):
        state[:] = [k for k in state if k != SHARED]

    def add(key):
        _add(state, key)
        off.discard(key)

    def drop(*keys):
        state[:] = [k for k in state if k not in keys]
        off.update(keys)

    for clause in _CLAUSE.findall(text):
        if _RESET.search(clause):
            drop(*state, *KEYS)
            continue
        for m in _NOT_ALLERGIC.finditer(clause):
            drop(*("allergy:" + _SAME.get(f, f) for f in _foods(m.group(1) or m.group(2), loose=True)))
        rest = _NOT_ALLERGIC.sub(" ", clause)
        for key, p in SAY:
            for m in p.finditer(rest):
                (drop if _NO.search(rest[: m.start()]) else add)(key)
            rest = p.sub(" ", rest)
        for m in _ALLERGY.finditer(rest):
            for f in _foods(m.group(1) or _lead(m.group(2)) or m.group(3), loose=bool(m.group(1)), tail=True, fix=True):
                add(
                    {
                        "酒": "no_alcohol",
                        "酒精": "no_alcohol",
                        "小麥": "gluten_free",
                        "麵粉": "gluten_free",
                        "麩質": "gluten_free",
                    }.get(f)
                    or "allergy:" + _SAME.get(f, f)
                )
        rest = _ALLERGY.sub(" ", rest)
        for m in _CANNOT.finditer(rest):
            for f in _foods(m.group(1), fix=True) if _cannot_counts(rest, m) else ():
                add(_CANNOT_KEYS.get(f) or "no:" + _SAME.get(f, f))
        rest = _CANNOT.sub(" ", rest)
        for m in _NOT_OK.finditer(rest):
            for f in _foods(m.group(1), fix=True) if _not_ok_counts(m) else ():
                add(_CANNOT_KEYS.get(f) or "no:" + _SAME.get(f, f))
        rest = _NOT_OK.sub(" ", rest)
        for m in _VEG.finditer(rest):
            if _NO.search(rest[: m.start()]):
                drop(*MEATLESS)
            else:
                add(_veg_kind(m.group(0)))
        if not _ASKING.search(clause):
            for m in _CAN.finditer(_VEG.sub(" ", rest)):
                for f in _foods(m.group(1)):
                    if f in ("肉", "肉類", "葷", "葷食"):
                        drop(*MEATLESS)
                    elif not re.search("[想要]吃", m.group(0)):
                        drop("no:" + _SAME.get(f, f), *filter(None, [_CANNOT_KEYS.get(f)]))  # 「想吃X」不取消限制
    _fish_ok(state, text)


def _share(state, text):
    if _OTHERS.search(text) and any(k in MEATLESS for k in state) and SHARED not in state:
        state.append(SHARED)
    if SHARED in state and not any(k in MEATLESS for k in state):
        state.remove(SHARED)


def resolve(message: str, history=(), known=()) -> tuple[list[str], set[str]]:
    """(這次要套用的限制, 明確否定過的代號)。known 是前端帶回來的；history 由舊到新再走一遍，最後才是這次的話。"""
    state = [k for k in dict.fromkeys(known) if valid(k)]
    off = set()
    for text in (*history, message):
        _apply(state, off, text)
        _share(state, text)
    return state, off


def valid(key: str) -> bool:
    return key == SHARED or key in TABLE or bool(re.fullmatch(r"(?:allergy|no):[^\s:]{1,20}", key))


# AI 說有限制時，這次的對話裡至少要有一個相關的字才採信（小模型會亂填）。
HINT = re.compile(
    "教|信仰|宗教|信奉|齋|素|葷|戒|忌|孕|胎|寶寶|過敏|不耐|病|症|痛風|血糖|血壓|尿酸|腎|不[能可]|不吃|不碰|不沾|限制|禁|印尼|馬來|中東|印度|以色列"
)


def from_model(keys, text, state, off):
    """把 AI 聽出來的限制併進來；只會變嚴，不會取消使用者說過的。"""
    if not HINT.search(text):
        return
    for k in keys:
        if k in off or k in state or (k in MEATLESS and any(s in MEATLESS for s in state)):
            continue
        _add(state, k)


_PHRASES = [
    re.compile(_WHO + "(?:" + p.pattern + ")" + _TAIL, re.I)
    for p in (_RESET, _NOT_ALLERGIC, *(p for _, p in SAY), _ALLERGY, _CANNOT)
]
_VEG_PHRASE = re.compile(_WHO + "吃?(?:" + _VEG.pattern + ")", re.I)


# 吃素的例外：「但蛋跟牛奶可以」「不過可以吃蛋」說的是可以吃，不是想吃（2026-12-31）。
_OK_FOOD = r"(?:雞蛋|蛋|牛奶|鮮奶|奶|乳製品|奶製品|蛋奶|奶蛋)"
_OK_FOODS = _OK_FOOD + r"(?:(?:跟|和|與|及|、|還有)" + _OK_FOOD + r")*"
_NOT_AFTER = r"(?!不要|不加|不放|少|換|去掉|拿掉|省|免)"  # 「蛋可以不要嗎」是要拿掉蛋，不是例外
_NOT_BEFORE = r"(?<!不)(?<!不太)(?<!不大)(?<!很少)(?<!太少)(?<!沒)(?<!別)"  # 「不太能吃蛋」是限制，不是例外
_EXCEPTION = re.compile(
    r"(?:但是?|不過|可是)?(?:"
    + _OK_FOODS
    + r"(?:都|也)?"
    + _NOT_BEFORE
    + r"(?:可以|能|ok|沒關係|沒問題)"
    + _NOT_AFTER
    + r"(?:吃|喝)?|"
    + _NOT_BEFORE
    + r"(?:可以|能)(?:吃|喝)"
    + _OK_FOODS
    + r")",
    re.I,
)


def without_words(text: str) -> str:
    """拿掉「我是穆斯林」「對花生過敏」「不能吃牛肉」這類說法再解析，免得被當成想吃的東西。"""
    if _VEG.search(text):
        text = _EXCEPTION.sub(" ", text)
    # 「其他人要有肉」整句拿掉；「其他人想吃雞腿」留下雞腿
    text = _OTHERS.sub(lambda m: " " if not m.group(1) or m.group(1)[0] in "肉葷" else f" 想吃{m.group(1)} ", text)
    text = _reactions(text)
    if re.search("|".join(SEAFOOD_WORDS), text):
        text = _FISH_OK.sub(" ", text)  # 「不吃海鮮，但魚可以」的魚不是想吃的
    text = _NOT_OK.sub(lambda m: " " if _not_ok_counts(m) and _foods(m.group(1)) else m.group(0), text)  # 「花生不行」；「太辣不行」留著
    for m in _CANNOT.finditer(text):
        if not _foods(m.group(1)) or not _cannot_counts(text, m):
            return _VEG_PHRASE.sub(" ", _strip(text, skip=_CANNOT))  # 「不能吃太辣」：交給原本的「不要」處理
    return _VEG_PHRASE.sub(" ", _strip(text))


def _strip(text, skip=None):
    for p in _PHRASES[:-1] if skip else _PHRASES:
        text = p.sub(" ", text)
    return text


# ── 套用 ────────────────────────────────────────────────
def meaty(text) -> bool:
    return _has([norm(str(text))], f"{_LAND}|{_SHELL}|{_FISH}", _FINE)


def meatless(state) -> bool:
    """整桌都不能有葷的。"""
    return any((k in MEATLESS[:-1] and SHARED not in state) or k == "jain" for k in state)


# 對話裡說的過敏，另外擋一般配方含它的醬料（過敏的共用規則依清單 §3.2 不比對調味料）：只會更嚴。
_SHRIMP_SAUCE = "沙茶|xo醬|泡菜|蝦醬|泰式(?:紅|綠|黃)?咖哩醬|泰式酸辣醬"
_HIDDEN = (
    (("海鮮",), f"{_SHELL}|{_FISH}"),
    (("蝦", "蟹", "螃蟹", "龍蝦", "甲殼", "甲殼類", "帶殼海鮮", "蝦仁", "蝦米"), _SHRIMP_SAUCE),
    (("魚", "魚類"), f"{_FISH}|{_SHRIMP_SAUCE}"),
    (("牡蠣", "蚵仔", "貝類"), "蠔油"),
    (("花生",), "沙茶|沙嗲|(?<![芝胡])麻醬"),  # 台式麻醬有些摻花生（2026-12-31）
    (("大豆", "黃豆", "豆漿", "豆腐"), "醬油|味噌|大醬|豆瓣|豆豉|豆腐乳|甜麵醬|蠔油|照燒"),
    (("蛋", "雞蛋"), _EGG),
    (SQUIDS, _SQUID),  # 同是魷魚類的互相擋（過敏多半一起）
)


def _hidden(row, state):
    # 只有過敏才擋藏在醬料裡的（和 HEAD 一樣）；「不吃豆腐」「花生不行」是不喜歡，不擋醬油、沙茶（2027-01-01 pm 決定：不吃豆腐會擋掉 36% 的菜）
    allergy = {k.split(":", 1)[1] for k in state if k.startswith("allergy:")}
    return any(allergy & set(names) and _has(_names(row), p, _NO_EGG if p is _EGG else _FINE) for names, p in _HIDDEN)


# 「不想吃海鮮」「不吃海鮮」：主檔 200 樣只收了部分海鮮（沒有吳郭魚、鯽魚、蟹肉、蝦皮…），再用海鮮用字擋一次。只會更嚴。
# 只擋看得出是海鮮的（含蝦醬、蝦皮、魚露、柴魚）；蠔油、沙茶這類一般配方含海鮮的醬料不算，那是過敏才擋。
# 魚類、貝類、蝦蟹這幾個大類也一樣（2026-12-31）。
_MOLLUSK_SEEN = r"蚵|蛤|蜊|蜆|蚌|牡蠣|干貝|扇貝|瑤柱|淡菜|海瓜子|蟶子|九孔|鮑|螺肉|田螺|海螺|鳳螺|貝類"
_CRUST_SEEN = r"蝦|蟹|蟳|沙公|沙母"
SEAFOOD_WORDS = ("海鮮", "海產", "水產", "海鮮類")
_CLASSES = {
    **dict.fromkeys(SEAFOOD_WORDS, f"{_SHELL_SEEN}|{_FISH_SEEN}|xo醬"),  # XO 醬看名字就知道是干貝、蝦米做的
    **dict.fromkeys(("魚", "魚類", "海魚"), _FISH_SEEN),
    **dict.fromkeys(("貝類", "貝殼類", "貝"), _MOLLUSK_SEEN),
    **dict.fromkeys(("甲殼類", "甲殼", "蝦蟹", "蝦蟹類"), _CRUST_SEEN),
    SEAFOOD_BUT_FISH: f"{_SHELL_SEEN}|xo醬|墨魚|柔魚",  # 魷魚、章魚、鮑魚不是魚
    **dict.fromkeys(("帶殼海鮮", "有殼海鮮"), f"{_MOLLUSK_SEEN}|{_CRUST_SEEN}"),
}


def refused(texts, word) -> bool:
    """不想吃的大類（海鮮、魚類、貝類、蝦蟹）是否出現在這些文字（菜名、食材）裡；不是這類大類時回 False，交給一般的忌口比對。"""
    p = _CLASSES.get(word)
    return p is not None and _has([norm(str(t)) for t in texts], p, _FINE)


def suits(row: dict, state) -> bool:
    """食譜符不符合 TABLE 的限制（allergy:、no: 由 recipe_rules 用過敏與忌口的規則擋）。"""
    keys = [k for k in state if k in TABLE and not (SHARED in state and k in MEATLESS)]
    if keys and row.get("needs_translation"):
        return False  # 英文食譜，中文比對不出來
    no = [k.split(":", 1)[1] for k in state if k.startswith("no:")]
    if any(refused(_names(row), w) for w in no):
        return False
    return not _hidden(row, state) and all(TABLE[k][1](row) for k in keys)


def eaters(row: dict, state) -> str:
    """葷素都列時，這道是誰吃的："veg" 吃素的人可以吃（和只吃素時同一套檢查）、"meat" 有葷的、"" 都不是；沒有要分時回空字串。"""
    if SHARED not in state:
        return ""
    if suits(row, [k for k in state if k != SHARED]):
        return "veg"
    return "" if _no_meat(row) else "meat"


def veg_label(state) -> str:
    kind = next((TABLE[k][0] for k in state if k in MEATLESS), "素食")
    return f"吃{kind.removesuffix('食')}的人可以吃"


def food_ok(name: str, state) -> bool:
    return suits({"title": "", "ingredients": [{"name": name}]}, [k for k in state if k not in ("low_salt", "kidney")])


def limits(state) -> tuple[list[dict], list[dict]]:
    """(當成過敏擋的, 當成忌口擋的)，格式同家庭成員的飲食限制。"""
    allergens = [k.split(":", 1)[1] for k in state if k.startswith("allergy:")] + [
        _AS_ALLERGEN[k] for k in state if k in _AS_ALLERGEN
    ]
    avoid = [n for k in state if k.startswith("no:") for n in _avoid_names(k.split(":", 1)[1])]
    return [{"kind": "allergen", "name": n} for n in allergens], [{"kind": "avoid", "name": n} for n in avoid]


_NOT_A_FISH = re.compile("魷魚|章魚|鮑魚|墨魚|柔魚")


def _avoid_names(name):
    """忌口給共用規則擋的名稱；「海鮮（魚可以）」換成主檔裡不是魚的海鮮。"""
    if name != SEAFOOD_BUT_FISH:
        return [name]
    return ["蝦", "蟹", "貝類", *(n for n in FOOD_CLASSES["海鮮"] if _NOT_A_FISH.search(n) or not re.search(_FISH_SEEN, n))]


def shown(state) -> list[str]:
    """畫面用：清真、潔食已經包含不吃豬，不重複說；打錯字還原的那幾項併在打的字那一項說。"""
    restored = {
        f"{k.split(':', 1)[0]}:{g}" for k in state if k.startswith(("allergy:", "no:")) for g in guesses(k.split(":", 1)[1])
    }
    return [
        k
        for k in state
        if not (k == "no_pork" and {"halal", "kosher"} & set(state))
        and not (k == "no_alcohol" and "halal" in state)
        and k not in restored
    ]


# 字表外、但一看就是食材的部位名（牛肚、豬血、雞皮、雞腳）：和好幾個名稱只差一字，卻不是錯字，不提示
_PART = re.compile("[豬牛羊雞鴨鵝魚][肚血皮心肝腸腳爪翅頭舌胗骨腎尾蹄筋腱油]")


def label(key: str) -> str:
    if key == SHARED:
        return "其他人吃葷"
    if key in TABLE:
        return TABLE[key][0]
    kind, name = key.split(":", 1)
    said = "、".join(guesses(name)) or name
    text = f"對{said}過敏" if kind == "allergy" else f"不吃{said}"
    if guesses(name):
        return f"{text}（你打的是「{name}」）"
    return f"{text}（可能是錯字，請再確認）" if unsure(name) and not _PART.fullmatch(name) else text


def note(state) -> str:
    state = shown(state)
    said = [
        f"葷素都列，寫著「{veg_label(state)}」的才是素的（{TABLE[k][2]}）"
        if SHARED in state and k in MEATLESS
        else TABLE[k][2]
        for k in state
        if k in TABLE
    ]
    tips = [TABLE[k][3] for k in state if k in TABLE]
    named = lambda n: f"{'、'.join(guesses(n))}（你打的是「{n}」）" if guesses(n) else n
    allergy = [named(k.split(":", 1)[1]) for k in state if k.startswith("allergy:")]
    no = [named(k.split(":", 1)[1]) for k in state if k.startswith("no:")]
    if allergy:
        said.append(f"已排除過敏的{'、'.join(allergy)}")
        tips.append("過敏是文字比對，可能有漏網之魚，請再核對成分與交叉接觸")
    if no:
        said.append(f"已排除{'、'.join(no)}")
    return "；".join(dict.fromkeys([*said, *tips]))
