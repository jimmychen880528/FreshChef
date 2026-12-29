"""Turn stock batches (aggregate or ORM row: both expose the same attributes) into API dictionaries."""
from ...kernel.clock import today_tw
from ...kernel.envelope import utc
from ..domain.expiry import expiry_status
from ..infrastructure.read_queries import cat_map

STATUSES = ("expired", "expiring", "fresh", "unknown", "depleted")
COLUMNS = ("id", "name", "catalog_id", "purchase_date", "expiry_date", "opened_date", "expiry_source",
           "batch_source", "storage", "notes", "stock_status", "updated_at", "review_pending", "shelf_life")


def serialize(row, cats, today, days=3):
    result = {k: getattr(row, k) for k in COLUMNS}
    result["category_ids"] = [i for i, _ in cats]
    result["status"] = expiry_status(row.stock_status, row.expiry_date, today, days)
    result["updated_at"] = utc(row.updated_at)
    for k in ("purchase_date", "expiry_date", "opened_date"):
        result[k] = result[k].isoformat() if result[k] else None
    result["notes"] = row.notes or ""
    return result


def single(session, owner_id, batch):
    return serialize(batch, cat_map(session, owner_id, [batch.id])[batch.id], today_tw())


def many(session, owner_id, batches, today):
    cats = cat_map(session, owner_id, [b.id for b in batches])
    return [serialize(b, cats[b.id], today) for b in batches]


def sort_rows(rows, cats, sort_by, order):
    def value(row):
        if sort_by == "category":
            return min((n for _, n in cats[row["id"]]), default=None)
        if sort_by == "status":
            return STATUSES.index(row["status"])
        return row[sort_by]
    return sorted([r for r in rows if value(r) is not None], key=value, reverse=order == "desc") + \
        [r for r in rows if value(r) is None]
