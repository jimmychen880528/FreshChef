"""Inventory domain rules, exercised without a database or a web stack."""
from datetime import date, datetime, timezone

import pytest

from backend.inventory.domain.errors import (
    DepletedCannotRestock, EstimateOutOfRange, UnknownCatalogEntry, UnknownOrInactiveCategory)
from backend.inventory.domain.events import StockStatusChanged
from backend.inventory.domain.factory import register
from backend.inventory.domain.stock_batch import StockBatch
from backend.inventory.infrastructure.food_knowledge_adapter import FoodKnowledgeAdapter

TODAY = date(2026, 12, 22)
KNOWLEDGE = FoodKnowledgeAdapter()


class Refs:
    """Reference catalog fake: catalog ids in `catalogs`, categories as {id: active}."""

    def __init__(self, catalogs=(), categories=None):
        self.catalogs, self.categories = set(catalogs), categories or {}

    def catalog_exists(self, catalog_id):
        return catalog_id in self.catalogs

    def category_state(self, category_id):
        return (category_id in self.categories, self.categories.get(category_id, False))


def add(values, *, remaining=(), refs=None, estimate_missing=None):
    return register(7, values, "confirmed_intake", knowledge=KNOWLEDGE, refs=refs or Refs(),
                    today=TODAY, remaining=lambda: list(remaining), estimate_missing=estimate_missing)


def batch(**fields):
    return StockBatch(owner_id=7, name="高麗菜", id=1, **fields)


# --- aggregate ---------------------------------------------------------------------------------

def test_depleted_batch_cannot_return_to_remaining():
    b = batch(stock_status="depleted")
    with pytest.raises(DepletedCannotRestock):
        b.change_status("remaining")
    assert b.stock_status == "depleted" and b.events == []


def test_status_change_records_one_event():
    b = batch()
    b.change_status("depleted")
    assert b.stock_status == "depleted"
    assert b.pull_events() == [StockStatusChanged(7, 1, "remaining", "depleted", None)]
    assert b.events == []


def test_unchanged_status_logs_nothing_unless_a_meal_used_the_batch():
    b = batch()
    b.change_status("remaining")
    assert b.events == []
    b.change_status("remaining", cooking_id=9, log_noop=True)
    assert b.pull_events() == [StockStatusChanged(7, 1, "remaining", "remaining", 9)]


def test_edit_reports_only_real_changes_and_rejects_unknown_fields():
    b = batch(storage="refrigerated")
    assert b.edit(storage="refrigerated", notes="x") == ["notes"]
    with pytest.raises(AttributeError):
        b.edit(owner_id=99)


def test_categories_change_touches_updated_at_only_when_different():
    when = datetime(2026, 12, 22, tzinfo=timezone.utc)
    b = batch(category_ids=[1, 2])
    assert b.replace_categories([1, 2], when) is False and not b.categories_dirty and b.updated_at is None
    assert b.replace_categories([2, 3], when) is True
    assert (b.category_ids, b.updated_at, b.categories_dirty) == ([2, 3], when, True)


def test_discard_marks_the_batch_deleted():
    when = datetime(2026, 12, 22, tzinfo=timezone.utc)
    b = batch()
    b.discard(when)
    assert b.deleted_at == when


# --- factory -----------------------------------------------------------------------------------

def test_expiry_is_estimated_from_the_storage_rules():
    b, is_new = add({"name": "高麗菜", "storage": "refrigerated"})
    assert is_new and b.purchase_date == TODAY
    assert (b.expiry_date, b.expiry_source) == (date(2026, 12, 27), "estimated")


def test_storage_defaults_from_the_rule_when_missing():
    b, _ = add({"name": "高麗菜"})
    assert b.storage == "refrigerated"


def test_explicit_expiry_without_a_source_is_a_label_date():
    b, _ = add({"name": "高麗菜", "storage": "refrigerated", "expiry_date": date(2026, 12, 24)})
    assert (b.expiry_date, b.expiry_source) == (date(2026, 12, 24), "label")


def test_no_estimate_keeps_what_the_caller_said():
    b, _ = add({"name": "高麗菜", "storage": "refrigerated", "shelf_life": "3天"}, estimate_missing=False)
    assert b.expiry_date is None and b.expiry_source == "unknown"


def test_alias_merges_into_the_existing_remaining_batch():
    existing = StockBatch(owner_id=7, name="地瓜", id=5)
    merged, is_new = add({"name": "蕃薯"}, remaining=[existing])
    assert merged is existing and is_new is False


def test_alias_with_an_explicit_expiry_is_a_separate_batch():
    existing = StockBatch(owner_id=7, name="地瓜", id=5)
    separate, is_new = add({"name": "蕃薯", "expiry_date": date(2026, 12, 30)}, remaining=[existing])
    assert is_new and separate is not existing


def test_the_exact_canonical_name_never_merges():
    existing = StockBatch(owner_id=7, name="地瓜", id=5)
    _, is_new = add({"name": "地瓜"}, remaining=[existing])
    assert is_new


def test_unknown_catalog_entry_is_rejected():
    with pytest.raises(UnknownCatalogEntry):
        add({"name": "高麗菜", "catalog_id": 99})


def test_inactive_or_missing_category_is_rejected():
    with pytest.raises(UnknownOrInactiveCategory):
        add({"name": "高麗菜", "category_ids": [3]}, refs=Refs(categories={3: False}))
    with pytest.raises(UnknownOrInactiveCategory):
        add({"name": "高麗菜", "category_ids": [4]}, refs=Refs())
    b, _ = add({"name": "高麗菜", "category_ids": [3]}, refs=Refs(categories={3: True}))
    assert b.category_ids == [3]


def test_estimate_overflow_becomes_a_domain_error():
    with pytest.raises(EstimateOutOfRange):
        add({"name": "高麗菜", "storage": "refrigerated", "purchase_date": date(9999, 12, 30)})
