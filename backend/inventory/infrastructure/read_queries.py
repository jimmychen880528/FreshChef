"""Read side of inventory: list, dashboard and category lookups straight from SQL, bypassing the aggregate."""
from sqlalchemy import func, select

from ...food_knowledge import api as food
from ...kernel.security import invalid
from .models import Ingredient, IngredientCategory


def cat_map(session, owner_id, ids):
    """ingredient id -> [(category id, category name)] for a list of batches."""
    result = {i: [] for i in ids}
    for start in range(0, len(ids), 500):
        query = (select(IngredientCategory.ingredient_id, IngredientCategory.category_id)
                 .join(Ingredient, Ingredient.id == IngredientCategory.ingredient_id)
                 .where(Ingredient.user_id == owner_id, Ingredient.deleted_at.is_(None),
                        Ingredient.id.in_(ids[start:start + 500]))
                 .order_by(IngredientCategory.category_id))
        links = list(session.execute(query))
        names = food.category_names(session, {cid for _, cid in links})
        for ident, cid in links:
            result[ident].append((cid, names[cid]))
    return result


def list_rows(session, owner_id, category=None, keyword=None, storage=None, include=False):
    q = select(Ingredient).where(Ingredient.user_id == owner_id, Ingredient.deleted_at.is_(None))
    if not include:
        q = q.where(Ingredient.stock_status == "remaining")
    if category is not None:
        q = q.where(select(IngredientCategory.ingredient_id).where(
            IngredientCategory.ingredient_id == Ingredient.id, IngredientCategory.category_id == category).exists())
    if keyword:
        if "\x00" in keyword:
            invalid("keyword 不合法")
        q = q.where(func.strpos(func.lower(Ingredient.name), keyword.lower()) > 0)
    if storage == "unknown":
        q = q.where(Ingredient.storage.is_(None))
    elif storage is not None:
        q = q.where(Ingredient.storage == storage)
    return list(session.scalars(q.order_by(Ingredient.id)))


# The shopping context sits above inventory, so inventory cannot import it. The composition root (main.py)
# registers the counter instead; without one the dashboard reports 0.
_pending_counter = lambda session, owner_id: 0


def set_pending_shopping_counter(counter):
    global _pending_counter
    _pending_counter = counter


def pending_shopping_count(session, owner_id):
    return _pending_counter(session, owner_id)
