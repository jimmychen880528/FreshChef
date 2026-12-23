"""W2 photo confirmation: schema, one transactional API, persistent review flag."""
from contextlib import contextmanager
from datetime import date
from types import SimpleNamespace
from unittest.mock import patch
import pytest
from pydantic import ValidationError
from backend.inventory_schemas import PhotoIntakeBatch, IngredientPatch, IngredientCreate
from backend import ingredients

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
    def create_batch(s,uid,values,*,estimate_missing=None):
        assert s is session and uid==42
        assert values["review_pending"] is True
        calls.append(values)
        return values
    with patch.object(ingredients,"authorized",authorized),patch.object(ingredients,"create_batch",create_batch),patch.object(ingredients,"single",lambda s,u,row:row):
        result=ingredients.photo_intake(batch,None)
        assert len(result["data"])==2
    assert calls[0]=="begin" and calls[-1]=="commit"
    assert calls[1]["storage"] is None and calls[1]["expiry_date"] is None
    assert calls[2]["shelf_life"]=="5 天"
    calls.clear()
    def fails(s,uid,values,*,estimate_missing=None):
        if values["name"]=="雞蛋":
            raise ValueError("second item failed")
        return values
    with patch.object(ingredients,"authorized",authorized),patch.object(ingredients,"create_batch",fails),patch.object(ingredients,"single",lambda s,u,row:row):
        with pytest.raises(ValueError):
            ingredients.photo_intake(batch,None)
    assert calls==["begin","rollback"]


def test_m3_estimates_without_storage_and_respects_alternative_method():
    purchase=date(2026,12,22)
    estimated=ingredients.estimate_values("高麗菜",None,purchase)
    assert estimated["recommended_storage"]=="refrigerated"
    assert estimated["estimated_date"]==date(2026,12,27)
    assert ingredients.estimate_values("高麗菜","frozen",purchase)["estimated_date"]==date(2027,2,20)
    assert ingredients.estimate_values("未知測試食材",None,purchase)["recommended_storage"] is None


def test_pork_belly_slices_share_only_the_storage_rule():
    purchase=date(2026,12,22)
    for name in ("豬肉片","豬五花肉片"):
        estimate=ingredients.estimate_values(name,None,purchase)
        assert estimate["recommended_storage"]=="refrigerated"
        assert estimate["estimated_date"]==date(2026,12,24)
    assert ingredients.estimate_values("豬五花肉片","frozen",purchase)["estimated_date"]==date(2027,3,22)
    assert ingredients.estimate_values("豬肉",None,purchase)["estimated_date"] is None


def test_batch_recalculates_estimates_and_keeps_label_or_manually_cleared_date():
    class Session:
        @staticmethod
        def add(row): pass
        @staticmethod
        def flush(): pass
        @staticmethod
        def refresh(row): pass

    def batch(**fields):
        return ingredients.create_batch(Session(),42,{"name":"高麗菜","storage":"refrigerated",
            "purchase_date":date(2026,12,22),**fields},estimate_missing=True)

    with patch.object(ingredients,"checked_refs"), patch.object(ingredients,"replace_cats"):
        row=batch()
        assert (row.expiry_date,row.expiry_source)==(date(2026,12,27),"estimated")
        label=batch(expiry_date=date(2026,12,24),expiry_source="label")
        assert (label.expiry_date,label.expiry_source)==(date(2026,12,24),"label")
        cleared=ingredients.create_batch(Session(),42,{"name":"高麗菜","storage":"refrigerated",
            "purchase_date":date(2026,12,22),"shelf_life":"3天"},estimate_missing=False)
        assert cleared.expiry_date is None
        manual=ingredients.create_batch(Session(),42,{"name":"高麗菜","storage":"refrigerated",
            "purchase_date":date(2026,12,22),"expiry_date":date(2026,12,23),"expiry_source":"unknown"},
            estimate_missing=False)
        assert (manual.expiry_date,manual.expiry_source)==(date(2026,12,23),"unknown")
        sliced=batch(name="豬五花肉片")
        assert (sliced.name,sliced.expiry_date,sliced.expiry_source)==(
            "豬五花肉片",date(2026,12,24),"estimated")
