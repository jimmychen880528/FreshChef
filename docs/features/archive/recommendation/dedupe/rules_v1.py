"""食譜分組規則第 1 版（實驗紀錄，已被第 2 版取代）。METHODS 是第一輪比較的 5 種方法。"""

import difflib, re, sys
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parents[5])]
from scripts import import_official_recipes as o


def method(r):
    t, s = r["title"], "".join(r["steps"])
    if re.search("湯$|羹$|湯品|鍋$", t):
        return "湯"
    for k, p in (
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
    ):
        if re.search(p, t):
            return k
    if re.search("烤箱|氣炸", s):
        return "烤"
    if re.search("蒸熟|蒸籠|蒸\\s*\\d|電鍋", s):
        return "蒸"
    if "滷" in s:
        return "滷"
    if re.search("燉|收汁", s):
        return "燉"
    if re.search("拌炒|翻炒|快炒|炒熟|炒軟|炒到|炒至|炒 ?\\d|略炒|炒勻|下鍋炒", s):
        return "炒"
    if re.search("煎", s):
        return "煎"
    if re.search("燙|滾水", s):
        return "燙"
    if "炒" in s:
        return "炒"
    return "煮" if "煮" in s else "涼拌"


FL = "醋嗆 糖醋 醋溜 味噌 韓式 泡菜 芥末 芥味 和風 蝦醬 腐乳 胡麻 麻醬 麻油 蠔油 咖哩 紅燒 蒜泥 鹽酥 三杯 宮保 沙茶 豆豉 塔香 照燒 麻婆 魚香 檸檬 梅 XO 茄汁 椒鹽 香辣 麻辣 酸辣 鹹蛋 金沙 奶油 起司 味醂 蜜汁 蔥油 泰式 日式 西式 剁椒 辣味 糖 醬燒 鹽麴 紅麴 茶香 麻辣 破布子 黑胡椒 豆瓣 百香 橙汁 鳳梨 藥膳 當歸".split()
flav = lambda t: frozenset(f for f in FL if f in t)
PART = "肚 肋 皮 頭 尾 膝 翅 腳 骨 腩 排".split()
part = lambda t: frozenset(p for p in PART if p in t)


def feats(x, y):
    a, b = x, y
    (t, g), (u, h) = o.dish(a), o.dish(b)
    diff = g ^ h
    named = any(
        any(
            n and n in z
            for n in {
                d,
                *(
                    o.norm(o.base_name(i["name"]))
                    for r in (a, b)
                    for i in r["ingredients"]
                    if o.canonical(o.base_name(i["name"])) == d
                ),
            }
        )
        for d in diff
        for z in (t, u)
    )
    egg = ("蛋" in t) != ("蛋" in u)
    return dict(
        ing=g == h,
        name=difflib.SequenceMatcher(None, t, u).ratio(),
        meth=method(a) == method(b),
        flav=flav(t) == flav(u),
        part=part(t) == part(u),
        egg=egg,
        named=named,
        near=len(diff) <= 1 and len(g & h) >= 2,
    )


METHODS = {
    "1 只比食材": lambda f: f["ing"],
    "2 食材＋菜名相似": lambda f: f["ing"] and f["name"] >= 0.8,
    "3 食材＋煮法": lambda f: f["ing"] and f["meth"],
    "4 食材＋煮法＋口味/部位/蛋": lambda f: f["ing"] and f["meth"] and f["flav"] and f["part"] and not f["egg"],
    "5 第4種，但可多一樣配角": lambda f: (
        (f["ing"] or (f["near"] and not f["named"] and f["name"] >= 0.8))
        and f["meth"]
        and f["flav"]
        and f["part"]
        and not f["egg"]
    ),
}
