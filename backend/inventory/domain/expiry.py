"""Expiry rules: status of a batch and the expiry date suggested from storage rules."""
import re
from datetime import timedelta

from .ports import FoodKnowledge

_SHELF_LIFE = re.compile(r"^\s*(\d{1,4})\s*(?:天|日|days?)\s*$", re.IGNORECASE)


def parse_shelf_life(value):
    """Accept only an unambiguous numeric duration printed on a package."""
    if not isinstance(value, str):
        return None
    match = _SHELF_LIFE.fullmatch(value)
    days = int(match.group(1)) if match else 0
    return days if 1 <= days <= 3650 else None


def expiry_status(stock, expiry, today, days=3):
    if stock == "depleted":
        return "depleted"
    if expiry is None:
        return "unknown"
    if expiry < today:
        return "expired"
    return "expiring" if (expiry - today).days <= days else "fresh"


def estimate_expiry(knowledge: FoodKnowledge, name, storage, purchase_date, opened_date=None, shelf_life=None):
    """Return a suggestion; expiry is the purchase/open date plus a duration (from the package or the rules)."""
    labels = knowledge.labels
    food = knowledge.food_for(name)
    recommended_storage = food["default_storage"] if food else None
    chosen_storage = storage or recommended_storage
    base_date = purchase_date

    if isinstance(shelf_life, str) and shelf_life.strip():
        days = parse_shelf_life(shelf_life)
        if days is None:
            return {"estimated_date": None, "recommended_storage": recommended_storage,
                    "days": None, "basis": None,
                    "warning": "包裝保存期限無法明確解析；請依包裝或人工確認效期。"}
        basis = f"依包裝標示保存期限 {days} 天；以購買日為起算日。"
        source = "package_label"
    elif food is not None and chosen_storage in labels:
        item = food["storage"][chosen_storage]
        if item["days"] == "—":
            return {"estimated_date": None, "recommended_storage": recommended_storage,
                    "days": None, "basis": None, "source": item["source"],
                    "warning": f"{labels[chosen_storage]}不建議此食材採用；請選擇其他保存方式或依包裝填寫。"}
        days = item["days"]
        basis = (f"依 M3{'估算' if item['basis'] == 'estimated' else '參考資料'}保存提醒，"
                 f"{days} 天；不代表食品安全保證。")
        source = item["source"]
    else:
        return {"estimated_date": None, "recommended_storage": recommended_storage,
                "days": None, "basis": None,
                "warning": "沒有符合的保存規則或起算日期；請手動輸入效期。"}

    if base_date is None:
        return {"estimated_date": None, "recommended_storage": recommended_storage,
                "days": days, "basis": basis, "source": source,
                "warning": "缺少起算日期；請手動輸入效期。"}
    # OverflowError propagates unchanged: only item creation converts it to a 400 (see factory.register).
    return {"estimated_date": base_date + timedelta(days=days),
            "recommended_storage": recommended_storage, "days": days,
            "basis": basis, "source": source,
            "warning": "保存天數僅供提醒參考，不代表食品安全保證；包裝標示優先。"}

