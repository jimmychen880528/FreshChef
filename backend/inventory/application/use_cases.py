"""Inventory use cases. Each takes its collaborators (repository, knowledge, references) explicitly,
so they run against fakes in tests; the router and api.py pick the real ones in infrastructure.wiring.

The caller owns the transaction (the request's ``authorized`` block); use cases only flush.
"""
from datetime import date

from ...kernel.errors import APIError
from ..domain.errors import BatchNotFound, DepletedCannotRestock
from ..domain.expiry import estimate_expiry
from ..domain.factory import check_references, register
from ..domain.stock_batch import StockBatch


def add_batch(services, owner_id, values, source="confirmed_intake", *, today: date,
              estimate_missing=None) -> StockBatch:
    """Register one batch (merging an alias into an existing remaining batch when the rules say so)."""
    batch, is_new = register(
        owner_id, values, source, knowledge=services.knowledge, refs=services.refs, today=today,
        remaining=lambda: services.repo.remaining(owner_id), estimate_missing=estimate_missing)
    if is_new:
        services.repo.add(batch)
    return batch


def estimate(services, name, storage, purchase_date, opened_date=None, shelf_life=None):
    """Suggest an expiry date without touching any stock."""
    return estimate_expiry(services.knowledge, name, storage, purchase_date, opened_date, shelf_life)


def _locked(services, owner_id, batch_id) -> StockBatch:
    batch = services.repo.get(owner_id, batch_id, for_update=True)
    if batch is None:
        raise BatchNotFound()
    return batch


def _status_conflict(conflict_status):
    # PATCH reports a rejected restock as a validation error, the consume endpoint as a conflict.
    code = "CONFLICT" if conflict_status == 409 else "VALIDATION_ERROR"
    return APIError(conflict_status, code, DepletedCannotRestock().message)


def consume(services, owner_id, batch_id, new_status) -> StockBatch:
    batch = _locked(services, owner_id, batch_id)
    try:
        batch.change_status(new_status)
    except DepletedCannotRestock:
        raise _status_conflict(409) from None
    services.repo.save(batch)
    return batch


def patch_batch(services, owner_id, batch_id, values, *, now) -> StockBatch:
    values = dict(values)
    batch = _locked(services, owner_id, batch_id)
    existing = list(batch.category_ids)
    check_references(services.refs, values, existing)
    categories = values.pop("category_ids", None)
    if "stock_status" in values:
        try:
            batch.change_status(values.pop("stock_status"))
        except DepletedCannotRestock:
            raise _status_conflict(400) from None
    batch.edit(**values)
    if categories is not None and categories != existing:
        batch.replace_categories(categories, now)
    services.repo.save(batch)
    return batch


def delete_batch(services, owner_id, batch_id, *, now) -> None:
    batch = _locked(services, owner_id, batch_id)
    batch.discard(now)
    services.repo.save(batch)


def lock_batch(services, owner_id, batch_id) -> StockBatch:
    """Load one batch under a row lock (404 when it is not the owner's or was deleted)."""
    return _locked(services, owner_id, batch_id)


def record_cooking_use(services, batch: StockBatch, new_status, cooking_id) -> None:
    """A cooked meal used this batch: set its status and log it even when nothing changes."""
    batch.change_status(new_status, cooking_id=cooking_id, log_noop=True)
    services.repo.save(batch)
