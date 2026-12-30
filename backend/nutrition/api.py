"""Public surface of the nutrition context for other contexts (read only)."""
from sqlalchemy import func, or_, select
from .models import FoodNutrition
from .rules import NUTRIENTS, SOURCE, rank


def imported(session):
    """True when the official nutrition data has been imported."""
    return session.scalar(select(FoodNutrition.id).where(FoodNutrition.source_url == SOURCE).limit(1)) is not None


def search(session, names):
    """Samples (per 100 g) whose name or alias contains one of ``names``; exact matches first, flagged ``exact``."""
    names = [n for n in names if n]
    if not names:
        return []
    contains = [func.strpos(func.lower(column), n.lower()) > 0
                for n in names for column in (FoodNutrition.name, FoodNutrition.aliases)]
    columns = [getattr(FoodNutrition, k) for k in ("id", "name", "aliases", *NUTRIENTS)]
    rows = [dict(r) for r in session.execute(
        select(*columns).where(FoodNutrition.source_url == SOURCE, or_(*contains))).mappings()]
    rows = [(min(rank(r, n) for n in names), r) for r in rows]
    return [{"name": r["name"], "aliases": r["aliases"], "exact": not key[0],
             "nutrients": {k: None if r[k] is None else float(r[k]) for k in NUTRIENTS}}
            for key, r in sorted(rows, key=lambda x: x[0])]
