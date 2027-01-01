"""錯字還原（小幫手與對話推薦共用同一套檢查）：打的字不認得、字表裡只差一個字的剛好一個，才改成那個名稱；兩個以上就不猜。"""
from functools import lru_cache
from .food_names import food_names
from .reference_lists import ALLERGEN_CATEGORIES

EXTRA_FOODS = frozenset({"豆花", "柔魚", "阿根廷柔魚", "魷魚絲", "花枝丸"})  # 不在食材字表、但本來就是食物的名稱：不能當成錯字改掉（豆花 ≠ 豆腐、柔魚 ≠ 肉魚）
# 網站廚具清單以外、但真的有的廚具：不能當成錯字改成清單裡的（烤盤 ≠ 烤箱）
OTHER_TOOLS = frozenset({"烤盤", "烤架", "電烤盤", "鐵板", "砂鍋", "鑄鐵鍋", "不沾鍋", "壓力鍋", "快鍋", "燜燒鍋", "蒸鍋", "快煮壺",
                         "電磁爐", "瓦斯爐", "果汁機", "調理機", "攪拌機", "烤麵包機", "鍋鏟", "砧板", "菜刀", "快煮鍋", "電子鍋"})

# 只差一個字還不夠：兩個字的（雞旦和雞蛋、雞肉、雞腿…都只差一字；酪梨不是鳳梨打錯）、三個字以上的（胡椒粉、紅椒粉都只和辣椒粉差一字）
# 都會把真的食材改掉。差的那個字要是常見的同音、形近錯字才算（高力菜 → 高麗菜、氣乍鍋 → 氣炸鍋）。
# 對話推薦（restore_sound）和過敏、忌口（diets.guesses）共用這一張表。
# fmt: off
SOUND_ALIKE = {
    "旦": "蛋", "退": "腿", "柔": "肉", "聰": "蔥", "匆": "蔥", "付": "腐", "叔": "椒", "焦": "椒", "才": "菜", "力": "麗", "利": "麗",
    "羅": "蘿", "玲": "鈴", "零": "鈴", "吵": "炒", "店": "電", "姑": "菇", "孤": "菇", "但": "蛋", "淡": "蛋", "乃": "奶", "迺": "奶",
    "菓": "果", "過": "果", "國": "果", "身": "生", "升": "生", "聲": "生", "昇": "生", "霞": "蝦", "瞎": "蝦", "匣": "蝦", "俠": "蝦",
    "謝": "蟹", "卸": "蟹", "械": "蟹", "人": "仁", "任": "仁", "脈": "麥", "賣": "麥", "于": "魚", "餘": "魚", "於": "魚", "漁": "魚",
    "逗": "豆", "痘": "豆", "之": "芝", "知": "芝", "嗎": "麻", "媽": "麻", "仙": "鮮", "先": "鮮", "線": "鮮", "機": "雞", "基": "雞",
    "鷄": "雞", "背": "貝", "被": "貝", "間": "堅", "兼": "堅", "壓": "鴨", "押": "鴨", "裡": "鯉", "里": "鯉", "乍": "炸",
    "采": "菜",
}
# fmt: on


@lru_cache(maxsize=1)
def known_names() -> tuple[str, ...]:
    """認得的食材與過敏原名稱（兩個字以上），長的在前。"""
    allergens = (n for k, v in ALLERGEN_CATEGORIES.items() for n in (k, *v))
    return tuple(sorted({n for n in (*food_names(), *allergens) if len(n) >= 2}, key=lambda n: (-len(n), n)))


def one_off(typed: str, name: str) -> bool:
    """兩個字以上、字數相同、只差一個字。"""
    return len(typed) >= 2 and len(typed) == len(name) and sum(a != b for a, b in zip(typed, name)) == 1


def sound_alike(typed: str, name: str) -> bool:
    """只差一個字，而且那個字是 SOUND_ALIKE 的同音、形近錯字（旦 → 蛋）。"""
    return one_off(typed, name) and all(a == b or SOUND_ALIKE.get(a) == b for a, b in zip(typed, name))


def restore(typed: str, words, known) -> str | None:
    """typed 是錯字時還原成哪個名稱：words 裡和它 sound_alike 的剛好一個才採用，兩個以上就不猜。
    known(typed) 為真（本來就認得）時不改。小幫手、對話推薦都用這一份。"""
    if not typed or known(typed):
        return None
    hits = {n for n in words if sound_alike(typed, n)}
    return hits.pop() if len(hits) == 1 else None


def restore_sound(typed: str, words, known) -> str | None:
    """兩個字的錯字（雞旦 → 雞蛋）：規則和 restore 相同，只是限定兩個字（對話推薦掃句子裡每兩個字用）。"""
    return restore(typed, words, known) if len(typed) == 2 else None
