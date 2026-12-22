"""Read-only shared recipes. Supplemental packs are local M6 demo fixtures only."""
from decimal import Decimal, ROUND_UP
from sqlalchemy import select
from .models import RecipeCatalog
from .recipe_rules import conflict

# (unit, package quantity, demo TWD). Never inserted into price_comparisons.
PACKS = {
    "糖": ("克", 500, 32), "生抽": ("毫升", 250, 38),
    "醬油": ("毫升", 250, 38), "洋菇": ("顆", 10, 55),
    "豆腐": ("塊", 1, 25), "白飯": ("碗", 1, 15),
    "青蔥": ("根", 3, 15), "豬肉": ("克", 300, 95),
    "火腿": ("克", 100, 45), "豌豆": ("克", 200, 38),
    "青椒": ("克", 150, 29), "料酒": ("克", 300, 40),
    "太白粉": ("克", 200, 32), "薑": ("克", 100, 22),
    "雞腿肉": ("份", 1, 90), "紹興酒": ("毫升", 300, 85),
    "杏鮑菇": ("支", 3, 45), "麻油": ("毫升", 150, 65),
    "醬油膏": ("毫升", 250, 48), "醋": ("毫升", 250, 35),
}
# Explicit demo quantities per source recipe for otherwise unpriced measures.
PORTIONS = {
    ("牛番茄","個"): (150,"克"), ("鹽","適量"): (2,"克"),
    ("食用油","適量"): (10,"毫升"), ("糖","適量"): (5,"克"),
    ("鹽","湯匙"): (15,"克"), ("生抽","適量"): (5,"毫升"),
    ("醬油","適量"): (10,"毫升"), ("豬肉","適量"): (80,"克"),
    ("火腿","適量"): (35,"克"), ("豌豆","適量"): (30,"克"),
    ("紹興酒","適量"): (30,"毫升"), ("麻油","適量"): (10,"毫升"),
    ("醬油膏","適量"): (10,"毫升"), ("醋","適量"): (5,"毫升"),
}


def load_catalog(session, offers, demo=False):
    if demo:
        present = {(o["product_name"], o["unit"]) for o in offers}
        offers.extend(dict(store="M6 模擬估價", product_name=name, unit=unit,
                           price=price, package_quantity=size, currency="TWD",
                           source_type="demo", availability="unknown", source_url=None, observed_at=None)
                      for name, (unit,size,price) in PACKS.items() if (name,unit) not in present)
    return [dict(title=r.title.strip(), tools=r.required_kitchenware, ingredients=r.ingredients,
                 steps=r.steps, tags=r.tags, servings=r.servings, url=r.source_url,
                 license=r.source_license, demo=demo, id=r.id)
            for r in session.scalars(select(RecipeCatalog).order_by(RecipeCatalog.id))]


def catalog_options(rows, tools, restrictions, quotes, people):
    for row in rows:
        if not set(row["tools"]) <= tools or not row["servings"] or not row["steps"]:
            continue
        if any(t in row["title"] for t in ("蛋糕","布丁","餅乾","飲料","甜湯","冰淇淋","雞蛋糕")):
            continue
        needs = []
        for item in row["ingredients"]:
            name, unit = item["name"], item["unit"]
            if name in ("水","冷開水","開水"):
                continue
            q = Decimal(str(item["quantity"]))
            if row["demo"] and (name,unit) not in quotes and (name,unit) in PORTIONS:
                factor, unit = PORTIONS[name,unit]
                q *= factor
            if (name,unit) not in quotes or q <= 0:
                break
            qty = (q * people / row["servings"]).quantize(Decimal(".001"), rounding=ROUND_UP)
            needs.append((name,qty,unit))
        else:
            texts = [row["title"], *row["steps"], *row["tags"], *[n for n,_,_ in needs]]
            if needs and not conflict(texts, restrictions):
                yield (row["title"], "、".join(row["tools"]) or "免開火", needs, row["steps"]), row
