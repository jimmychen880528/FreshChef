"""從已封存的 v2 資料匯出 W2 五類詞表，供維護時手動執行。"""

import argparse
import json
from pathlib import Path

from backend.m2.ingredient_classification import ingredient_name_key as key


SOURCE_CATEGORIES = {
    "蛋": "蛋", "豆製品": "豆", "海鮮": "海鮮", "肉類": "肉", "蔬菜": "蔬菜", "菇菌類": "蔬菜",
}
# 這些來源標準名有成品、油脂、調味或用途歧義，沿用 W2 範圍限制。
EXCLUDED_NAMES = {
    "豬油渣", "豬肩骨湯", "豬肋骨湯", "豬大骨湯", "雞胸骨湯",
    "鹹豆漿", "豆漿", "豆漿粉", "豆漿優酪乳", "甘納豆", "雞蛋豆漿", "全豆豆漿",
    "大蒜", "蒜苗", "青蒜", "青蔥", "紅蔥頭", "宜蘭粉蔥", "日本甜蔥", "山東大蔥",
    "粉薑", "嫩薑", "老薑", "芫荽", "香芫荽", "九層塔", "茴香", "薄荷", "紫蘇",
    "洛神花乾", "枸杞乾", "白茯苓", "石蓮花", "蘆薈",
}
# TFDA 的原料分類較廣，只按明確原料補入，不整類搬入穀類、其他或加工食品。
REVIEWED_SOURCE_CATEGORIES = {
    "豆": "黃仁黑豆 毛綠豆 鷹嘴豆 紅扁豆仁 米豆 綠豆 綠豆仁 黃豆 花豆 紅豆 青仁黑豆 發芽黃豆",
    "肉": "小香腸 貢丸 雞肉丸 小巧香腸 德國香腸 牛肉香腸 香腸",
    "海鮮": "虱目魚丸 鱈魚丸 旗魚丸",
}
# 名稱只提供分類和顯示用語，沒有基本主檔、正式品種或 ID 的對照。
REVIEWED_TERMS = {
    "甜椒": ("蔬菜", "W2 239 個隱藏名稱覆核"),
    "豆芽": ("蔬菜", "W2 239 個隱藏名稱覆核"),
    "蘿蔔": ("蔬菜", "W2 239 個隱藏名稱覆核"),
    "九層塔": ("蔬菜", "W2 239 個隱藏名稱覆核"),
    "大蒜": ("蔬菜", "W2 239 個隱藏名稱覆核"),
    "嫩薑": ("蔬菜", "W2 239 個隱藏名稱覆核"),
    "小青菜": ("蔬菜", "W2 239 個隱藏名稱覆核"),
    "挪威薄鹽鯖魚": ("海鮮", "W2 239 個隱藏名稱覆核"),
    "新鮮薑黃": ("蔬菜", "W2 239 個隱藏名稱覆核"),
    "根莖": ("蔬菜", "W2 239 個隱藏名稱覆核"),
    "水芹": ("蔬菜", "W2 239 個隱藏名稱覆核"),
    "海鮮": ("海鮮", "W2 239 個隱藏名稱覆核"),
    "混合蔬菜": ("蔬菜", "W2 239 個隱藏名稱覆核"),
    "炸豆腐": ("豆", "W2 239 個隱藏名稱覆核"),
    "牛肉": ("肉", "W2 239 個隱藏名稱覆核"),
    "牛肋排": ("肉", "W2 239 個隱藏名稱覆核"),
    "牛肚": ("肉", "W2 239 個隱藏名稱覆核"),
    "生菜": ("蔬菜", "W2 239 個隱藏名稱覆核"),
    "生薑": ("蔬菜", "W2 239 個隱藏名稱覆核"),
    "甲殼類": ("海鮮", "W2 239 個隱藏名稱覆核"),
    "瘦肉": ("肉", "W2 239 個隱藏名稱覆核"),
    "百里香": ("蔬菜", "W2 239 個隱藏名稱覆核"),
    "秋葵黃": ("蔬菜", "W2 239 個隱藏名稱覆核"),
    "粉蔥": ("蔬菜", "W2 239 個隱藏名稱覆核"),
    "粉薑": ("蔬菜", "W2 239 個隱藏名稱覆核"),
    "紅蔥頭": ("蔬菜", "W2 239 個隱藏名稱覆核"),
    "紅辣椒": ("蔬菜", "W2 239 個隱藏名稱覆核"),
    "綠葉蔬菜": ("蔬菜", "W2 239 個隱藏名稱覆核"),
    "羅勒": ("蔬菜", "W2 239 個隱藏名稱覆核"),
    "羊肉": ("肉", "W2 239 個隱藏名稱覆核"),
    "老薑": ("蔬菜", "W2 239 個隱藏名稱覆核"),
    "肉末": ("肉", "W2 239 個隱藏名稱覆核"),
    "肉類": ("肉", "W2 239 個隱藏名稱覆核"),
    "肥肉": ("肉", "W2 239 個隱藏名稱覆核"),
    "菇菌類": ("蔬菜", "W2 239 個隱藏名稱覆核"),
    "蒜苗": ("蔬菜", "W2 239 個隱藏名稱覆核"),
    "薑": ("蔬菜", "W2 239 個隱藏名稱覆核"),
    "薑片": ("蔬菜", "W2 239 個隱藏名稱覆核"),
    "蘑菇": ("蔬菜", "W2 239 個隱藏名稱覆核"),
    "蝦": ("海鮮", "W2 239 個隱藏名稱覆核"),
    "蝦類": ("海鮮", "W2 239 個隱藏名稱覆核"),
    "豆乾": ("豆", "W2 239 個隱藏名稱覆核"),
    "豆莢": ("蔬菜", "W2 239 個隱藏名稱覆核"),
    "豆製品": ("豆", "W2 239 個隱藏名稱覆核"),
    "豬五花肉條": ("肉", "W2 239 個隱藏名稱覆核"),
    "豬排": ("肉", "W2 239 個隱藏名稱覆核"),
    "豬肩排骨": ("肉", "W2 239 個隱藏名稱覆核"),
    "豬腳": ("肉", "W2 239 個隱藏名稱覆核"),
    "貝類": ("海鮮", "W2 239 個隱藏名稱覆核"),
    "辣椒": ("蔬菜", "W2 239 個隱藏名稱覆核"),
    "迷迭香": ("蔬菜", "W2 239 個隱藏名稱覆核"),
    "雞大腿": ("肉", "W2 239 個隱藏名稱覆核"),
    "雞大腿肉": ("肉", "W2 239 個隱藏名稱覆核"),
    "雞翅肉": ("肉", "W2 239 個隱藏名稱覆核"),
    "雞肉": ("肉", "W2 239 個隱藏名稱覆核"),
    "青蒜": ("蔬菜", "W2 239 個隱藏名稱覆核"),
    "青蔥": ("蔬菜", "W2 239 個隱藏名稱覆核"),
    "青辣椒": ("蔬菜", "W2 239 個隱藏名稱覆核"),
    "頭足類": ("海鮮", "W2 239 個隱藏名稱覆核"),
    "香菜": ("蔬菜", "W2 239 個隱藏名稱覆核"),
    "魚丸": ("海鮮", "W2 239 個隱藏名稱覆核"),
    "魚漿丸": ("海鮮", "W2 239 個隱藏名稱覆核"),
    "魚類": ("海鮮", "W2 239 個隱藏名稱覆核"),
    "鮭魚菲力": ("海鮮", "W2 239 個隱藏名稱覆核"),
    "鯖魚罐頭": ("海鮮", "W2 239 個隱藏名稱覆核"),
    "黃色南瓜": ("蔬菜", "W2 歷史缺漏，顏色不推定南瓜品種"),
    "羊肉片": ("肉", "W2 歷史缺漏，羊肉加切片形態"),
    "韭菜花": ("蔬菜", "TFDA E2600101，韮菜花的繁體通用異寫"),
    "毛豆": ("蔬菜", "沿用 W2 分類，TFDA 毛豆仁 H1100101、H1100301 也列蔬菜"),
    "大豆": ("豆", "TFDA 俗名涉及不同大豆品項，只保留豆類，不推定黃豆或毛豆"),
    "油豆腐": ("豆", "TFDA 有小三角油豆腐，泛稱不推定形狀"),
    "鱸魚": ("海鮮", "v2 品質覆核只保留分類，不推定魚種"),
    "豬五花肉片": ("肉", "W2 18239 #21，保留豬五花部位與切片形態"),
    "雞肉丁": ("肉", "W2 18239 #4，只確認雞肉與切丁，不推定部位"),
    "牛肉絲": ("肉", "W2 18239 #14、#19、#20，保留切絲形態"),
    "馬頭魚": ("海鮮", "W2 18239 #16、#17，沿用辨識名稱，不推定魚種"),
    "鯖魚切片": ("海鮮", "W2 18239 #19、#20，保留鯖魚與切片形態"),
    "雞胸肉片": ("肉", "W2 18239 #19、#20，保留雞胸部位與切片形態"),
    "和牛肉": ("肉", "W2 收據 ID-V51-date-control，只對應肉類，不新增產地或等級資料"),
    "西洋芹": ("蔬菜", "W2 SFT-080，保留原候選名稱"),
}
REVIEWED_ALIASES = {
    "甜薯": ("地瓜", "W2 239 個隱藏名稱覆核"),
    "bell pepper": ("甜椒", "W2 239 個隱藏名稱覆核"),
    "西芹": ("西洋芹", "W2 239 個隱藏名稱覆核"),
    "豆芽菜": ("豆芽", "W2 239 個隱藏名稱覆核"),
    "Chili-pepper": ("辣椒", "W2 239 個隱藏名稱覆核"),
    "basil": ("羅勒", "W2 239 個隱藏名稱覆核"),
    "chicken_breast": ("雞胸肉", "W2 239 個隱藏名稱覆核"),
    "coriander": ("香菜", "W2 239 個隱藏名稱覆核"),
    "enoki mushroom": ("金針菇", "W2 239 個隱藏名稱覆核"),
    "garlic": ("大蒜", "W2 239 個隱藏名稱覆核"),
    "ginger": ("薑", "W2 239 個隱藏名稱覆核"),
    "other edible mushroom": ("菇菌類", "W2 239 個隱藏名稱覆核"),
    "raw chicken": ("雞肉", "W2 239 個隱藏名稱覆核"),
    "scallion": ("青蔥", "W2 239 個隱藏名稱覆核"),
    "shiitake mushroom": ("香菇", "W2 239 個隱藏名稱覆核"),
    "牛": ("牛肉", "W2 239 個隱藏名稱覆核"),
    "真空包裝的牛肉": ("牛肉", "W2 239 個隱藏名稱覆核"),
    "羅勒（九層塔）": ("九層塔", "W2 239 個隱藏名稱覆核"),
    "羊": ("羊肉", "W2 239 個隱藏名稱覆核"),
    "芫荽": ("香菜", "W2 239 個隱藏名稱覆核"),
    "蒜": ("大蒜", "W2 239 個隱藏名稱覆核"),
    "蒜瓣": ("大蒜", "W2 239 個隱藏名稱覆核"),
    "蒜頭": ("大蒜", "W2 239 個隱藏名稱覆核"),
    "虾": ("蝦", "W2 239 個隱藏名稱覆核"),
    "豆干": ("豆乾", "W2 239 個隱藏名稱覆核"),
    "韮菜花": ("韭菜花", "TFDA E2600101，保留食用花莖"),
    "韮菜": ("韭菜", "TFDA 來源字形與 W2 既有顯示名"),
    "紅薯": ("地瓜", "TFDA B0400301 俗名與 W2 歷史候選，只對應地瓜泛稱，不推定芋心甘藷"),
}


def build(source, review):
    source_rows = {row["name"]: row for row in source["entries"]}
    category_overrides = {name: category for category, names in REVIEWED_SOURCE_CATEGORIES.items()
                          for name in names.split()}
    if category_overrides.keys() - source_rows.keys() or EXCLUDED_NAMES - source_rows.keys():
        raise ValueError("來源標準名已變動，請重新確認納入及排除名單")

    standards = {}
    for name, row in source_rows.items():
        category = category_overrides.get(name, SOURCE_CATEGORIES.get(row["category"]))
        if category and name not in EXCLUDED_NAMES and name not in REVIEWED_ALIASES:
            standards[name] = [category, ",".join(row["source_ids"])]
    for name, (category, reason) in REVIEWED_TERMS.items():
        standards[name] = [category, reason]
    standards["韭菜"] = ["蔬菜", ",".join(source_rows["韮菜"]["source_ids"])]

    # 僅使用既有品質覆核已核准的別名。未核准的 TFDA 俗名留在來源資料，不做自動合併。
    aliases = {alias: [target, "v2 品質覆核"] for alias, target in review["approved_aliases"].items()
               if target in standards and key(alias) != key(target)}
    aliases.update({alias: [target, reason] for alias, (target, reason) in REVIEWED_ALIASES.items()})
    keys = [key(name) for name in (*standards, *aliases)]
    if len(keys) != len(set(keys)):
        raise ValueError("W2 標準名或別名正規化後重複")
    if any(target not in standards for target, _ in aliases.values()):
        raise ValueError("W2 別名指向未納入的標準名")
    return {"version": "w2-five-category-3",
            "sources": ["ingredient_classification_v2_tfda_20261213/lexicon.json",
                        "ingredient_classification_v2_quality_20261213/review.json",
                        "W2 47 張歷史回覆與補充審核",
                        "W2 18239 21 筆及歷史 57 份回覆的分類覆核",
                        "W2 239 個隱藏名稱覆核"],
            "names": dict(sorted(standards.items())), "aliases": dict(sorted(aliases.items()))}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("review", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    source = json.loads(args.source.read_text(encoding="utf-8-sig"))
    review = json.loads(args.review.read_text(encoding="utf-8-sig"))
    asset = build(source, review)
    # 一個名稱一行，方便人工比對與單筆審核。
    lines = ['{', f'  "version": {json.dumps(asset["version"])},',
             f'  "sources": {json.dumps(asset["sources"], ensure_ascii=False)},']
    for section in ("names", "aliases"):
        entries = [f"    {json.dumps(name, ensure_ascii=False)}: {json.dumps(value, ensure_ascii=False)}"
                   for name, value in asset[section].items()]
        lines.extend([f'  "{section}": {{', ",\n".join(entries), "  }," if section == "names" else "  }"])
    args.output.write_text("\n".join([*lines, "}", ""]), encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
