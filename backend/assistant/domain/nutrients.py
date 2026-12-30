"""營養資料的挑選規則：哪幾筆真的是使用者問的食材、問的是哪一種營養素。純規則，不碰資料庫。

推薦用的同義詞把雞胸、雞腿算成同一種（可以互相替代），但營養不同，這裡不能混用。
"""
import re

from ...food_knowledge.api import canonical, group

NUTRIENT = {"energy": ("熱量", "大卡"), "protein": ("蛋白質", "克"), "fat": ("脂肪", "克"), "carbs": ("碳水化合物", "克"),
            "sugar": ("糖", "克"), "sodium": ("鈉", "毫克"), "fiber": ("膳食纖維", "克")}
ASKED = (("energy", r"熱量|卡路里|大卡|[幾少]卡|卡數"), ("protein", r"蛋白質"), ("fat", r"脂肪|油脂|多少油|油(?:多|高|很)"),
         ("carbs", r"碳水|醣"), ("sugar", r"糖(?!尿)"), ("sodium", r"鈉|鹽"), ("fiber", r"纖維"))
MEATS = frozenset(("雞肉", "豬肉", "牛肉", "羊肉"))
OTHER_ANIMAL = {"雞": "火雞", "牛": "蝸牛"}  # 「火雞肉」「蝸牛肉」不是雞肉、牛肉
PROCESSED = re.compile(r"調味|強化|脫水|油炸|冷凍|加工|醃|罐|糖|乾|粉|酥|鬆|湯|餃|餅|糕|包子|麵|醬|飲料|布丁|香腸|火腿")
NOTE = re.compile(r"[（(].*|平均值")  # 「雞蛋(白殼)」「雞蛋平均值」都是雞蛋


def asked_nutrients(text: str) -> list[str]:
    """句子問的營養素；沒指名時看熱量。"""
    return [key for key, words in ASKED if re.search(words, text)] or ["energy"]


def is_meat(term: str) -> bool:
    return canonical(term) in MEATS


def equal_names(term: str) -> list[str]:
    """可以當成同一種食材來查的名稱，依優先順序分組；肉類不同部位不算。"""
    if is_meat(term):
        return [term, term[:-1]] if term.endswith("肉") and len(term) > 2 else [term]
    return [term, *sorted(group(term) - {term})]


def aliases(row) -> list[str]:
    return [a.strip() for a in re.split(r"[,，、;；/|\n]", row["aliases"]) if a.strip()]


def base(row) -> str:
    return NOTE.sub("", row["name"])


def choose(rows, term: str) -> tuple[list, list, tuple[str, ...]]:
    """→（就是這種食材的、只是名稱相近的、實際用來查的名稱）。平均值排在最前面。"""
    names = equal_names(term)
    for used in ([names[0]], names[1:]):
        same = [r for r in rows if base(r) in used or set(aliases(r)) & set(used)]
        if same:
            same = keep(same, lambda r: base(r) in names or not PROCESSED.search(r["name"]))
            # 官方把「地瓜」也列為豆薯的俗名：其他筆還有「番薯、甘薯」可以互相印證時，只對到一個俗名的不算
            if len(names) > 1 and not is_meat(term):
                same = keep(same, lambda r: base(r) in names or sum(n in r["name"] or n in r["aliases"] for n in names) > 1)
            hit = tuple(n for n in used if any(n == base(r) or n in aliases(r) for r in same))
            return sorted(same, key=lambda r: ("平均值" not in r["name"], r["name"])), [], hit
    if len(term) == 1:
        return [], [], ()  # 只有一個字又沒有完全相符的（魚、肉）：範圍太大
    other = OTHER_ANIMAL.get(term[0])
    near = [r for r in rows if not (other and other in r["name"]) and any(n in r["name"] or n in r["aliases"] for n in names if len(n) > 1)]
    near = keep(near, lambda r: close(r, names))  # 有雞胸肉時不列雞胸骨湯
    return [], sorted(near, key=lambda r: (not close(r, names), "平均值" not in r["name"], r["name"])), ()


def keep(rows, wanted):
    """只留符合的；都不符合時原樣保留。"""
    return [r for r in rows if wanted(r)] or rows


def close(row, names) -> bool:
    """名稱以這種食材結尾（紅番茄、去皮雞胸肉），而且不是加工品。"""
    return not PROCESSED.search(row["name"]) and any(n.endswith(tuple(names)) for n in (base(row), *aliases(row)))
