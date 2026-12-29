"""Public surface of the inventory context. Other contexts call these, never the repository or ORM rows.

Every function takes the caller's open database session (the request's ``authorized`` transaction).
Batches are returned as StockBatch aggregates; they expose the same attributes the old ORM rows did.
"""
from ..kernel.clock import today_tw
from .application import use_cases
from .domain.errors import BatchNotFound  # noqa: F401  (callers may want to catch it)
from .domain.expiry import estimate_expiry as _estimate_expiry
from .domain.stock_batch import StockBatch  # noqa: F401
from .infrastructure.food_knowledge_adapter import FoodKnowledgeAdapter
from .infrastructure.wiring import services
from .interface import presenters
from .interface.schemas import ExpirySource, IngredientFields, Stock, Storage  # noqa: F401  (request types other contexts reuse)


def add_batch(session, owner_id, values, source="confirmed_intake", *, estimate_missing=None) -> StockBatch:
    """Register one batch in the owner's fridge (alias merge, default dates and expiry estimation apply)."""
    return use_cases.add_batch(services(session), owner_id, values, source, today=today_tw(),
                               estimate_missing=estimate_missing)


def remaining_batches(session, owner_id, *, include_expired=True, today=None) -> list[StockBatch]:
    """Batches still in stock, soonest expiry first (no expiry last)."""
    return services(session).repo.remaining(owner_id, include_expired=include_expired, today=today)


def expiring_batches(session, owner_id, cutoff) -> list[StockBatch]:
    """Remaining batches whose known expiry is on or before ``cutoff`` (expired ones included), by id.
    Category links are not loaded."""
    return services(session).repo.expiring(owner_id, cutoff)


def labelled_batches(session, owner_id, start, today) -> list[StockBatch]:
    """Remaining batches with a printed (label) expiry on or after max(start, today), bought by today."""
    return services(session).repo.labelled_in_window(owner_id, start, today)


def names_expiring_between(session, owner_id, low, high) -> list[str]:
    """Names of remaining batches expiring between two dates, soonest first."""
    return services(session).repo.names_expiring_between(owner_id, low, high)


def lock_batch(session, owner_id, batch_id) -> StockBatch:
    """One of the owner's batches under a row lock; raises BatchNotFound (404) otherwise."""
    return use_cases.lock_batch(services(session), owner_id, batch_id)


def record_cooking_use(session, batch, new_status, cooking_id) -> None:
    """Record that a cooked meal used this batch (status change plus a usage-log row, even if unchanged)."""
    use_cases.record_cooking_use(services(session), batch, new_status, cooking_id)


def present(session, owner_id, batches, today) -> list[dict]:
    """The API representation of batches, with their category ids."""
    return presenters.many(session, owner_id, batches, today)


def estimate_expiry(name, storage, purchase_date, opened_date=None, shelf_life=None):
    """Suggested expiry for a food bought on a date (storage rules + package shelf life); needs no session."""
    return _estimate_expiry(FoodKnowledgeAdapter(), name, storage, purchase_date, opened_date, shelf_life)
from .infrastructure.read_queries import set_pending_shopping_counter  # noqa: F401,E402
