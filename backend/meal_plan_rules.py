"""七餐候選、按效期扣抵庫存與採買計價。"""
from collections import Counter,defaultdict
from decimal import Decimal, ROUND_CEILING
from itertools import combinations, combinations_with_replacement
from .preferences import PreferenceProfile, catalog_key, legacy_key, features
from .master_lists import ALLERGEN_CATEGORIES
from .weekly_search import components, overlap, repetition, protein_variety, weekly_paths
from .weekly_preferences import blocked
from .weekly_stock import allocate, applied
from .weekly_catalog import catalog_options
from .recipe_rules import conflict
from .shopping_rules import select_quotes

class NoFeasiblePlan(ValueError): pass

class BudgetShortfall(NoFeasiblePlan):
    def __init__(self, minimum, affordable=None):
        self.affordable = affordable
        self.minimum = minimum
        super().__init__(f"預算不足，最低需 NT${minimum:,.0f}")


# 取自 V1.3.5 展示版 market.js；每人原始份量，不按預算縮減。
COOKING_NOTICE = "使用食用油與鹽適量調味；食材與調味料須人工核對過敏原，肉品及蛋務必煮熟。"


def meal_conflicts(title, steps, names, restrictions):
    return conflict([title, *steps, *names], restrictions)


def saved_day_conflicts(day, restrictions):
    steps = day["steps"]
    # Only built-in meals append this display notice. Keep all catalog instructions.
    if "recipe_id" not in day and steps and steps[-1] == COOKING_NOTICE:
        steps = steps[:-1]
    return meal_conflicts(day["title"], steps, (i["name"] for i in day["ingredients"]), restrictions)


POOL = [
 ('番茄雞蛋豆腐飯','炒鍋',[('白米',90,'克'),('牛番茄',120,'克'),('雞蛋',2,'顆'),('板豆腐',150,'克'),('青花菜',100,'克')],['用炒鍋加水煮飯。','番茄、豆腐與蛋炒熟，青花菜汆燙搭配。']),
 ('雞胸高麗菜飯','炒鍋',[('白米',90,'克'),('雞胸肉',130,'克'),('高麗菜',180,'克')],['用炒鍋加水煮飯。','雞肉切片炒熟，高麗菜炒熟。']),
 ('地瓜豆腐蔬菜餐','電鍋',[('地瓜',250,'克'),('板豆腐',200,'克'),('青花菜',150,'克'),('紅蘿蔔',80,'克')],['地瓜蒸熟。','豆腐、蔬菜蒸熟後調味。']),
 ('雞肉番茄拌飯','炒鍋',[('白米',90,'克'),('雞胸肉',130,'克'),('牛番茄',150,'克'),('青花菜',100,'克')],['用炒鍋加水煮飯。','炒熟雞肉與番茄；蔬菜汆燙。']),
 ('高麗菜蛋豆腐飯','炒鍋',[('白米',90,'克'),('雞蛋',2,'顆'),('板豆腐',150,'克'),('高麗菜',150,'克')],['用炒鍋加水煮飯。','高麗菜、豆腐與蛋炒熟。']),
 ('雞胸地瓜蔬菜餐','電鍋',[('地瓜',250,'克'),('雞胸肉',150,'克'),('紅蘿蔔',100,'克'),('青花菜',100,'克')],['地瓜蒸熟。','雞肉與蔬菜蒸熟。']),
 ('番茄蔬菜豆腐飯','炒鍋',[('白米',90,'克'),('板豆腐',220,'克'),('牛番茄',120,'克'),('紅蘿蔔',80,'克'),('高麗菜',100,'克')],['用炒鍋加水煮飯。','豆腐及蔬菜炒熟後搭配。'])
]

def price_needs(amounts, quotes, cache, whole, budget, minimum=None, *, estimate=False):
    purchases=[]
    total=Decimal(0)
    for (name,unit),qty in (amounts.items() if estimate else sorted(amounts.items())):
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
        if estimate:
            continue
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


def build_plan(budget, people, tools, restrictions, offers, legacy_catalog=None, profile=None, *, urgent=(), count=7, fixed=(), skip=None, catalog=None, previous=(), stock=None, swap_day=None, week=None):
    """在預算內按保鮮、主食材多樣性及偏好挑選七餐。"""
    if legacy_catalog is not None:
        return build_legacy_plan(budget, people, tools, restrictions, offers, legacy_catalog, profile)
    pool=[]
    quotes=defaultdict(list)
    for offer in offers:
        if offer['availability']!='out_of_stock' and offer['currency']=='TWD':
            quotes[(offer['product_name'],offer['unit'])].append(offer)
    available = set(quotes) | set(stock or {})
    for title,tool,needs,steps in POOL:
        needs=[*needs,('食用油',10,'毫升'),('鹽',1,'克')]
        if tool in tools and not meal_conflicts(title, steps, (n for n,_,_ in needs), restrictions) and all((n,u) in available for n,_,u in needs):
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
    metadata = {}
    scores = {}
    for title, _, needs, _ in pool:
        row = sources.get(title, {})
        key = catalog_key(row) if row.get("source") else legacy_key(title)
        fs = features(row.get("ingredients") or [{"name": n} for n,_,_ in needs], row.get("cuisine"))
        metadata[title] = dict(preference_key=key, preference_features=fs,
                               rating=profile.stars.get(key) if profile else None)
        scores[title] = profile.score(key, fs) if profile else 0
    pool = [m for m in pool if not blocked(profile, metadata[m[0]]["preference_key"], m[0])]
    if stock:
        def covered(meal):
            need = Counter()
            for name, qty, unit in meal[2]:
                if (name,unit) not in quotes:
                    need[name,unit] += qty
            return all(q <= sum(v for _,v in stock[k]) for k,q in need.items())
        pool = [meal for meal in pool if covered(meal)]
    components_by_meal = [components(meal[2]) for meal in pool] if catalog is not None else []
    groups = [main for main,_ in components_by_meal]
    search = catalog is not None and not fixed and len(pool) > 12
    progress = [0]
    def estimate(amounts):
        cost = price_needs(amounts, quotes, cache, True, budget, estimate=True)
        return cost[0] if cost is not None else None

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
            raise NoFeasiblePlan("排除忌口與低星後，可完整計價的不重複菜色不足，請確認廚具、評價與報價")
        combos = (weekly_paths(pool, count, urgent, scores, stock, estimate, budget, week, progress)
                  if search else combinations(range(len(pool)), count))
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
                order.insert((swap_day or len(order))-1, order.pop())
            elif urgent and not search:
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
        affinity = sum(scores[pool[i][0]] for i in combo)
        ordered = order if stock else combo
        if fixed and not stock and swap_day:
            ordered = list(combo)
            ordered.insert(swap_day-1, ordered.pop())
        selected = [groups[i] for i in ordered] if groups else []
        variety = repetition(selected) + (overlap(components_by_meal[i][1] for i in ordered) if groups else 0,)
        rank=(priority,-diversity,penalty,variety,-affinity,protein_variety(selected),-sum(pool[i][0] in sources for i in combo),total,combo)
        if best is None or rank<best[0]:
            best=(rank,purchases,order if stock and not fixed else combo)
    if best is None and minimum is not None:
        raise BudgetShortfall(minimum, progress[0] if search else None)
    if best is None: raise NoFeasiblePlan('目前沒有符合預算、廚具、忌口及完整報價的七餐方案')
    (*_,total,_index),purchases,combo=best
    replacement = pool[combo[-1]][0] if fixed else None
    remaining=Counter(combo)
    days=[]
    while remaining:
        for i in list(remaining):
            title,tool,needs,steps=pool[i]
            days.append(dict(day=len(days)+1,title=title,tool=tool,
                ingredients=[dict(name=n,quantity=float(q),unit=u) for n,q,u in needs],
                steps=[*steps, COOKING_NOTICE]))
            days[-1].update(metadata[title])
            if groups:
                days[-1]["main_group"] = groups[i]
            if title in sources:
                row = sources[title]
                days[-1].update(required_kitchenware=row["tools"], difficulty=row.get("difficulty","medium"),
                                minutes=row.get("minutes"), recipe_id=row["id"],source_url=row["url"],license=row["license"],
                                steps=steps, demo_portions=row["estimated"])
            remaining[i]-=1
            if remaining[i]==0: del remaining[i]
    if fixed:
        days = [next(d for d in days if d["title"] == replacement)]
    return total,days,purchases



def build_legacy_plan(budget, people, tools, restrictions, offers, catalog=(), profile=None):
    """完整報價及家庭限制是硬條件。在可負擔方案中先多樣性、再偏好、最後整包成本。
    保留七道原候選；另外挑至多五道完全有報價、廚具及份量的資料庫食譜。
    """
    profile=profile or PreferenceProfile()
    pool=[]
    quotes=defaultdict(list)
    for offer in offers:
        if offer['availability']!='out_of_stock' and offer['currency']=='TWD':
            quotes[(offer['product_name'],offer['unit'])].append(offer)
    def candidate(title, tool_names, needs, steps, key, fs, difficulty="medium", minutes=None, allergens=()):
        if blocked(profile, key, title): return None
        if not set(tool_names)<=tools or conflict([title,*steps,*[n for n,_,_ in needs]],restrictions) or conflict(allergens,restrictions,{"allergen"}):
            return None
        if not needs or not all((n,u) in quotes for n,_,u in needs): return None
        return dict(title=title,tools=tool_names,needs=needs,steps=steps,preference_key=key,
                    preference_features=fs,difficulty=difficulty,minutes=minutes,score=profile.score(key,fs))
    for title,tool,needs,steps in POOL:
        needs=[*needs,('食用油',10,'毫升'),('鹽',1,'克')]
        row=candidate(title,[tool],[(n,Decimal(q)*people,u) for n,q,u in needs],steps,legacy_key(title),
                      features([{"name":n} for n,_,_ in needs]))
        if row: pool.append(row)
    imported=[]
    for r in catalog:
        # 不把「適量」視為可計價數字；不猜缺失的報價、單位、人份或替代食材。
        base=r.get("servings")
        if not isinstance(base,int) or base<1 or not r.get("required_kitchenware") or not r.get("steps"): continue
        needs=[]
        for i in r["ingredients"]:
            n,u=i["name"],i["unit"]
            if n in ("水","清水","冷開水"): continue
            qty=(Decimal(str(i["quantity"]))*people/base).quantize(Decimal("0.001"))
            if u=="適量" or qty<=0 or qty>999999: break
            needs.append((n,qty,u))
        else:
            allergens=[t.split(":",1)[1] for t in r.get("tags",[]) if t.startswith("過敏原:")]
            allergens += [v for a in allergens for v in ALLERGEN_CATEGORIES.get(a,())]
            row=candidate(r["title"],r["required_kitchenware"],needs,r["steps"],
                catalog_key({"source":r["catalog_source"],"external_id":r["external_id"]}),
                features(r["ingredients"],r.get("cuisine_tag")),r["difficulty"],r.get("minutes"),allergens)
            if row:
                # 單餐整包成本已超出整週預算者不入選。
                amounts=Counter()
                for n,q,u in needs: amounts[n,u]+=q
                cost=sum(select_quotes(quotes[n,u],n,q,u)[0]["total"] for (n,u),q in amounts.items())
                if cost<=budget: imported.append((row,cost))
    imported.sort(key=lambda x:(-x[0]["score"],x[1],x[0]["preference_key"]))
    pool.extend(r for r,_ in imported[:5])
    best=None
    cache={}
    for combo in combinations_with_replacement(range(len(pool)),7):
        diversity=len(set(combo))
        if best and diversity < -best[0][0]: continue
        preference=sum(pool[i]["score"] for i in combo)
        if best and diversity == -best[0][0] and preference < -best[0][1]: continue
        amounts=Counter()
        for i in combo:
            for name,q,unit in pool[i]["needs"]:
                amounts[(name,unit)]+=q
        purchases=[]
        total=Decimal(0)
        for (name,unit),qty in sorted(amounts.items()):
            key=(name,unit,qty)
            if qty>999999: break
            if key not in cache:
                cache[key]=select_quotes(quotes[(name,unit)],name,qty,unit)[0]
            quote=cache[key]
            total+=quote['total']
            if total>budget: break
            purchases.append(dict(name=name,quantity=float(qty),unit=unit,offer=quote['offer'],packs=quote['packs'],total=float(quote['total'])))
        else:
            rank=(-diversity,-preference,total,combo)
            if best is None or rank<best[0]:
                best=(rank,purchases)
    if best is None: raise NoFeasiblePlan('目前沒有符合預算、廚具、忌口及完整報價的七餐方案')
    (_,_,total,combo),purchases=best
    remaining=Counter(combo)
    days=[]
    while remaining:
        for i in sorted(remaining,key=lambda i:(-pool[i]["score"],i)):
            r=pool[i]
            days.append(dict(day=len(days)+1,title=r["title"],tool="、".join(r["tools"]),required_kitchenware=r["tools"],
                difficulty=r["difficulty"],minutes=r["minutes"],preference_key=r["preference_key"],
                preference_features=r["preference_features"],ingredients=[dict(name=n,quantity=float(q),unit=u) for n,q,u in r["needs"]],
                steps=[*r["steps"],'食材與調味料須人工核對過敏原，肉品及蛋務必煮熟。']))
            remaining[i]-=1
            if remaining[i]==0: del remaining[i]
    return total,days,purchases
