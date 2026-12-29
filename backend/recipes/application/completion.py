"""Cook a recipe: replay-safe, all-or-nothing stock updates inside the caller's member-locked transaction."""

from ...food_knowledge.api import canonical, substitute
from ...household.api import restrictions_for
from ...inventory import api as inventory
from ...kernel.clock import today_tw
from ..domain.cooking import CookingRecord, ensure_recipe_is_safe, ensure_stock_usable
from ..domain.rules import conflict
from ..infrastructure.repositories import SqlCookingRepository
from .candidates import details, owned_recipe


def complete_cooking(s, uid, recipe_id, request_id, request_hash, changes):
    """Returns the result dict. A repeated request_id returns the stored result; a changed body raises RequestReused."""
    repository = SqlCookingRepository(s)
    old = repository.find(uid, request_id, lock=True)
    if old:
        return old.replay(request_hash)
    recipe = details(s, owned_recipe(s, uid, recipe_id, True))
    restrictions = restrictions_for(s, uid)
    names = {canonical(r["name"]) for r in recipe["ingredients"]}
    # a canned tuna may complete a recipe that asks for tuna
    in_recipe = lambda name: canonical(name) in names or any(substitute(name, n) for n in names)
    ensure_recipe_is_safe(
        conflict(
            [r["name"] for r in recipe["ingredients"]] + [recipe["title"], *recipe["steps"]], restrictions, {"allergen"}
        )
    )
    today = today_tw()
    rows = []
    # Check everything before writing, locking by id; any failure rolls the transaction back.
    for ident in sorted(changes):
        food = inventory.lock_batch(s, uid, ident)
        ensure_stock_usable(food, today, in_recipe(food.name), conflict([food.name], restrictions, {"allergen"}))
        rows.append(food)
    record = repository.add(CookingRecord(uid, recipe_id, request_id, request_hash))
    for food in rows:
        inventory.record_cooking_use(s, food, changes[food.id], record.id)
    s.flush()
    record.finish({"cooking_id": record.id, "updated_ingredients": inventory.present(s, uid, rows, today)})
    repository.save(record)
    return record.result
