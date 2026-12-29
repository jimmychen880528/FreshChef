"""M3-W2 storage data, date estimates, and shared ingredient-name behavior."""
import csv
from datetime import date
import json
from pathlib import Path
import tempfile

from backend.inventory import api as inventory_rules
from backend.food_knowledge.domain import storage_rules
from backend.food_knowledge.domain.synonyms import canonical, same_food


ROOT = Path(__file__).resolve().parents[1]


def test_storage_json_covers_exact_200_name_master():
    with (ROOT / "backend/data/ingredients-200.csv").open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    rules = json.loads((ROOT / "backend/data/storage_rules.json").read_text(encoding="utf-8"))["foods"]
    names = [row["name"] for row in rows]
    assert len(names) == 200
    assert len(set(names)) == 200
    assert {row["category"] for row in rows} == {"蔬菜", "肉類", "海鮮", "豆"}
    assert {name for name in rules if name != "雞蛋"} == set(names)
    for name in names:
        storage = rules[name]["storage"]
        assert set(storage) == {"room_temperature", "refrigerated", "frozen"}
        for item in storage.values():
            assert item["days"] == "—" or type(item["days"]) is int
            assert item["basis"] in {"reference", "estimated"}
            assert item["source"]


def test_estimate_uses_json_days_and_purchase_date_plus_days():
    result = inventory_rules.estimate_expiry("菠菜", "refrigerated", date(2026, 12, 23))
    assert result["days"] == 3
    assert result["estimated_date"] == date(2026, 12, 26)
    assert result["basis"] and "估算" in result["basis"]


def test_synonym_uses_canonical_food_storage_rule():
    assert canonical("蕃薯") == "地瓜"
    assert same_food("蕃薯", "地瓜")
    purchase = date(2026, 12, 23)
    alias = inventory_rules.estimate_expiry("蕃薯", "refrigerated", purchase)
    canonical_name = inventory_rules.estimate_expiry("地瓜", "refrigerated", purchase)
    assert alias == canonical_name


def test_not_recommended_storage_does_not_create_expiry():
    result = inventory_rules.estimate_expiry("雞胸肉", "room_temperature", date(2026, 12, 23))
    assert result["estimated_date"] is None
    assert result["recommended_storage"] == "refrigerated"
    assert "不建議" in result["warning"]


def test_generic_egg_name_does_not_receive_chicken_egg_rule():
    result = inventory_rules.estimate_expiry("蛋", "refrigerated", date(2026, 12, 23))
    assert result["estimated_date"] is None


def test_json_change_is_picked_up_after_reload(monkeypatch):
    data = json.loads(storage_rules.STORAGE_RULES_PATH.read_text(encoding="utf-8"))
    data["foods"]["菠菜"]["storage"]["refrigerated"]["days"] = 4
    with tempfile.TemporaryDirectory(prefix=".m3-test-", dir=ROOT) as folder:
        path = Path(folder) / "storage_rules.json"
        path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        monkeypatch.setattr(storage_rules, "STORAGE_RULES_PATH", path)
        monkeypatch.setattr(storage_rules, "_STORAGE_DATA", None)
        result = inventory_rules.estimate_expiry("菠菜", "refrigerated", date(2026, 12, 23))
        assert result["days"] == 4
        assert result["estimated_date"] == date(2026, 12, 27)
