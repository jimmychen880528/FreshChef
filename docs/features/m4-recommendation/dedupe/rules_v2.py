"""食譜分組規則第 2 版（實驗用，還沒接到網站）。規則由 Jimmy 標註兩輪後訂出；same_dish(a, b) 判斷兩道食譜算不算同一道。

同一道＝以下全部成立：
1. 主要食材相同（調味料、提味的蔥薑蒜不比，切法不管），蛋也要一致
2. 煮法相同（湯、蒸、烤、炒、燙…分開算）
3. 菜名的口味相同（醋嗆、蝦醬、麻香…），部位相同（肚、肋…）
4. 菜名寫出的薑、蒜、蔥、香菜、芝麻、枸杞、蝦米，另一道也要有用
"""

import re, sys
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parents[4])]
from scripts import import_official_recipes as o

METHODS = (
    ("蒸", "蒸"),
    ("烘", "烘"),
    ("烤", "烤|焗"),
    ("炸", "炸|鹽酥"),
    ("滷", "滷"),
    ("燉", "燉|紅燒|燒"),
    ("涼拌", "涼|拌|沙拉"),
    ("煎", "煎"),
    ("燙", "燙|水煮|白灼"),
    ("炒", "炒"),
)
STEPS = (
    ("烤", "烤箱|氣炸"),
    ("蒸", r"蒸熟|蒸籠|蒸\s*\d|電鍋"),
    ("滷", "滷"),
    ("燉", "燉|收汁"),
    ("炒", r"拌炒|翻炒|快炒|炒熟|炒軟|炒到|炒至|炒 ?\d|略炒|炒勻|下鍋炒"),
    ("煎", "煎"),
    ("燙", "燙|滾水"),
    ("炒", "炒"),
    ("煮", "煮"),
)
FLAVOURS = "醋嗆 糖醋 醋溜 味噌 韓式 泡菜 芥末 芥味 和風 蝦醬 腐乳 胡麻 麻醬 麻油 麻香 蠔油 咖哩 紅燒 蒜泥 鹽酥 三杯 宮保 沙茶 豆豉 塔香 照燒 麻婆 魚香 檸檬 梅 XO 茄汁 椒鹽 香辣 麻辣 酸辣 鹹蛋 金沙 奶油 起司 味醂 蜜汁 蔥油 泰式 日式 西式 剁椒 辣味 糖 醬燒 鹽麴 紅麴 茶香 破布子 黑胡椒 豆瓣 百香 橙汁 鳳梨 藥膳 當歸 醬爆 酸甜".split()
PARTS = "肚 肋 皮 頭 尾 膝 翅 腳 骨 腩 排 糕 餅 丸".split()
AROMATICS = {
    "薑": "薑",
    "青蒜": "蒜苗|青蒜",
    "蒜": "大蒜|蒜頭|蒜末|蒜蓉|蒜片|^蒜$",
    "蔥": "蔥",
    "香菜": "香菜",
    "芝麻": "芝麻",
    "枸杞": "枸杞",
    "開陽": "蝦米|開陽",
    "蝦米": "蝦米|開陽",
}


def method(r):
    t, s = r["title"], "".join(r["steps"])
    if re.search("湯$|羹$|湯品|鍋$", t):
        return "湯"
    return next((k for k, p in METHODS if re.search(p, t)), None) or next(
        (k for k, p in STEPS if re.search(p, s)), "涼拌"
    )


def words(t, vocab):
    return {w for w in vocab if w in t}


def named_aromatics(t):
    t = t.replace("洋蔥", "")
    return {k for k in ("薑", "青蒜", "蔥", "香菜", "芝麻", "枸杞", "開陽", "蝦米") if k in t} | (
        {"蒜"} if "蒜" in t.replace("青蒜", "") else set()
    )


def uses(r, k):
    return any(re.search(AROMATICS[k], i["name"].replace("洋蔥", "")) for i in r["ingredients"])


def has_egg(r):
    return any("蛋" in i["name"] for i in r["ingredients"])


def differences(a, b):
    """不算同一道的理由；空的就是同一道。"""
    t, u, out = a["title"], b["title"], []
    if o.dish(a)[1] != o.dish(b)[1]:
        out.append("主要食材不同")
    if has_egg(a) != has_egg(b):
        out.append("只有一道有蛋")
    if method(a) != method(b):
        out.append("煮法不同")
    if words(t, FLAVOURS) != words(u, FLAVOURS):
        out.append("口味不同")
    if words(t, PARTS) != words(u, PARTS):
        out.append("部位不同")
    if not all(uses(b, k) for k in named_aromatics(t)) or not all(uses(a, k) for k in named_aromatics(u)):
        out.append("菜名寫的提味料另一道沒用")
    return out


def same_dish(a, b):
    return not differences(a, b)
