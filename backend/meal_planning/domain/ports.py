"""What the weekly planner needs from other contexts, as one interface.

The planner is pure scheduling and pricing arithmetic; everything that belongs to the recipes, pricing or
food_knowledge contexts (conflict checks, preference keys, quote selection, allergen groups) comes in through
this port. application/planning_rules.py provides the real implementation.
"""
from collections.abc import Mapping, Sequence
from typing import Protocol


class PlanningRules(Protocol):
    allergen_categories: Mapping[str, Sequence[str]]
    check_amount_tag: str

    def conflict(self, texts, restrictions, kinds=None) -> bool: ...
    def catalog_key(self, row) -> str: ...
    def legacy_key(self, title) -> str: ...
    def features(self, ingredients, cuisine=None): ...
    def select_quotes(self, offers, name, quantity, unit) -> list: ...
    def new_profile(self): ...      # an empty taste profile: .stars == {} and .score(key, features) == 0
