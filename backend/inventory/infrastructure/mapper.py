"""Translate between the Ingredient ORM row (persistence model) and the StockBatch aggregate."""
from ..domain.stock_batch import StockBatch
from .models import Ingredient

# Columns copied both ways. updated_at is written back only when the aggregate changed it.
FIELDS = ("name", "catalog_id", "storage", "batch_source", "review_pending", "shelf_life", "stock_status",
          "purchase_date", "expiry_date", "opened_date", "expiry_source", "notes", "deleted_at")


def to_domain(row: Ingredient, category_ids) -> StockBatch:
    return StockBatch(owner_id=row.user_id, id=row.id, updated_at=row.updated_at,
                      category_ids=list(category_ids), **{f: getattr(row, f) for f in FIELDS})


def new_row(batch: StockBatch) -> Ingredient:
    # deleted_at is never set on insert; created_at / updated_at come from the database defaults.
    return Ingredient(user_id=batch.owner_id, **{f: getattr(batch, f) for f in FIELDS if f != "deleted_at"})


def apply(row: Ingredient, batch: StockBatch):
    """Write only what differs, so an untouched batch issues no UPDATE (and keeps its updated_at)."""
    for f in (*FIELDS, "updated_at"):
        value = getattr(batch, f)
        if getattr(row, f) != value:
            setattr(row, f, value)


def sync(batch: StockBatch, row: Ingredient):
    """Pull database-generated values (id, updated_at) back into the aggregate after a flush."""
    batch.id = row.id
    batch.updated_at = row.updated_at
