"""What the inventory domain needs from the outside world, as interfaces."""
from collections.abc import Mapping
from datetime import date
from typing import Protocol

from .stock_batch import StockBatch


class FoodKnowledge(Protocol):
    """Vocabulary and storage rules owned by the food_knowledge context."""
    labels: Mapping[str, str]          # storage method -> display label

    def normalize(self, name: str) -> str: ...
    def canonical(self, name: str) -> str: ...
    def food_for(self, name: str) -> dict | None: ...     # storage rule entry for a food, if any


class ReferenceCatalog(Protocol):
    """Existence checks against the shared food catalog and categories."""

    def catalog_exists(self, catalog_id: int) -> bool: ...
    def category_state(self, category_id: int) -> tuple[bool, bool]: ...   # (exists, active)


class StockBatchRepository(Protocol):
    def get(self, owner_id: int, batch_id: int, *, for_update: bool = False) -> StockBatch | None: ...
    def remaining(self, owner_id: int, *, include_expired: bool = True, today: date | None = None) -> list[StockBatch]: ...
    def add(self, batch: StockBatch) -> StockBatch: ...
    def save(self, batch: StockBatch) -> None: ...
