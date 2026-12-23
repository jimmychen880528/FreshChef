"""Read-only shared recipes. Supplemental packs are local M6 demo fixtures only."""
from decimal import Decimal, ROUND_UP
from sqlalchemy import select
from .models import RecipeCatalog
from .recipe_rules import conflict, CHECK_AMOUNT_TAG
from .master_lists import ALLERGEN_CATEGORIES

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


ALIASES = {
    "芥蘭菜":"芥藍菜", "銀芽":"綠豆芽", "豆芽菜":"綠豆芽", "豬里肌肉":"豬里肌", "壽喜菇":"鴻喜菇",
    "油":"食用油", "木耳":"黑木耳", "豆乾":"豆干", "洋菇":"蘑菇",
    "沙拉油": "食用油", "植物油": "食用油", "大豆沙拉油": "食用油",
    "蔥": "青蔥", "蔥花": "青蔥", "青蔥末": "青蔥", "蔥段": "青蔥",
    "大蒜": "蒜頭", "蒜末": "蒜頭", "蒜瓣": "蒜頭", "蒜": "蒜頭",
    "薑末": "薑", "薑絲": "薑", "生薑": "薑", "老薑": "薑", "薑片": "薑",
    "胡蘿蔔": "紅蘿蔔", "甘藍菜": "高麗菜", "番薯": "地瓜", "花椰菜（綠）": "青花菜",
    "蛋": "雞蛋", "食鹽": "鹽", "精鹽": "鹽", "砂糖": "糖", "白砂糖": "糖",
    "蕃茄": "牛番茄", "番茄": "牛番茄", "牛蕃茄": "牛番茄",
}
# Kitchen measures are estimates. Never convert an unknown item by a generic density.
SPOONS = {"茶匙":5, "小匙":5, "小勺":5, "大匙":15, "湯匙":15, "大勺":15}
GRAMS_PER_TSP = {"白芝麻":3, "冰糖":4, "沙茶醬":5, "韓式辣椒醬":6, "豆瓣醬":6, "番茄醬":5, "韓式辣椒粉":2, "胡椒粉":2, "白胡椒粉":2, "鹽":5, "糖":4, "太白粉":3, "黑胡椒":2, "蒜頭":3, "薑":3}
LIQUID = {"黑麻油","味醂","魚露","烏醋","檸檬汁","蠔油","醬油膏","白醋","鮮奶","食用油","醬油","香油","橄欖油","米酒"}
ESTIMATES = {
    ("小黃瓜","根"): (100,"克"), ("絲瓜","條"): (400,"克"),
    ("大黃瓜","根"): (400,"克"), ("櫛瓜","條"): (200,"克"),
    ("米酒","克"): (1,"毫升"), ("雞高湯","毫升"): (1,"克"),
    ("雞蛋","枚"): (1,"顆"), ("白芝麻","適量"): (3,"克"),
    ("辣椒","根"): (10,"克"), ("紅辣椒","根"): (10,"克"),
    ("香茅","根"): (15,"克"), ("紅蔥頭","瓣"): (5,"克"),
    ("豆豉","大匙"): (10,"克"),
    ("白胡椒粉","適量"): (1,"克"), ("胡椒粉","適量"): (1,"克"),
    ("米酒","適量"): (10,"毫升"), ("九層塔","適量"): (5,"克"),
    ("青蔥","支"): (15,"克"), ("空心菜","把"): (250,"克"),
    ("地瓜葉","把"): (250,"克"), ("嫩豆腐","盒"): (300,"克"),
    ("香菜","適量"): (5,"克"), ("紅辣椒","條"): (10,"克"),
    ("蒜頭","瓣"): (5,"克"), ("青蔥","根"): (15,"克"),
    ("薑","片"): (3,"克"), ("洋蔥","顆"): (200,"克"), ("紅蘿蔔","根"): (150,"克"),
    ("馬鈴薯","個"): (180,"克"), ("香菇","朵"): (15,"克"), ("杏鮑菇","支"): (80,"克"),
    ("豆腐","盒"): (300,"克"), ("板豆腐","盒"): (400,"克"), ("牛番茄","顆"): (150,"克"),
    ("高麗菜","顆"): (1000,"克"), ("白米","杯"): (150,"克"), ("小黃瓜","條"): (100,"克"),
    ("青蔥","適量"): (10,"克"), ("薑","適量"): (5,"克"), ("蒜頭","適量"): (5,"克"),
    ("黑胡椒","適量"): (1,"克"), ("香油","適量"): (5,"毫升"), ("太白粉","適量"): (5,"克"),
    ("食用油","克"): ("1.087","毫升"), ("醬油","克"): ("0.87","毫升"),
    ("雞蛋","克"): ("0.02","顆"),
}


def canonical(name):
    name = name.strip()
    return ALIASES.get(name, name)


def measure(item, quotes):
    name = canonical(item["name"])
    unit = item["unit"].strip().lower()
    q = Decimal(str(item["quantity"]))
    unit = {"公克":"克", "g":"克", "cc":"毫升", "ml":"毫升", "毫公升":"毫升"}.get(unit,unit)
    if unit in ("台斤","臺斤","斤","台兩","臺兩","兩"):
        q *= Decimal("600" if unit.endswith("斤") else "37.5")
        unit = "克"
    if unit in ("公斤","kg","公升","l"):
        q *= 1000
        unit = "克" if unit in ("公斤","kg") else "毫升"
    if name == "雞蛋" and unit in ("個","粒","隻"):
        unit = "顆"
    if (name,unit) in quotes:
        return name,q,unit,False
    if unit in SPOONS and name in LIQUID:
        return name,q*SPOONS[unit],"毫升",True
    if unit in SPOONS and name in GRAMS_PER_TSP:
        return name,q*SPOONS[unit]*GRAMS_PER_TSP[name]/5,"克",True
    conversion = ESTIMATES.get((name,unit)) or PORTIONS.get((name,unit))
    if conversion:
        factor, unit = conversion
        q *= Decimal(str(factor))
    return name,q,unit,bool(conversion)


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
            for r in session.scalars(select(RecipeCatalog).order_by(RecipeCatalog.id))]


def catalog_options(rows, tools, restrictions, quotes, people):
    for row in rows:
        if CHECK_AMOUNT_TAG in row["tags"]:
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
            allergens += [v for a in allergens for v in ALLERGEN_CATEGORIES.get(a, ())]
            if needs and not conflict(texts, restrictions) and not conflict(allergens, restrictions, {"allergen"}):
                yield (row["title"], "、".join(row["tools"]) or "免開火", needs, row["steps"]), dict(row, estimated=estimated)
