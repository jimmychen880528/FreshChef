"""七餐候選、按效期扣抵庫存與採買計價。"""
from collections import Counter,defaultdict
from decimal import Decimal, ROUND_CEILING
from itertools import combinations, combinations_with_replacement
from .weekly_stock import allocate, applied
from .weekly_catalog import catalog_options
from .recipe_rules import conflict
from .shopping_rules import select_quotes

class NoFeasiblePlan(ValueError): pass

class BudgetShortfall(NoFeasiblePlan):
    def __init__(self, minimum):
        self.minimum = minimum
        super().__init__(f"預算不足，最低需 NT${minimum:,.0f}")


# 取自 V1.3.5 展示版 market.js；每人原始份量，不按預算縮減。
POOL = [
 ('番茄雞蛋豆腐飯','炒鍋',[('白米',90,'克'),('牛番茄',120,'克'),('雞蛋',2,'顆'),('板豆腐',150,'克'),('青花菜',100,'克')],['用炒鍋加水煮飯。','番茄、豆腐與蛋炒熟，青花菜汆燙搭配。']),
 ('雞胸高麗菜飯','炒鍋',[('白米',90,'克'),('雞胸肉',130,'克'),('高麗菜',180,'克')],['用炒鍋加水煮飯。','雞肉切片炒熟，高麗菜炒熟。']),
 ('地瓜豆腐蔬菜餐','電鍋',[('地瓜',250,'克'),('板豆腐',200,'克'),('青花菜',150,'克'),('紅蘿蔔',80,'克')],['地瓜蒸熟。','豆腐、蔬菜蒸熟後調味。']),
 ('雞肉番茄拌飯','炒鍋',[('白米',90,'克'),('雞胸肉',130,'克'),('牛番茄',150,'克'),('青花菜',100,'克')],['用炒鍋加水煮飯。','炒熟雞肉與番茄；蔬菜汆燙。']),
 ('高麗菜蛋豆腐飯','炒鍋',[('白米',90,'克'),('雞蛋',2,'顆'),('板豆腐',150,'克'),('高麗菜',150,'克')],['用炒鍋加水煮飯。','高麗菜、豆腐與蛋炒熟。']),
 ('雞胸地瓜蔬菜餐','電鍋',[('地瓜',250,'克'),('雞胸肉',150,'克'),('紅蘿蔔',100,'克'),('青花菜',100,'克')],['地瓜蒸熟。','雞肉與蔬菜蒸熟。']),
 ('番茄蔬菜豆腐飯','炒鍋',[('白米',90,'克'),('板豆腐',220,'克'),('牛番茄',120,'克'),('紅蘿蔔',80,'克'),('高麗菜',100,'克')],['用炒鍋加水煮飯。','豆腐及蔬菜炒熟後搭配。'])
]

def price_needs(amounts, quotes, cache, whole, budget, minimum=None):
    purchases=[]
    total=Decimal(0)
    for (name,unit),qty in sorted(amounts.items()):
        if qty <= 0:
            continue
        key=(name,unit,qty)
        if key not in cache:
            options = quotes.get((name,unit))
            if not options:
                # A stock-only ingredient cannot cover the full week.
                return None
            if options[0].get("source_type") == "wholesale":
                # Sold by weight. Never round wholesale needs to a whole kilogram.
                cache[key] = dict(offer=options[0], packs=1,
                                  total=Decimal(str(options[0]["price"]))*qty/1000)
            else:
                cache[key]=select_quotes(options,name,qty,unit)[0]
        quote=cache[key]
        line_total = quote['total']
        if whole:
            line_total = line_total.to_integral_value(rounding=ROUND_CEILING)
        total += line_total
        if total>budget and minimum is not None and total>=minimum: return None
        purchases.append(dict(name=name,quantity=float(qty),unit=unit,offer=quote['offer'],packs=quote['packs'],total=int(line_total) if whole else float(line_total)))
    return total, purchases


def reprice(days, offers, stock, budget):
    quotes = defaultdict(list)
    for offer in offers:
        if offer["availability"] != "out_of_stock" and offer["currency"] == "TWD":
            quotes[offer["product_name"], offer["unit"]].append(offer)
    amounts = Counter()
    for day in days:
        for item in day["ingredients"]:
            amounts[item["name"],item["unit"]] += Decimal(str(item["quantity"]))
    amounts.subtract(applied(days, stock))
    return price_needs(amounts, quotes, {}, True, budget)


def build_plan(budget, people, tools, restrictions, offers, *, urgent=(), count=7, fixed=(), skip=None, catalog=None, previous=(), stock=None, swap_day=None, week=None):
    """枚舉七餐組合，先最大化種類數，再最小化總整包成本。"""
    pool=[]
    quotes=defaultdict(list)
    for offer in offers:
        if offer['availability']!='out_of_stock' and offer['currency']=='TWD':
            quotes[(offer['product_name'],offer['unit'])].append(offer)
    available = set(quotes) | set(stock or {})
    for title,tool,needs,steps in POOL:
        needs=[*needs,('食用油',10,'毫升'),('鹽',1,'克')]
        if tool in tools and not conflict([title,*steps,*[n for n,_,_ in needs]],restrictions) and all((n,u) in available for n,_,u in needs):
            pool.append((title,tool,needs,steps))
    pool = [(title, tool, [(n,q*people,u) for n,q,u in needs], steps)
            for title,tool,needs,steps in pool]
    sources = {}
    seen = {meal[0] for meal in pool}
    for meal, row in catalog_options(catalog or [], tools, restrictions, available, people):
        if meal[0] not in seen:
            sources[meal[0]] = row
            pool.append(meal)
            seen.add(meal[0])
    if stock:
        def covered(meal):
            need = Counter()
            for name, qty, unit in meal[2]:
                if (name,unit) not in quotes:
                    need[name,unit] += qty
            return all(q <= sum(v for _,v in stock[k]) for k,q in need.items())
        pool = [meal for meal in pool if covered(meal)]
    if catalog is not None and not fixed and len(pool) > 16:
        # Bound weekly combinations. Swaps still search every eligible recipe.
        def priority(meal):
            names = {n for n,_,_ in meal[2]}
            return (tuple(n not in names for n in urgent), meal[0] not in sources)
        ranked = sorted(pool, key=priority)
        # Reserve a candidate for each expiring ingredient before filling remaining slots.
        first = []
        for name in urgent:
            meal = next((m for m in ranked if any(x[0] == name for x in m[2])), None)
            if meal and meal not in first:
                first.append(meal)
        ranked = first + [m for m in ranked if m not in first]
        pool = ranked[:16]
        if week is not None:
            # Preserve urgent candidates and rotate four additional slots across weeks.
            others = ranked[12:]
            offset = (week.toordinal() // 7 * 4) % len(others)
            pool = ranked[:12] + (others[offset:] + others[:offset])[:4]
    names_by_meal = [{x[0] for x in meal[2]} for meal in pool]
    minimum=None
    best=None
    cache={}
    if fixed:
        # Lock six dinners by title and reprice their combined packages with each alternative.
        titles = [meal[0] for meal in pool]
        if any(name not in titles for name in fixed):
            raise NoFeasiblePlan("原菜單條件已變更，請重新排週")
        locked = tuple(titles.index(name) for name in fixed)
        combos = (locked+(i,) for i, name in enumerate(titles) if name != skip and name not in fixed)
        if not any(name != skip and name not in fixed for name in titles):
            raise NoFeasiblePlan("目前沒有不重複且可完整計價的替代菜")
    elif catalog is not None:
        if len(pool) < count:
            raise NoFeasiblePlan("可完整計價的不重複菜色不足，請確認廚具、忌口與報價")
        combos = combinations(range(len(pool)), count)
    else:
        combos = combinations_with_replacement(range(len(pool)),count)
    for combo in combos:
        diversity=len(set(combo))
        if not urgent and best and diversity < -best[0][1]: continue
        amounts=Counter()
        for i in combo:
            for name,q,unit in pool[i][2]:
                amounts[(name,unit)]+=q
        if stock:
            order = list(combo)
            if fixed:
                order.insert(swap_day-1, order.pop())
            elif urgent:
                pending = list(urgent)
                ordered = []
                while pending and order:
                    i = min(order, key=lambda j: tuple(n not in names_by_meal[j] for n in pending))
                    ordered.append(i)
                    order.remove(i)
                    pending = [n for n in pending if n not in names_by_meal[i]]
                order = ordered + order
            amounts.subtract(allocate((pool[i][2] for i in order), stock))
        cost = price_needs(amounts, quotes, cache, catalog is not None, budget, minimum)
        if cost is None:
            continue
        total, purchases = cost
        minimum = total if minimum is None else min(minimum,total)
        if total > budget:
            continue
        used = {name for name, _ in amounts}
        priority = tuple(name not in used for name in urgent)
        recent = fixed and pool[combo[-1]][0] in previous
        penalty = previous.index(pool[combo[-1]][0])+1 if recent else 0
        rank=(priority,-diversity,penalty,-sum(pool[i][0] in sources for i in combo),total,combo)
        if best is None or rank<best[0]:
            best=(rank,purchases,order if stock and not fixed else combo)
    if best is None and minimum is not None:
        raise BudgetShortfall(minimum)
    if best is None: raise NoFeasiblePlan('目前沒有符合預算、廚具、忌口及完整報價的七餐方案')
    (_,_,_,_,total,_),purchases,combo=best
    replacement = pool[combo[-1]][0] if fixed else None
    remaining=Counter(combo)
    days=[]
    while remaining:
        for i in list(remaining):
            title,tool,needs,steps=pool[i]
            days.append(dict(day=len(days)+1,title=title,tool=tool,
                ingredients=[dict(name=n,quantity=float(q),unit=u) for n,q,u in needs],
                steps=[*steps,'使用食用油與鹽適量調味；食材與調味料須人工核對過敏原，肉品及蛋務必煮熟。']))
            if title in sources:
                row = sources[title]
                days[-1].update(recipe_id=row["id"],source_url=row["url"],license=row["license"],
                                steps=steps, demo_portions=row["estimated"])
            remaining[i]-=1
            if remaining[i]==0: del remaining[i]
    if fixed:
        days = [next(d for d in days if d["title"] == replacement)]
    return total,days,purchases

