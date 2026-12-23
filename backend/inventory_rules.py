"""M3 stock status and data driven household storage reminders."""
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import re
import unicodedata
from .synonyms import canonical


STORAGE_RULES_PATH = Path(__file__).resolve().parent / "data" / "storage_rules.json"
_STORAGE_DATA = None
_SHELF_LIFE = re.compile(r"^\s*(\d{1,4})\s*(?:天|日|days?)\s*$", re.IGNORECASE)
_STORAGE_LABELS = {
    "room_temperature": "常溫",
    "refrigerated": "冷藏",
    "frozen": "冷凍",
}


def normalize_food_name(name):
    return unicodedata.normalize("NFKC", name or "").strip()


def _food_key(name, foods):
    normalized=normalize_food_name(name)
    # The generic term can mean different bird eggs; only the explicit W1
    # catalog name "雞蛋" receives its own preservation rule.
    if normalized=="蛋":
        return normalized
    candidate=canonical(normalized)
    # Some recipe equivalences are intentionally broader than a preservation
    # catalog entry (for example, chicken breast versus generic chicken).
    if candidate in foods:
        return candidate
    # 只有新版 M3 無本名規則時，沿用 W2 已驗收的保存對照。
    if normalized == "豬五花肉片" and normalized not in foods:
        return "豬肉片"
    return normalized


def _storage_data():
    """Load the editable rules once per process; restart to reload JSON edits."""
    global _STORAGE_DATA
    if _STORAGE_DATA is None:
        with STORAGE_RULES_PATH.open(encoding="utf-8") as stream:
            data = json.load(stream)
        foods = data.get("foods")
        if data.get("schema_version") != 1 or not isinstance(foods, dict):
            raise ValueError(f"Invalid M3 storage rules file: {STORAGE_RULES_PATH}")
        for name, food in foods.items():
            if not isinstance(name, str) or not isinstance(food, dict):
                raise ValueError("Storage rule entries must map food names to objects")
            if food.get("default_storage") not in _STORAGE_LABELS:
                raise ValueError(f"Invalid default storage for {name}")
            storage = food.get("storage")
            if not isinstance(storage, dict) or set(storage) != set(_STORAGE_LABELS):
                raise ValueError(f"Storage methods are incomplete for {name}")
            for method, item in storage.items():
                days = item.get("days")
                if days != "—" and (type(days) is not int or not 1 <= days <= 3650):
                    raise ValueError(f"Invalid storage days for {name}/{method}")
                if item.get("basis") not in {"reference", "estimated"} or not item.get("source"):
                    raise ValueError(f"Missing source status for {name}/{method}")
        _STORAGE_DATA = data
    return _STORAGE_DATA


def storage_rule(name):
    """Return the food's default rule in the W1-compatible shape."""
    foods=_storage_data()["foods"]
    food = foods.get(_food_key(name,foods))
    if food is None:
        return None
    method = food["default_storage"]
    item = food["storage"][method]
    return {
        "storage": method,
        "days": item["days"] if type(item["days"]) is int else None,
        "source": item["source"],
        "basis": item["basis"],
    }


def parse_shelf_life(value):
    """Accept only an unambiguous numeric duration printed on a package."""
    if not isinstance(value, str):
        return None
    match = _SHELF_LIFE.fullmatch(value)
    days = int(match.group(1)) if match else 0
    return days if 1 <= days <= 3650 else None


def estimate_expiry(name, storage, purchase_date, opened_date=None, shelf_life=None):
    """Return an M3 suggestion; expiry is purchase/open date plus duration."""
    foods=_storage_data()["foods"]
    food = foods.get(_food_key(name,foods))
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
    elif food is not None and chosen_storage in _STORAGE_LABELS:
        item = food["storage"][chosen_storage]
        if item["days"] == "—":
            return {"estimated_date": None, "recommended_storage": recommended_storage,
                    "days": None, "basis": None, "source": item["source"],
                    "warning": f"{_STORAGE_LABELS[chosen_storage]}不建議此食材採用；請選擇其他保存方式或依包裝填寫。"}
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
    return {"estimated_date": base_date + timedelta(days=days),
            "recommended_storage": recommended_storage, "days": days,
            "basis": basis, "source": source,
            "warning": "保存天數僅供提醒參考，不代表食品安全保證；包裝標示優先。"}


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
