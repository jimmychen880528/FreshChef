"""StockBatch: the aggregate root of the inventory context.

One purchase of one food in one member's fridge. It owns its category links and protects the rules
that used to be scattered over the router:

* a depleted batch never returns to remaining (a new batch must be added instead);
* every status change is recorded as a StockStatusChanged event (one usage-log row);
* soft-deleted batches take no further part in any query (enforced by the repository).

The class is persistence-ignorant: no SQLAlchemy, no FastAPI.
"""
from dataclasses import dataclass, field
from datetime import date, datetime

from .errors import DepletedCannotRestock
from .events import StockStatusChanged

REMAINING = "remaining"
DEPLETED = "depleted"

# Attributes a PATCH may change directly (status and categories have their own methods).
EDITABLE = ("name", "storage", "catalog_id", "purchase_date", "expiry_date", "opened_date",
            "expiry_source", "notes", "shelf_life", "review_pending")


@dataclass
class StockBatch:
    owner_id: int
    name: str
    id: int | None = None
    catalog_id: int | None = None
    storage: str | None = None
    batch_source: str | None = None
    review_pending: bool = False
    shelf_life: str | None = None
    stock_status: str = REMAINING
    purchase_date: date | None = None
    expiry_date: date | None = None
    opened_date: date | None = None
    expiry_source: str = "unknown"
    notes: str | None = None
    deleted_at: datetime | None = None
    updated_at: datetime | None = None
    category_ids: list[int] = field(default_factory=list)
    events: list = field(default_factory=list, repr=False, compare=False)
    categories_dirty: bool = field(default=False, repr=False, compare=False)

    def change_status(self, new, *, cooking_id=None, log_noop=False):
        """Move between remaining and depleted. ``log_noop`` records the event even when nothing changes
        (cooking records which foods a meal used, including those that stay remaining)."""
        old = self.stock_status
        if old == DEPLETED and new == REMAINING:
            raise DepletedCannotRestock()
        if old != new or log_noop:
            self.events.append(StockStatusChanged(self.owner_id, self.id, old, new, cooking_id))
        if old != new:
            self.stock_status = new

    def edit(self, **values):
        """Apply direct attribute edits; returns the names that actually changed."""
        changed = []
        for key, value in values.items():
            if key not in EDITABLE:
                raise AttributeError(f"StockBatch.{key} is not editable")
            if getattr(self, key) != value:
                setattr(self, key, value)
                changed.append(key)
        return changed

    def replace_categories(self, ids, when):
        """Replace the category links; a real change also touches updated_at."""
        if list(ids) == self.category_ids:
            return False
        self.category_ids = list(ids)
        self.updated_at = when
        self.categories_dirty = True
        return True

    def discard(self, when):
        self.deleted_at = when

    def pull_events(self):
        events, self.events = self.events, []
        return events
