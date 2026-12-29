"""Read-only shared recipes. Supplemental packs are local M6 demo fixtures only."""
from ...recipes import api as recipes
from ..domain.measures import PACKS, PORTIONS, ESTIMATES, canonical, measure  # noqa: F401  (re-exported for callers)

# (unit, package quantity, demo TWD). Never inserted into price_comparisons.
def load_catalog(session, offers, demo=False):
    if demo:
        present = {(o["product_name"], o["unit"]) for o in offers}
        offers.extend(dict(store="M6 模擬估價", product_name=name, unit=unit,
                           price=price, package_quantity=size, currency="TWD",
                           source_type="demo", availability="unknown", source_url=None, observed_at=None)
                      for name, (unit,size,price) in PACKS.items() if (name,unit) not in present)
    return [dict(source=r.source, external_id=r.external_id, cuisine=r.cuisine_tag,
                 difficulty=r.difficulty, minutes=r.minutes, title=r.title.strip(), tools=r.required_kitchenware, ingredients=r.ingredients,
                 steps=r.steps, tags=r.tags, servings=r.servings, url=r.source_url,
                 license=r.source_license, demo=demo, id=r.id)
            for r in recipes.catalog_entries(session)]


def catalog_options(rows, tools, restrictions, quotes, people):
    """Catalog recipes the member can cook and price this week (see domain.catalog_options)."""
    from ..domain.catalog_options import catalog_options as options
    from .planning_rules import RULES
    return options(RULES, rows, tools, restrictions, quotes, people)
