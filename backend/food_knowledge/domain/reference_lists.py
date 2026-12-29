"""團隊固定清單 v2（W1，2026-12-11／12-12 更新）在程式裡的唯一一份。

規則：定版後不得自行改名稱或新增；要改先問該清單的負責人，改完通知全組，再改這個檔。
其他程式（匯入腳本、檢查、之後的設定頁）一律從這裡 import，不要各自再寫一份。
"""

# 第 1 節：W1 測試品項（只給測試與命名用，不載入資料庫）。
# 名稱寫法也是 VLM 提示詞與種子食譜的統一寫法（例：寫「牛番茄」不寫「大番茄」）。
W1_ITEMS = ("高麗菜", "菠菜", "小白菜", "紅蘿蔔", "牛番茄", "雞蛋", "雞胸肉", "豬肉片", "板豆腐")

# 和 W1 品項是同一種東西、但寫法不統一的名稱 → 清單上的寫法。
# 只放「一定是同一種」的名稱；豆腐、豬肉、雞肉不在這裡，因為不一定是板豆腐、豬肉片、雞胸肉。
NAME_FIXES = {"番茄": "牛番茄", "大番茄": "牛番茄", "蕃茄": "牛番茄", "胡蘿蔔": "紅蘿蔔"}

# 第 3.1 節：過敏原類別（11 類，依食藥署過敏原標示規定）→ 可單選的品種。
ALLERGEN_CATEGORIES = {
    "甲殼類": ("蝦", "蟹", "龍蝦"),
    "芒果": ("芒果",),
    "花生": ("花生",),
    "牛奶羊奶": ("牛奶", "羊奶", "起司", "奶油"),
    "蛋": ("雞蛋", "鴨蛋", "皮蛋", "鹹蛋"),
    "堅果類": ("核桃", "杏仁", "腰果", "開心果"),
    "芝麻": ("芝麻",),
    "含麩質穀物": ("麵粉", "麵條"),
    "大豆": ("黃豆", "板豆腐", "豆漿"),
    "魚類": ("鮭魚", "鯛魚", "鮪魚"),
    "亞硫酸鹽類": ("金針乾", "葡萄乾"),
}

# 第 4 節：廚具（固定 8 項）。食譜、LLM 提示詞、設定頁都只用這 8 個名稱。
KITCHENWARE = ("炒鍋", "平底鍋", "湯鍋", "電鍋", "烤箱", "氣炸鍋", "微波爐", "蒸籠")

# 第 5 節：菜系（固定 6 項）。每道食譜（含 LLM 產生的）都要標一個。
CUISINES = ("台式", "義式", "日式", "西式", "韓式", "東南亞")

# 食譜 tags 裡標過敏原的寫法：「過敏原:<11 類之一>」。
ALLERGEN_TAG_PREFIX = "過敏原:"

# API-021 辨識入庫的五種正式分類（蛋、豆、海鮮、肉、蔬菜）。
OFFICIAL_CATEGORIES = ("蛋", "豆", "海鮮", "肉", "蔬菜")


def recipe_problems(recipe: dict) -> list[str]:
    """檢查一道食譜是否符合固定清單；回傳問題清單，空清單＝符合。"""
    title = recipe.get("title", "?")
    problems = []
    if recipe.get("cuisine_tag") not in CUISINES:
        problems.append(f"{title}：菜系「{recipe.get('cuisine_tag')}」不在固定 6 項")
    for name in recipe.get("required_kitchenware") or []:
        if name not in KITCHENWARE:
            problems.append(f"{title}：廚具「{name}」不在固定 8 項")
    for tag in recipe.get("tags") or []:
        if isinstance(tag, str) and tag.startswith(ALLERGEN_TAG_PREFIX):
            category = tag.removeprefix(ALLERGEN_TAG_PREFIX)
            if category not in ALLERGEN_CATEGORIES:
                problems.append(f"{title}：過敏原類別「{category}」不在 11 類")
    for item in recipe.get("ingredients") or []:
        fixed = NAME_FIXES.get(item.get("name"))
        if fixed:
            problems.append(f"{title}：食材請寫「{fixed}」，不要寫「{item['name']}」")
    return problems
