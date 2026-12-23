"""Read explicit fridge quantities without changing inventory or shopping records."""
from collections import Counter, defaultdict
from decimal import Decimal
import re
from sqlalchemy import select
from .models import Ingredient
from .weekly_catalog import measure

AMOUNT = re.compile(r"^庫存[：:] *([0-9]{1,6}(?:[.][0-9]{1,3})?) *(公斤|公克|克|kg|g|公升|毫升|ml|cc|l|顆|粒) *$", re.I | re.M)


def fridge(session, uid, start, today):
    batches = defaultdict(list)
    rows = session.scalars(select(Ingredient).where(
        Ingredient.user_id == uid, Ingredient.deleted_at.is_(None),
        Ingredient.stock_status == "remaining", Ingredient.expiry_source == "label",
        Ingredient.expiry_date >= max(start, today),
        (Ingredient.purchase_date.is_(None) | (Ingredient.purchase_date <= today))
    ).order_by(Ingredient.expiry_date, Ingredient.id))
    for row in rows:
        matches = AMOUNT.findall((row.notes or "").replace("\r", ""))
        if len(matches) != 1:
            continue
        q, unit = matches[0]
        name, qty, unit, approximate = measure(dict(name=row.name, quantity=q, unit=unit), set())
        if qty > 0 and not approximate:
            batches[name, unit].append(((row.expiry_date-start).days+1, qty))
    return dict(batches)


def allocate(meals, stock):
    """Consume earliest expiry first in a private copy for each proposed schedule."""
    left = {key: list(rows) for key, rows in stock.items()}
    used = Counter()
    for day, needs in enumerate(meals, 1):
        for name, qty, unit in needs:
            key = name, unit
            if key not in left:
                continue
            for i, (expiry, available) in enumerate(left[key]):
                if expiry < day or not available:
                    continue
                take = min(available, qty)
                left[key][i] = expiry, available-take
                used[key] += take
                qty -= take
                if not qty:
                    break
    return used


def applied(days, stock):
    meals = [[(x["name"], Decimal(str(x["quantity"])), x["unit"]) for x in d["ingredients"]] for d in days]
    return allocate(meals, stock)
