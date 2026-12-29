"""Read explicit fridge quantities without changing inventory or shopping records."""
from collections import defaultdict
import re
from ...inventory import api as inventory
from ..domain.measures import measure
from ..domain.allocation import allocate, applied  # noqa: F401  (re-exported for callers)

AMOUNT = re.compile(r"^庫存[：:] *([0-9]{1,6}(?:[.][0-9]{1,3})?) *(公斤|公克|克|kg|g|公升|毫升|ml|cc|l|顆|粒) *$", re.I | re.M)


def fridge(session, uid, start, today):
    batches = defaultdict(list)
    rows = inventory.labelled_batches(session, uid, start, today)
    for row in rows:
        matches = AMOUNT.findall((row.notes or "").replace("\r", ""))
        if len(matches) != 1:
            continue
        q, unit = matches[0]
        name, qty, unit, approximate = measure(dict(name=row.name, quantity=q, unit=unit), set())
        if qty > 0 and not approximate:
            batches[name, unit].append(((row.expiry_date-start).days+1, qty))
    return dict(batches)
