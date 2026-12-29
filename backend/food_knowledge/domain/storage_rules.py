"""Household storage rules (data-driven from backend/data/storage_rules.json): which storage method
a food defaults to and how many days it keeps. Pure data loading and lookup; the expiry calculation
that uses these rules stays with the inventory context."""
import json
from .food_names import normalize_food_name
from .synonyms import canonical
from ...kernel.paths import DATA_DIR

STORAGE_RULES_PATH = DATA_DIR / "storage_rules.json"
_STORAGE_DATA = None
_STORAGE_LABELS = {
    "room_temperature": "常溫",
    "refrigerated": "冷藏",
    "frozen": "冷凍",
}


def storage_key(name, foods):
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


def food_for(name):
    """The storage rule entry that applies to this food name, or None."""
    foods=_storage_data()["foods"]
    return foods.get(storage_key(name,foods))


def storage_foods():
    """All food entries of the (validated, cached) storage rule file."""
    return _storage_data()["foods"]


def storage_rule(name):
    """Return the food's default rule in the W1-compatible shape."""
    foods=_storage_data()["foods"]
    food = foods.get(storage_key(name,foods))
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
