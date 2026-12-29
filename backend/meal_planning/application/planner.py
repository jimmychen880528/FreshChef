"""七餐規劃：規則在 domain.planner，這裡把真正的跨領域規則（PlanningRules）接上去，並保留原本的呼叫簽名。"""
from ..domain import planner as _planner
from ..domain.planner import BudgetShortfall, COOKING_NOTICE, NoFeasiblePlan, POOL  # noqa: F401  (re-exported)
from .planning_rules import RULES


def saved_day_conflicts(day, restrictions):
    return _planner.saved_day_conflicts(RULES, day, restrictions)


def reprice(days, offers, stock, budget):
    return _planner.reprice(RULES, days, offers, stock, budget)


def build_plan(*args, **kwargs):
    return _planner.build_plan(RULES, *args, **kwargs)
