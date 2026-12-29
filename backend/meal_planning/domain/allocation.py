"""Stock allocation: which proposed meals consume which labelled stock, earliest expiry first (pure)."""
from collections import Counter
from decimal import Decimal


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
