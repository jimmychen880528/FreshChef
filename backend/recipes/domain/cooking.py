"""Cooking a recipe: an idempotent CookingRecord and the rules for which stock may be used."""

from dataclasses import dataclass
from typing import Protocol

from ...kernel.errors import DomainError


class RequestReused(DomainError):
    status, code = 409, "CONFLICT"

    def __init__(self):
        super().__init__("request_id 已使用，內容不同")


class NotCompletable(DomainError):
    """The recipe or the stock cannot be cooked with (400 VALIDATION_ERROR)."""


@dataclass
class CookingRecord:
    owner_id: int
    recipe_id: int
    request_id: str
    request_hash: str
    result: dict | None = None
    id: int | None = None

    def replay(self, request_hash):
        """The same request_id with the same content returns the stored result; different content is a conflict."""
        if self.request_hash != request_hash:
            raise RequestReused()
        return self.result

    def finish(self, result):
        self.result = result


class CookingRepository(Protocol):
    def find(self, owner_id, request_id, *, lock=False) -> CookingRecord | None: ...
    def add(self, record: CookingRecord) -> CookingRecord: ...  # assigns record.id
    def save(self, record: CookingRecord) -> None: ...


def ensure_recipe_is_safe(has_allergen_conflict):
    if has_allergen_conflict:
        raise NotCompletable("食譜可能含家庭過敏食材，不能完成料理")


def ensure_stock_usable(food, today, belongs_to_recipe, has_allergen_conflict):
    """Stock used while cooking must be part of the recipe, still remaining, with a known and unexpired date."""
    if (
        not belongs_to_recipe
        or food.stock_status != "remaining"
        or food.expiry_date is None
        or food.expiry_date < today
    ):
        raise NotCompletable("食材不在食譜、已用完、已過期或效期未確認")
    if has_allergen_conflict:
        raise NotCompletable("含家庭過敏食材")
