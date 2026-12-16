"""食材同義詞對照表：唯一的一份。格式為「標準名 ← 別名」。

用途（都只做「整個名稱」標準化後相等，不做部分字串比對）：
- 推薦：庫存與食譜食材的比對（雙向：同一組任兩個名稱視為同一種食材）。
- 效期估算／保鮮 tip：先用原名找規則，找不到再用標準名。
- 過敏／忌口：由 recipe_rules.terms() 展開成整組名稱，再做包含比對。

標準名（左邊）要用固定清單 v2 的寫法（例：紅蘿蔔、牛番茄，見 master_lists.W1_ITEMS）。
這不是完整的食材本體論；新增時請只放「同一種食材、彼此可以互相替代」的名稱。
"""
import unicodedata

SYNONYMS={
    "豬肉":("絞肉","豬絞肉","豬五花","豬五花肉","五花肉","梅花肉","里肌肉","豬里肌"),
    "雞肉":("雞胸肉","雞胸","雞腿","雞腿肉","雞柳"),
    "牛奶":("鮮奶","鮮乳","牛乳"),
    "雞蛋":("蛋",),
    "白飯":("米飯","飯"),
    "青蔥":("蔥",),
    "牛番茄":("番茄","蕃茄","大番茄"),
    "豆腐":("盒裝豆腐","板豆腐"),
    "大蒜":("蒜頭","蒜"),
    "紅蘿蔔":("胡蘿蔔",),
    # ── W1 擴充：台灣常見的不同叫法。只放「同一種食材、可以互相替代」的名稱。──
    # 刻意不放「土豆」：在台灣多指花生，放進馬鈴薯會讓花生過敏判斷出錯。
    "牛肉":("牛腩","牛腱","牛肋條","牛肉片"),
    "鮭魚":("三文魚",),
    # 不放單字「米」：過敏判斷用「包含」比對，「米」會被「蝦米」包含，害白米被誤判成蝦類過敏。
    "白米":("蓬萊米","在來米"),
    "高麗菜":("甘藍","捲心菜","包心菜"),
    "馬鈴薯":("洋芋",),
    "地瓜":("番薯","甘薯"),
    "洋蔥":("洋葱",),
    "玉米":("玉蜀黍",),
    "砂糖":("白砂糖","白糖"),
    "起司片":("乳酪片",),
}

def norm(s):
    return unicodedata.normalize("NFKC",s).strip().casefold()

GROUPS={norm(k):frozenset({norm(k),*(norm(a) for a in v)}) for k,v in SYNONYMS.items()}
CANONICAL={name:key for key,group in GROUPS.items() for name in group}
assert len(CANONICAL)==sum(len(g) for g in GROUPS.values()),"同一個名稱不能出現在兩組"

def canonical(name):
    """標準名（已正規化）；不在表中時回傳正規化後的原名。"""
    n=norm(name)
    return CANONICAL.get(n,n)

def same_food(a,b):
    return canonical(a)==canonical(b)

def group(name):
    """同一組的所有名稱（已正規化）；不在表中時只有自己。"""
    n=norm(name)
    return GROUPS.get(CANONICAL.get(n),frozenset({n}))
