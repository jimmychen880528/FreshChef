"""Public surface of the food_knowledge context.

Other contexts import from here (never from food_knowledge.domain.* or .infrastructure.*), so the
vocabulary and safety rules can be reorganised inside the context without touching callers.
"""
from .domain.allergens import allergen_tags, extra as allergen_extras  # noqa: F401
from .domain.diets import KEYS as DIET_KEYS  # noqa: F401
from .domain.food_names import FOOD_CLASSES, food_names, normalize_food_name  # noqa: F401
from .domain.matching import mentions, plain_food, processed_of  # noqa: F401
from .domain.reference_lists import ALLERGEN_CATEGORIES, KITCHENWARE, OFFICIAL_CATEGORIES  # noqa: F401
from .domain.storage_rules import storage_rule, food_for as storage_food_for, _STORAGE_LABELS as STORAGE_LABELS  # noqa: F401
from .domain.synonyms import canonical, group, norm, same_food, substitute  # noqa: F401
from .domain.typos import EXTRA_FOODS, OTHER_TOOLS, known_names, one_off, restore as restore_typo, restore_sound, sound_alike  # noqa: F401


# --- reference-data queries that need a database session (used by inventory and others) ---
from sqlalchemy import func, select  # noqa: E402
from .infrastructure.models import FoodCatalog, FoodCatalogCategory, FoodCategory  # noqa: E402


def catalog_exists(session, catalog_id):
    """True when the food catalog entry exists (shared read lock keeps it alive until commit)."""
    return session.scalar(select(FoodCatalog.id).where(FoodCatalog.id==catalog_id).with_for_update(read=True)) is not None


def category_state(session, category_id):
    """(exists, active) for a food category; shared read lock like catalog_exists."""
    row=session.scalar(select(FoodCategory).where(FoodCategory.id==category_id).with_for_update(read=True))
    return (False,False) if row is None else (True,bool(row.active))


def find_catalog_entry(session, name):
    """(catalog id, active category ids) of the first catalog entry named like this food (aliases resolved), or None."""
    row=session.scalar(select(FoodCatalog).where(FoodCatalog.name==canonical(name)).order_by(FoodCatalog.id).limit(1))
    if row is None:
        return None
    category_ids=tuple(session.scalars(select(FoodCatalogCategory.category_id)
        .join(FoodCategory,FoodCategory.id==FoodCatalogCategory.category_id)
        .where(FoodCatalogCategory.catalog_id==row.id,FoodCategory.active.is_(True))
        .order_by(FoodCatalogCategory.category_id)))
    return row.id,category_ids


def category_names(session, category_ids):
    """category id -> name, active or not (stock keeps pointing at categories that were later disabled)."""
    ids=list(category_ids)
    if not ids:
        return {}
    rows=session.execute(select(FoodCategory.id,FoodCategory.name).where(FoodCategory.id.in_(ids))).all()
    return {category_id:name for category_id,name in rows}


def list_categories(session, scope="all"):
    """Active categories ordered by id; scope 'recognition' keeps only the five official ones, in their order."""
    rows=list(session.scalars(select(FoodCategory).where(FoodCategory.active.is_(True)).order_by(FoodCategory.id)))
    if scope=="recognition":
        by_name={row.name:row for row in rows}
        rows=[by_name[name] for name in OFFICIAL_CATEGORIES if name in by_name]
    return [{"id":row.id,"name":row.name,"active":row.active} for row in rows]


def search_catalog(session, keyword="", category_id=None):
    """Catalog entries (with their active category ids) matching a keyword and/or category."""
    q=select(FoodCatalog)
    if keyword:
        clean=keyword.strip()
        normalized=canonical(clean)
        if normalized!=clean.casefold():
            q=q.where(func.lower(FoodCatalog.name)==normalized.lower())
        else:
            q=q.where(func.strpos(func.lower(FoodCatalog.name),clean.lower())>0)
    if category_id is not None:
        q=q.where(select(FoodCatalogCategory.catalog_id).join(FoodCategory,FoodCategory.id==FoodCatalogCategory.category_id).where(FoodCatalogCategory.catalog_id==FoodCatalog.id,FoodCategory.id==category_id,FoodCategory.active.is_(True)).exists())
    items=[]
    for row in session.scalars(q.order_by(FoodCatalog.id)):
        ids=list(session.scalars(select(FoodCategory.id).join(FoodCatalogCategory,FoodCategory.id==FoodCatalogCategory.category_id).where(FoodCatalogCategory.catalog_id==row.id,FoodCategory.active.is_(True)).order_by(FoodCategory.id)))
        item={"id":row.id,"name":row.name,"category_ids":ids}
        if row.default_unit is not None: item["default_unit"]=row.default_unit
        items.append(item)
    return items

# --- vocabulary and rules other contexts also use (modules are exposed as namespaces) ---
from .domain import allergens, diets, health, matching, reference_lists, synonyms  # noqa: F401,E402
from .domain import food_names as ingredient_master  # noqa: F401,E402  (the module; ``food_names`` above is the function)
from .domain.allergens import SPECIES_EXTRA  # noqa: F401,E402
from .domain.diets import KEYS  # noqa: F401,E402
from .domain.food_names import names  # noqa: F401,E402
from .domain.health import is_low_oil_low_salt  # noqa: F401,E402
from .domain.matching import OTHER_EGGS  # noqa: F401,E402
from .domain.reference_lists import CUISINES, recipe_problems  # noqa: F401,E402
from .domain.synonyms import substitute_names  # noqa: F401,E402
