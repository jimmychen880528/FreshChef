"""API-021 五種正式分類和 M2 候選的轉接。"""

import json
import re

from ...kernel.paths import BACKEND_DIR
from ...food_knowledge.api import OFFICIAL_CATEGORIES  # noqa: F401  (re-exported for the recognition projection)
from ...m2.ingredient_classification import classify_ingredient, ingredient_name_key
from ...m2.intake_projection import public_candidates, public_item

_MAIN = {
    "蛋": "蛋", "豆製品": "豆", "海鮮": "海鮮", "肉類": "肉", "蔬菜": "蔬菜", "菇菌類": "蔬菜",
    "蛋類": "蛋", "魚": "海鮮", "肉": "肉", "豆": "豆",
}
_PROCESSED = {"肉類加工": "肉", "魚漿製品": "海鮮"}
_FORMS = re.compile(r"罐裝|罐頭|乾燥|乾製|^乾|乾$|^新鮮")


def _load_w2_terms():
    """載入獨立的公開分類補充詞表，工作時不讀取研究目錄。"""
    path = BACKEND_DIR / "m2" / "data" / "w2_recognition_categories.json"
    with path.open(encoding="utf-8") as stream:
        asset = json.load(stream)
    terms = {ingredient_name_key(name): (name, category)
             for name, (category, _source) in asset["names"].items()}
    aliases = {ingredient_name_key(alias): terms[ingredient_name_key(name)]
               for alias, (name, _source) in asset["aliases"].items()}
    return terms, aliases


_W2_NAMES, _W2_ALIASES = _load_w2_terms()


def _public_category(candidate):
    classification = candidate["classification"]
    category, subcategory = classification["category"], classification["subcategory"]
    if not category and candidate["mapping_status"] != "ambiguous":
        original = ingredient_name_key(candidate["original_name"])
        base = _FORMS.sub("", original).strip()
        if base == "鮪魚":
            return "海鮮"
        if base in {"肉片", "肉丁", "絞肉"}:
            return "肉"
        resolved = classify_ingredient(base)
        category = resolved["category"] or candidate["category_name_candidate"] or base
        subcategory = resolved["subcategory"]
    if category == "加工食品":
        return _PROCESSED.get(subcategory)
    return _MAIN.get(category)


def _candidate_for_public_projection(candidate):
    # 確切標準名可保留原有細節。已經可公開的別名仍沿用既有顯示及分類。
    display = candidate["display_name"]
    category = _public_category(candidate) if display else None
    raw_key = ingredient_name_key(candidate["original_name"])
    exact = _W2_NAMES.get(raw_key)
    if exact and category in (None, exact[1]):
        display, category = exact
    if not category:
        match = _W2_ALIASES.get(raw_key)
        if not match and display and candidate["mapping_status"] != "ambiguous":
            display_key = ingredient_name_key(display)
            match = _W2_NAMES.get(display_key) or _W2_ALIASES.get(display_key)
        if match:
            display, category = match
    return {**candidate, "display_name": display, "public_category": category}


def project_recognition(evidence):
    """公開輸出只含五類候選，保留內部順位、細分類及證據。"""
    items, suggestions = [], []
    for group in (evidence or {}).get("ingredient_groups", []):
        projected = {**group, "candidates": [_candidate_for_public_projection(candidate)
                                             for candidate in group["candidates"]]}
        candidates = list(public_candidates(projected))
        scoped = [candidate for candidate in candidates if candidate["public_category"]]
        if not scoped:
            continue
        first = scoped[0]
        # 首選被排除時，這組的包裝資料無法安全歸給遞補的候選。
        packaging = group["packaging_evidence"] if first is candidates[0] else {}
        item = public_item({**group, "candidates": scoped, "packaging_evidence": packaging})
        items.append({**item, "category": first["public_category"]})
        suggestions.append([{"name": candidate["display_name"], "categories": [candidate["public_category"]]}
                            for candidate in scoped])
    return items, suggestions
