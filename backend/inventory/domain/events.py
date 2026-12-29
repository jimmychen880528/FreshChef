"""Domain events raised by the StockBatch aggregate."""
from dataclasses import dataclass


@dataclass(frozen=True)
class StockStatusChanged:
    """A batch moved (or was deliberately re-asserted) between remaining and depleted.

    Persisted as one row of ingredient_usage_logs; cooking_id links it to the meal that used the food.
    """
    owner_id: int
    batch_id: int
    before: str
    after: str
    cooking_id: int | None = None
