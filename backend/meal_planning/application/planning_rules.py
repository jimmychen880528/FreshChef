"""The real PlanningRules: the recipes, pricing and food_knowledge behaviour the planner needs, via their apis."""
from ...food_knowledge import api as food
from ...pricing import api as pricing
from ...recipes import api as recipes


class DefaultPlanningRules:
    allergen_categories = food.ALLERGEN_CATEGORIES
    check_amount_tag = recipes.CHECK_AMOUNT_TAG

    def conflict(self, texts, restrictions, kinds=None):
        return recipes.conflict(texts, restrictions) if kinds is None else recipes.conflict(texts, restrictions, kinds)

    def catalog_key(self, row):
        return recipes.catalog_key(row)

    def legacy_key(self, title):
        return recipes.legacy_key(title)

    def features(self, ingredients, cuisine=None):
        return recipes.features(ingredients, cuisine)

    def select_quotes(self, offers, name, quantity, unit):
        return pricing.select_quotes(offers, name, quantity, unit)

    def new_profile(self):
        return recipes.PreferenceProfile()


RULES = DefaultPlanningRules()
