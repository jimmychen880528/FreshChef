"""M3 stock status and conservative W1 storage rules."""
from datetime import datetime, timedelta, timezone
import re
import unicodedata


# Short household estimates for the nine W1 test foods. These are reminders,
# not food-safety guarantees. Unknown names or unlisted storage methods do not
# receive an invented date.
W1_STORAGE_RULES = {
    "高麗菜": {"storage": "refrigerated", "days": 7, "source": "https://food.unl.edu/free-resource/food-storage/"},
    "菠菜": {"storage": "refrigerated", "days": 2, "source": "https://foodsafety.uconn.edu/storing-fresh-garden-produce/"},
    "小白菜": {"storage": "refrigerated", "days": 2, "source": "https://wpcdn.web.wsu.edu/wp-extension/uploads/sites/2053/2021/06/Storing-Food-for-Safety-and-Quality-PNW0612.pdf"},
    "紅蘿蔔": {"storage": "refrigerated", "days": 14, "source": "https://extension.purdue.edu/foodlink/food.php?food=carrot"},
    "牛番茄": {"storage": "room_temperature", "days": 2, "source": "https://extension.illinois.edu/gardening/preparing-tomatoes"},
    "雞蛋": {"storage": "refrigerated", "days": 14, "source": "https://www.fda.gov.tw/tc/csmnewsContent.aspx?id=t622123&mid=267"},
    "雞胸肉": {"storage": "refrigerated", "days": 1, "source": "https://www.foodsafety.gov/food-safety-charts/cold-food-storage-charts"},
    "豬肉片": {"storage": "refrigerated", "days": 3, "source": "https://www.foodsafety.gov/food-safety-charts/cold-food-storage-charts"},
    "板豆腐": {"storage": "refrigerated", "days": 3, "source": "https://extension.oregonstate.edu/ask-extension/featured/does-tofu-expire", "after_opening": True},
}

_SHELF_LIFE = re.compile(r"^\s*(\d{1,4})\s*(?:天|日|days?)\s*$", re.IGNORECASE)


def normalize_food_name(name):
    return unicodedata.normalize("NFKC", name or "").strip()


def storage_rule(name):
    return W1_STORAGE_RULES.get(normalize_food_name(name))


def parse_shelf_life(value):
    """Accept only an unambiguous numeric duration printed on a package."""
    if not isinstance(value, str):
        return None
    match = _SHELF_LIFE.fullmatch(value)
    days = int(match.group(1)) if match else 0
    return days if 1 <= days <= 3650 else None


def estimate_expiry(name, storage, purchase_date, opened_date=None, shelf_life=None):
    """Return a M3 suggestion. Day one is the supplied base date."""
    rule = storage_rule(name)
    recommended_storage = rule["storage"] if rule else None
    days = parse_shelf_life(shelf_life)
    basis = None
    base_date = purchase_date

    if isinstance(shelf_life, str) and shelf_life.strip() and days is None:
        return {"estimated_date": None, "recommended_storage": recommended_storage,
                "days": None, "basis": None,
                "warning": "包裝保存期限無法明確解析；請依包裝或人工確認效期。"}

    if days is not None:
        basis = f"依包裝標示保存期限 {days} 天；以購買日為第 1 天。"
    elif rule:
        if rule.get("after_opening"):
            if storage != rule["storage"]:
                return {"estimated_date": None, "recommended_storage": recommended_storage,
                        "days": None, "basis": None,
                        "warning": "目前沒有此保存方式的可靠規則；請手動輸入效期。"}
            if opened_date is None:
                return {"estimated_date": None, "recommended_storage": recommended_storage,
                        "days": rule["days"], "basis": None,
                        "warning": "板豆腐未開封時請依包裝效期；開封後才可按此建議估算。"}
            base_date = opened_date
            days = rule["days"]
            basis = "依板豆腐開封後冷藏的保守建議；開封日為第 1 天。"
        elif storage == rule["storage"] and opened_date is None:
            days = rule["days"]
            basis = f"依 {normalize_food_name(name)} 的 M3 保守預設，{days} 天（起算日為第 1 天）。"

    if days is None or basis is None or base_date is None:
        warning = "沒有符合的保存規則或起算日期；請手動輸入效期。"
        if rule and storage != rule["storage"] and not rule.get("after_opening"):
            warning = "目前沒有此保存方式的可靠規則；請手動輸入效期。"
        return {"estimated_date": None, "recommended_storage": recommended_storage,
                "days": None, "basis": None, "warning": warning}

    return {"estimated_date": base_date + timedelta(days=days - 1),
            "recommended_storage": recommended_storage, "days": days,
            "basis": basis, "warning": "僅供保存提醒參考，不代表食品安全保證；包裝標示優先。"}


def today_tw():
    return datetime.now(timezone(timedelta(hours=8))).date()


def expiry_status(stock, expiry, today, days=3):
    if stock == "depleted":
        return "depleted"
    if expiry is None:
        return "unknown"
    if expiry < today:
        return "expired"
    return "expiring" if (expiry - today).days <= days else "fresh"
