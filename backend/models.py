"""ORM entry point.

Every model lives in the bounded context that owns it. This module imports them all, so
``import backend.models`` registers every table on ``Base.metadata`` (scripts, tests and tooling rely on
that) and the historical ``from backend.models import X`` imports keep working.
The schema itself is managed by Alembic (baseline 0001 plus the migrations).
"""
from .kernel.db import Base, MasterFields  # noqa: F401
from .identity.models import User, Admin, SessionFields, UserSession, AdminSession, PasswordReset, AdminLog  # noqa: F401
from .household.models import FamilySettings, FamilyMember, MemberFoodRestriction, UserKitchenware, Kitchenware  # noqa: F401
from .food_knowledge.infrastructure.models import FoodCategory, FoodCatalog, FoodCatalogCategory  # noqa: F401
from .inventory.infrastructure.models import Ingredient, IngredientCategory  # noqa: F401
from .intake.infrastructure.models import OCRRecord, GeminiUsage  # noqa: F401
from .recipes.infrastructure.models import (  # noqa: F401
    Recommendation, Recipe, RecipeRating, RecipeCatalog, RecipeIngredient, RecipeStep, RecipeKitchenware, CookingHistory)
from .shopping.models import ShoppingItem  # noqa: F401
from .pricing.infrastructure.models import PriceComparison  # noqa: F401
from .nutrition.models import FoodNutrition  # noqa: F401
from .notifications.models import Notification  # noqa: F401
from .meal_planning.infrastructure.models import WeeklyMealPlan, WeeklyMealDay  # noqa: F401
