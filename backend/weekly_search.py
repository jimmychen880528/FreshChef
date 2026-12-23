"""M6 weekly search. Keep affordable and varied paths, not a fixed recipe shortlist."""
from collections import Counter
from heapq import nsmallest
import re

from .weekly_stock import allocate

FAMILIES = (
    ("雞肉", r"雞胸|雞腿|雞翅|雞肉|雞柳|全雞|雞里肌"),
    ("豬肉", r"豬|排骨|松阪|五花肉|里肌|火腿|午餐肉"),
    ("牛肉", r"牛肉|牛排|牛腱|牛腩"),
    ("魚類", r"鮭魚|鱸魚|鯛魚|鯖魚|鱈魚|虱目魚|吻仔魚|魚片"),
    ("蝦類", r"蝦仁|白蝦|草蝦|明蝦"),
    ("豆製品", r"豆腐|豆干|豆皮|豆包"),
    ("菇類", r"菇|蘑菇"),
)
PROTEINS = {"雞肉","豬肉","牛肉","魚類","蝦類","豆製品","雞蛋"}
SEASONINGS = set("食用油 鹽 糖 胡椒粉 白胡椒粉 黑胡椒 米酒 香油 醬油 太白粉 薑 蒜頭 青蔥 辣椒 白米 白飯 高湯".split())


def components(needs):
    # Prefer substantial proteins, otherwise use the largest non-seasoning.
    choices = []
    for name, qty, unit in needs:
        if name in SEASONINGS or unit == "毫升":
            continue
        grams = float(qty) * (50 if name == "雞蛋" and unit == "顆" else 1)
        group = next((g for g, pattern in FAMILIES if re.search(pattern, name)), name)
        protein = group in PROTEINS
        choices.append((protein and grams >= 40, grams, group))
    main = max(choices)[2] if choices else needs[0][0]
    threshold = max(20, sum(g for _,g,_ in choices)*0.12)
    return main, frozenset({main} | {group for _,g,group in choices if g >= threshold or group == "菇類"})


def overlap(parts):
    # Penalise a substantial ingredient from its third dinner, even as a side.
    counts = Counter(group for meal in parts for group in meal)
    return sum(max(0, n-2)**2 for n in counts.values())


def repetition(groups):
    counts = Counter(groups)
    return (sum(max(0, n-2) for n in counts.values()),
            len(groups)-len(counts),
            sum(a == b for a,b in zip(groups, groups[1:])))


def protein_variety(groups):
    # A soft tie breaker: inexpensive vegetable sides should not occupy every slot.
    return -min(4, len(PROTEINS.intersection(groups)))


def weekly_paths(pool, count, urgent, scores, stock, estimate, budget, week, progress):
    """Expand all dishes at each depth. Keep multiple distinct partial menus per goal."""
    groups, parts = zip(*(components(m[2]) for m in pool))
    names = [{n for n,_,_ in m[2]} for m in pool]
    values = [scores[m[0]] for m in pool]
    shift = (week.toordinal() // 7 * 7) % len(pool) if week else 0
    beam = [()]
    for depth in range(1, count+1):
        options = []
        for prefix in beam:
            base = Counter()
            for i in prefix:
                for n,q,u in pool[i][2]:
                    base[n,u] += q
            for i in range(len(pool)):
                if i in prefix:
                    continue
                path = prefix + (i,)
                if depth == count:
                    yield path
                    continue
                amounts = base.copy()
                for n,q,u in pool[i][2]:
                    amounts[n,u] += q
                if stock:
                    amounts.subtract(allocate((pool[j][2] for j in path), stock))
                total = estimate(amounts)
                if total is None:
                    continue
                if total <= budget:
                    progress[0] = depth

                used = set().union(*(names[j] for j in path))
                fresh = tuple(n not in used for n in urgent)
                selected = [groups[j] for j in path]
                variety = repetition(selected) + (overlap(parts[j] for j in path),)
                proteins = protein_variety(selected)
                taste = -sum(values[j] for j in path)
                tie = (i-shift) % len(pool)
                options.append(((total > budget, fresh, variety, taste, proteins, total, tie),
                                (total, variety, taste, tie),
                                (total > budget, taste, fresh, variety, total, tie), path))
        if depth == count:
            return
        # Dedupe dish sets across objectives so permutations do not consume the beam.
        kept = {}
        for criterion, width in ((0,6), (1,5), (2,3)):
            added = 0
            for option in nsmallest(width*len(beam)+width, options, key=lambda x:x[criterion]):
                path = option[-1]
                key = frozenset(path)
                if key not in kept:
                    kept[key] = path
                    added += 1
                    if added == width:
                        break
        beam = list(kept.values())
        if not beam:
            return
