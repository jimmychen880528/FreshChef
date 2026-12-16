"""食材分類與明確同義詞。輸出供人工確認，不建立入庫主檔。"""

import unicodedata
from typing import TypedDict


class IngredientClassification(TypedDict):
    category: str | None
    subcategory: str | None
    name: str | None


# 共用分類節點與已確認的名稱。None 表示大類下可直接保留品名。
TAXONOMY = {
    "蔬菜": ("葉菜", "根莖", "瓜果", "花菜", "豆莢", "芽菜"),
    "水果": ("柑橘", "瓜類", "核果", "漿果", "熱帶水果"),
    "肉類": ("牛", "豬", "雞", "羊", "鴨"),
    "海鮮": ("魚類", "甲殼類", "貝類", "頭足類"),
    "蛋": ("雞", "鴨"),
    "豆製品": ("豆腐", "豆乾", "其他"),
    "菇菌類": (),
    "乳製品": ("乳品", "起司", "奶油"),
    "穀物與主食": ("米類", "麵類", "雜糧"),
    "加工食品": ("肉類加工", "魚漿製品"),
    "其他": (),
}

VARIETIES = {
    ("蔬菜", "葉菜"): {
        "高麗菜": ("高丽菜", "green cabbage"),
        "紫高麗菜": ("紫高丽菜", "red cabbage"),
        "菠菜": ("波菜", "spinach"),
        "小白菜": (),
        "青江菜": (),
        "空心菜": ("蕹菜",),
        "大白菜": ("結球白菜",),
    },
    ("蔬菜", "根莖"): {
        "紅蘿蔔": ("胡蘿蔔", "红萝卜", "胡萝卜", "carrot"),
        "白蘿蔔": ("白萝卜", "daikon"),
        "馬鈴薯": ("土豆", "potato"),
        "地瓜": ("甘藷", "番薯"),
    },
    ("蔬菜", "瓜果"): {
        "牛番茄": ("牛蕃茄",),
        "小番茄": ("小蕃茄",),
        "小黃瓜": ("小黄瓜",),
        "絲瓜": ("丝瓜",),
        "苦瓜": (),
        "茄子": (),
    },
    ("蔬菜", "花菜"): {"青花菜": ("綠花椰菜", "broccoli"), "白花椰菜": ()},
    ("蔬菜", "豆莢"): {"四季豆": ("四季豆莢",), "豌豆莢": ("豌豆荚",)},
    ("蔬菜", "芽菜"): {"綠豆芽": ("绿豆芽",), "黃豆芽": ("黄豆芽",)},
    ("水果", "柑橘"): {"柳橙": ("柳丁",), "檸檬": ("柠檬",)},
    ("水果", "瓜類"): {"西瓜": (), "哈密瓜": ()},
    ("水果", "核果"): {"水蜜桃": (), "櫻桃": ("樱桃",)},
    ("水果", "漿果"): {"藍莓": ("蓝莓",), "葡萄": ()},
    ("水果", "熱帶水果"): {"鳳梨": ("菠蘿", "菠萝"), "芒果": (), "香蕉": ()},
    ("水果", None): {"蘋果": ("苹果",), "梨子": ("梨",)},
    ("肉類", "牛"): {"牛腱": ("牛腱肉",)},
    ("肉類", "豬"): {"豬肉片": ("猪肉片", "切片豬肉"), "豬里肌": ("豬里肌肉",)},
    ("肉類", "雞"): {"雞胸肉": ("雞胸", "鸡胸肉", "chicken breast"), "雞腿肉": ("鸡腿肉",)},
    ("肉類", "羊"): {"羊腿肉": ()},
    ("肉類", "鴨"): {"鴨胸肉": ("鴨胸", "鸭胸肉")},
    ("海鮮", "魚類"): {"鮭魚": ("三文魚", "鲑鱼"), "鯖魚": ("鲭鱼",)},
    ("海鮮", "甲殼類"): {"白蝦": ("白虾",)},
    ("海鮮", "貝類"): {"文蛤": ()},
    ("海鮮", "頭足類"): {"章魚": ("章鱼",), "魷魚": ("鱿鱼",)},
    ("蛋", "雞"): {"雞蛋": ("鸡蛋", "雞卵")},
    ("蛋", "鴨"): {"鴨蛋": ("鸭蛋",)},
    ("豆製品", "豆腐"): {"板豆腐": ("傳統板豆腐", "传统板豆腐"), "嫩豆腐": ()},
    ("豆製品", "豆乾"): {"五香豆乾": ("五香豆干",)},
    ("豆製品", "其他"): {"豆皮": ()},
    ("菇菌類", None): {"香菇": (), "杏鮑菇": ("杏鲍菇",), "金針菇": ("金针菇",)},
    ("乳製品", "乳品"): {"鮮奶": ("鮮乳", "鲜奶"), "優格": ()},
    ("乳製品", "起司"): {"切達起司": ("切達乳酪",)},
    ("乳製品", "奶油"): {"無鹽奶油": ("无盐奶油",)},
    ("穀物與主食", "米類"): {"白米": (), "糙米": ()},
    ("穀物與主食", "麵類"): {"烏龍麵": ("烏冬麵", "乌冬面")},
    ("穀物與主食", "雜糧"): {"燕麥": ("燕麦",)},
    ("加工食品", "肉類加工"): {"火腿": (), "培根": ()},
    ("加工食品", "魚漿製品"): {"魚板": ("鱼板",), "甜不辣": ()},
}

# 通用品名只能確認分類，或仍欠缺可區分同類品種的證據。
BROAD_NAMES = {
    ("蔬菜", None): ("青菜",),
    ("蔬菜", "葉菜"): ("白菜", "結球甘藍", "cabbage"),
    ("蔬菜", "瓜果"): ("番茄", "蕃茄", "tomato"),
    ("蔬菜", "花菜"): ("花椰菜",),
    ("肉類", "牛"): ("牛肉",),
    ("肉類", "豬"): ("豬肉", "猪肉"),
    ("肉類", "雞"): ("雞肉", "鸡肉"),
    ("肉類", "羊"): ("羊肉",),
    ("肉類", "鴨"): ("鴨肉", "鸭肉"),
    ("海鮮", "魚類"): ("魚類", "魚肉", "鱼肉"),
    ("海鮮", "甲殼類"): ("蝦類", "蝦", "虾"),
    ("豆製品", "豆腐"): ("豆腐",),
    ("豆製品", "豆乾"): ("豆乾", "豆干"),
    ("菇菌類", None): ("菇類",),
    ("乳製品", "起司"): ("起司", "乳酪"),
    ("乳製品", "奶油"): ("奶油",),
}


def ingredient_name_key(value: str | None) -> str:
    # 只正規化字元寬度、空白和大小寫。異寫必須明列於詞表。
    return " ".join(unicodedata.normalize("NFKC", value or "").split()).casefold()


def _build_index() -> dict[str, tuple[str, str | None, str | None]]:
    index = {}

    def register(names, match):
        for value in names:
            key = ingredient_name_key(value)
            if index.setdefault(key, match) != match:
                raise ValueError(f"食材分類映射衝突：{value}")

    for category in TAXONOMY:
        register((category,), (category, None, None))
    for subcategory, categories in _SUBCATEGORY_CATEGORIES.items():
        # 「瓜類」的日常用法也會涵蓋蔬菜，須有明確分類線索才使用。
        if len(categories) == 1 and subcategory not in TAXONOMY and subcategory != "瓜類":
            register((subcategory,), (categories[0], subcategory, None))
    for (category, subcategory), names in BROAD_NAMES.items():
        register(names, (category, subcategory, None))
    for (category, subcategory), entries in VARIETIES.items():
        if category not in TAXONOMY or subcategory is not None and subcategory not in TAXONOMY[category]:
            raise ValueError(f"食材分類節點未定義：{category}／{subcategory}")
        for name, aliases in entries.items():
            register((name, *aliases), (category, subcategory, name))
    return index


_SUBCATEGORY_CATEGORIES: dict[str, list[str]] = {}
for _category, _subcategories in TAXONOMY.items():
    for _subcategory in _subcategories:
        _SUBCATEGORY_CATEGORIES.setdefault(_subcategory, []).append(_category)
_NAME_INDEX = _build_index()


def classify_ingredient(
    raw_name: str | None, *, category: str | None = None, subcategory: str | None = None,
) -> IngredientClassification:
    """以原始候選查表。可另傳已知的分類，供未知或粗粒度的名稱使用。"""
    known_category = ingredient_name_key(category)
    known_subcategory = ingredient_name_key(subcategory)
    key = ingredient_name_key(raw_name)
    resolved_category, resolved_subcategory, name = _NAME_INDEX.get(key, (None, None, None))

    # 分類線索只補足已知層級。證據衝突時保留雙方一致的層級。
    if known_category in TAXONOMY:
        if name is None and key in TAXONOMY[known_category]:
            resolved_subcategory = key
        elif resolved_category is not None and resolved_category != known_category:
            return {"category": None, "subcategory": None, "name": None}
        resolved_category = known_category
    if resolved_category is None and known_subcategory in _SUBCATEGORY_CATEGORIES:
        categories = _SUBCATEGORY_CATEGORIES[known_subcategory]
        return {"category": categories[0] if len(categories) == 1 else None,
                "subcategory": known_subcategory, "name": None}
    if resolved_category is not None:
        supported = TAXONOMY[resolved_category]
        hint = known_subcategory if known_subcategory in supported else key if key in supported else None
        if hint is not None:
            if resolved_subcategory is not None and resolved_subcategory != hint:
                return {"category": resolved_category, "subcategory": None, "name": None}
            resolved_subcategory = hint
    return {"category": resolved_category, "subcategory": resolved_subcategory, "name": name}


def classification_display_name(classification: IngredientClassification) -> str | None:
    """產生前端可用的分類標籤，如「肉類（雞）」或「菇菌類」。"""
    category = classification["category"]
    subcategory = classification["subcategory"]
    if category and subcategory:
        return f"{category}（{subcategory}）"
    return category or subcategory
