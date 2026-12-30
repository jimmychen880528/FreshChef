"""Public surface of the recipes context for other contexts (shopping, meal planning)."""

from ..food_knowledge.api import canonical
from .infrastructure.repositories import SqlCatalogRepository, SqlRatingRepository, SqlRecipeRepository
from .application.candidates import catalog_rows, owned_recipe, save_recipe, snapshot  # noqa: F401


def missing_ingredients(session, owner_id, recipe_id):
    """{(canonical name, unit)} the member still lacks for one of their saved recipes; None when it is not theirs."""
    recipe = SqlRecipeRepository(session).get(owner_id, recipe_id, lock=True)
    if recipe is None:
        return None
    return {(canonical(i.name), i.unit) for i in recipe.ingredients if not i.available}


def catalog_entries(session):
    """Every shared catalog recipe, by id."""
    return SqlCatalogRepository(session).all()


def catalog_entry(session, catalog_id):
    """One shared catalog recipe by id, or None."""
    return SqlCatalogRepository(session).get(catalog_id)


def rating_rows(session, owner_id):
    """[(preference_key, stars, features, recipe title)] for every recipe the member rated."""
    return SqlRatingRepository(session).titled(owner_id)


# --- re-exports used by meal planning (generated from its actual imports) ---
from .domain.taste import PreferenceProfile, annotate, catalog_key, features, legacy_key  # noqa: F401,E402
from .domain.rules import CHECK_AMOUNT_TAG, TO_TASTE, conflict, rank_recipes  # noqa: F401,E402
from .application.validation import catalog_recipes  # noqa: F401,E402
from .infrastructure.rating_store import profile_for, rating_for, save_rating  # noqa: F401,E402
from .interface.schemas import RecipeRatingInput  # noqa: F401,E402


def cooking_log(session, owner_id, limit=20):
    """(total, [(recipe id, title, cooked at)]) of the meals the member finished, newest first."""
    from sqlalchemy import func, select
    from .infrastructure.models import CookingHistory, Recipe

    total = session.scalar(select(func.count()).select_from(CookingHistory).where(CookingHistory.user_id == owner_id))
    rows = session.execute(
        select(Recipe.id, Recipe.title, CookingHistory.created_at)
        .join(CookingHistory, (CookingHistory.recipe_id == Recipe.id) & (CookingHistory.user_id == Recipe.user_id))
        .where(CookingHistory.user_id == owner_id)
        .order_by(CookingHistory.created_at.desc(), CookingHistory.id.desc())
        .limit(limit)
    )
    return total, [tuple(r) for r in rows]
