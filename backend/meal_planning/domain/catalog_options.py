"""Which catalog recipes the member can cook this week, priced from the quotes at hand (pure)."""
from decimal import Decimal, ROUND_UP
from .measures import measure


def catalog_options(rules, rows, tools, restrictions, quotes, people):
    for row in rows:
        if rules.check_amount_tag in row["tags"]:
            continue
        if not set(row["tools"]) <= tools or not row["servings"] or not row["steps"]:
            continue
        if any(t in row["title"] for t in ("蛋糕","布丁","餅乾","飲料","甜湯","冰淇淋","雞蛋糕")):
            continue
        needs = []
        estimated = False
        for item in row["ingredients"]:
            name, unit = item["name"], item["unit"]
            if name in ("水","冷開水","開水"):
                continue
            name,q,unit,converted = measure(item, quotes)
            estimated |= converted
            if (name,unit) not in quotes or q <= 0:
                break
            qty = (q * people / row["servings"]).quantize(Decimal(".001"), rounding=ROUND_UP)
            needs.append((name,qty,unit))
        else:
            texts = [row["title"], *[i["name"] for i in row["ingredients"]], *row["steps"], *row["tags"], *[n for n,_,_ in needs]]
            allergens = [t.split(":",1)[1] for t in row["tags"] if t.startswith("過敏原:")]
            allergens += [v for a in allergens for v in rules.allergen_categories.get(a, ())]
            if needs and not rules.conflict(texts, restrictions) and not rules.conflict(allergens, restrictions, {"allergen"}):
                yield (row["title"], "、".join(row["tools"]) or "免開火", needs, row["steps"]), dict(row, estimated=estimated)
