"""W2 photo confirmation: schema, one transactional API, persistent review flag."""
from contextlib import contextmanager
from datetime import date
from types import SimpleNamespace
from unittest.mock import patch
import pytest
from pydantic import ValidationError
from backend.intake.interface.schemas import PhotoIntakeBatch
from backend.inventory.interface.schemas import IngredientPatch, IngredientCreate
from backend.inventory import api as inventory_api
from backend.inventory.domain.expiry import estimate_expiry
from backend.inventory.domain.factory import register
from backend.inventory.infrastructure.food_knowledge_adapter import FoodKnowledgeAdapter
from backend.intake.interface import router as intake_router

KNOWLEDGE=FoodKnowledgeAdapter()

def estimate_values(name,storage,purchase_date):
    return estimate_expiry(KNOWLEDGE,name,storage,purchase_date)

class NoReferences:
    """Reference catalog stand-in: every catalog entry and category exists and is active."""
    def catalog_exists(self,catalog_id): return True
    def category_state(self,category_id): return (True,True)

def create_batch(owner,values,*,estimate_missing=None):
    batch,_=register(owner,values,"confirmed_intake",knowledge=KNOWLEDGE,refs=NoReferences(),
                     today=date(2026,12,22),remaining=lambda:[],estimate_missing=estimate_missing)
    return batch

def candidate(name="高麗菜", **fields):
    return {"name":name,"purchase_date":"2026-12-22",**fields}

@pytest.mark.parametrize("count", [1,6])
def test_valid_batch(count):
    batch=PhotoIntakeBatch(items=[candidate() for _ in range(count)])
    assert len(batch.items)==count
    assert batch.items[0].storage is None
    assert batch.items[0].purchase_date==date(2026,12,22)

@pytest.mark.parametrize("items", [[], [candidate()]*7, [candidate(purchase_date=None)], [candidate(storage="unknown")], [candidate(review_pending=True)], [candidate(name="")]])
def test_invalid_batch(items):
    with pytest.raises(ValidationError):
        PhotoIntakeBatch(items=items)

def test_review_cleared_only_explicitly():
    assert IngredientPatch(review_pending=False).model_dump(exclude_unset=True)=={"review_pending":False}
    assert IngredientPatch(name="雞蛋").model_dump(exclude_unset=True)=={"name":"雞蛋"}
    for value in (True,None,0,"false"):
        with pytest.raises(ValidationError):
            IngredientPatch(review_pending=value)
    with pytest.raises(ValidationError):
        IngredientCreate(name="雞蛋",storage="refrigerated",review_pending=True)

def test_atomic_batch_uses_one_member_transaction_and_preserves_unknown():
    batch=PhotoIntakeBatch(items=[candidate(),candidate("雞蛋",storage="refrigerated",shelf_life="5 天")])
    session=object()
    calls=[]
    @contextmanager
    def authorized(_):
        calls.append("begin")
        try:
            yield session,SimpleNamespace(id=42),None
        except Exception:
            calls.append("rollback")
            raise
        else:
            calls.append("commit")
    def add_batch(s,uid,values,source="confirmed_intake",*,estimate_missing=None):
        assert s is session and uid==42
        assert values["review_pending"] is True
        calls.append(values)
        return values
    with patch.object(intake_router,"authorized",authorized),patch.object(inventory_api,"add_batch",add_batch),patch.object(inventory_api,"present",lambda s,u,rows,today:list(rows)):
        result=intake_router.photo_intake(batch,None)
        assert len(result["data"])==2
    assert calls[0]=="begin" and calls[-1]=="commit"
    assert calls[1]["storage"] is None and calls[1]["expiry_date"] is None
    assert calls[2]["shelf_life"]=="5 天"
    calls.clear()
    def fails(s,uid,values,source="confirmed_intake",*,estimate_missing=None):
        if values["name"]=="雞蛋":
            raise ValueError("second item failed")
        return values
    with patch.object(intake_router,"authorized",authorized),patch.object(inventory_api,"add_batch",fails),patch.object(inventory_api,"present",lambda s,u,rows,today:list(rows)):
        with pytest.raises(ValueError):
            intake_router.photo_intake(batch,None)
    assert calls==["begin","rollback"]


def test_m3_estimates_without_storage_and_respects_alternative_method():
    purchase=date(2026,12,22)
    estimated=estimate_values("高麗菜",None,purchase)
    assert estimated["recommended_storage"]=="refrigerated"
    assert estimated["estimated_date"]==date(2026,12,27)
    assert estimate_values("高麗菜","frozen",purchase)["estimated_date"]==date(2027,2,20)
    assert estimate_values("未知測試食材",None,purchase)["recommended_storage"] is None


def test_pork_belly_slices_share_only_the_storage_rule():
    purchase=date(2026,12,22)
    for name in ("豬肉片","豬五花肉片"):
        estimate=estimate_values(name,None,purchase)
        assert estimate["recommended_storage"]=="refrigerated"
        assert estimate["estimated_date"]==date(2026,12,24)
    assert estimate_values("豬五花肉片","frozen",purchase)["estimated_date"]==date(2027,3,22)
    assert estimate_values("豬肉",None,purchase)["estimated_date"] is None


def test_batch_recalculates_estimates_and_keeps_label_or_manually_cleared_date():
    def batch(**fields):
        return create_batch(42,{"name":"高麗菜","storage":"refrigerated",
            "purchase_date":date(2026,12,22),**fields},estimate_missing=True)

    row=batch()
    assert (row.expiry_date,row.expiry_source)==(date(2026,12,27),"estimated")
    label=batch(expiry_date=date(2026,12,24),expiry_source="label")
    assert (label.expiry_date,label.expiry_source)==(date(2026,12,24),"label")
    cleared=create_batch(42,{"name":"高麗菜","storage":"refrigerated",
        "purchase_date":date(2026,12,22),"shelf_life":"3天"},estimate_missing=False)
    assert cleared.expiry_date is None
    manual=create_batch(42,{"name":"高麗菜","storage":"refrigerated",
        "purchase_date":date(2026,12,22),"expiry_date":date(2026,12,23),"expiry_source":"unknown"},
        estimate_missing=False)
    assert (manual.expiry_date,manual.expiry_source)==(date(2026,12,23),"unknown")
    sliced=batch(name="豬五花肉片")
    assert (sliced.name,sliced.expiry_date,sliced.expiry_source)==(
        "豬五花肉片",date(2026,12,24),"estimated")
