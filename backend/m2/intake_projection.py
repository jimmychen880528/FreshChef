"""M2 食材辨識的六欄位對外投影。"""

import re
from datetime import date

from .intake_names import candidate_classification

_DATE_WIDTH = str.maketrans("０１２３４５６７８９／－．：", "0123456789/-.:")
_DATE_LABEL = re.compile(r"^(?:有效日期|有效期限|到期日|效期)\s*:?\s*")
_DATE_ERA = re.compile(r"^(民國|西元|公元)\s*")
_DATE_SEPARATED = re.compile(r"([0-9]{1,4})\s*([/.-])\s*([0-9]{1,2})\s*\2\s*([0-9]{1,2})")
_DATE_CHINESE = re.compile(r"([0-9]{1,4})\s*年\s*([0-9]{1,2})\s*月\s*([0-9]{1,2})\s*日")
_DATE_COMPACT = re.compile(r"([0-9]{4})([0-9]{2})([0-9]{2})")


def _iso_expiry_date(value):
    # 只接受完整年、月、日。短年份只有明寫民國才轉換，原始證據維持原文。
    if not isinstance(value, str):
        return None
    text = _DATE_LABEL.sub("", value.translate(_DATE_WIDTH).strip(), count=1)
    era = _DATE_ERA.match(text)
    if era:
        text = text[era.end():]
    roc = era is not None and era[1] == "民國"

    if match := _DATE_SEPARATED.fullmatch(text):
        year, _, month, day = match.groups()
    elif match := _DATE_CHINESE.fullmatch(text):
        year, month, day = match.groups()
    elif not roc and (match := _DATE_COMPACT.fullmatch(text)):
        year, month, day = match.groups()
    else:
        return None

    if roc:
        if not 1 <= int(year) <= 999 or len(year) > 3:
            return None
        gregorian = int(year) + 1911
    else:
        if len(year) != 4 or int(year) < 1000:
            return None
        gregorian = int(year)
    try:
        return date(gregorian, int(month), int(day)).isoformat()
    except ValueError:
        return None


def display_category(candidate):
    # 顯示名稱有語義時才呈現分類。沿用既有 v1 與已命中的基本食材分類。
    if not candidate["display_name"]:
        return None
    category = candidate_classification(candidate)["category"]
    return category or candidate["category_name_candidate"]


def public_packaging(evidence):
    # 對外只傳三種保存證據。不補猜日期或將保存期限換算為效期。
    return {"expiry_date": _iso_expiry_date(evidence.get("expiry_date")),
            "storage_method": evidence.get("storage_method"),
            "shelf_life": evidence.get("shelf_life")}


def public_candidates(group):
    # 只合併同一組確定同名的顯示值，空名稱仍保留原有缺值語義。
    seen = set()
    for candidate in group["candidates"]:
        name = candidate["display_name"]
        if name is not None:
            if name in seen:
                continue
            seen.add(name)
        yield candidate


def public_item(group):
    first, *alternatives = public_candidates(group)
    return {"name": first["display_name"], "alternatives": [item["display_name"] for item in alternatives],
            "category": display_category(first), **public_packaging(group["packaging_evidence"])}
