"""The MealPlan aggregate: a week of dinners with their purchases, saved once per signed draft."""
from dataclasses import dataclass
from typing import Protocol

from ...kernel.errors import DomainError

HISTORY_LIMIT = 30   # plans kept per member; older ones are trimmed when a new one is saved


class PlanChanged(DomainError):
    status, code = 422, "PLAN_CHANGED"

    def __init__(self):
        super().__init__("評價或家庭限制已變更，請重新產生草稿。")


@dataclass
class MealPlan:
    owner_id: int
    budget: float
    people: int
    estimated_total: float
    days: list
    purchases: list
    week_start: object = None
    scope: str = "dinner"
    draft_signature: str | None = None
    id: int | None = None

    def ensure_still_allowed(self, is_allowed):
        """A draft may sit for a while; ratings and family limits can change before it is confirmed."""
        if not all(is_allowed(day) for day in self.days):
            raise PlanChanged()


class MealPlanRepository(Protocol):
    def find_id_by_signature(self, owner_id, signature) -> int | None: ...
    def add(self, plan: MealPlan) -> MealPlan: ...          # assigns plan.id and writes the per-day rows
    def trim_history(self, owner_id) -> None: ...
    def latest_id_for_week(self, owner_id, week_start) -> int | None: ...
    def recent(self, owner_id) -> list: ...
