"""原版七餐候選與最佳化規則。完整採買、不扣庫存、不調整每人份量。"""
from collections import Counter,defaultdict
from decimal import Decimal
from itertools import combinations_with_replacement
from .recipe_rules import conflict
from .shopping_rules import select_quotes

class NoFeasiblePlan(ValueError): pass

class BudgetShortfall(NoFeasiblePlan):
    def __init__(self, minimum):
        self.minimum = minimum
        super().__init__(f"預算不足，最低需 NT${minimum:,.2f}")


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

def build_plan(budget, people, tools, restrictions, offers, *, urgent=(), count=7, fixed=(), skip=None):
    """枚舉七餐組合，先最大化種類數，再最小化總整包成本。"""
    pool=[]
    quotes=defaultdict(list)
    for offer in offers:
        if offer['availability']!='out_of_stock' and offer['currency']=='TWD':
            quotes[(offer['product_name'],offer['unit'])].append(offer)
    for title,tool,needs,steps in POOL:
        needs=[*needs,('食用油',10,'毫升'),('鹽',1,'克')]
        if tool in tools and not conflict([title,*steps,*[n for n,_,_ in needs]],restrictions) and all((n,u) in quotes for n,_,u in needs):
            pool.append((title,tool,needs,steps))
    minimum=None
    best=None
    cache={}
    if fixed:
        # Lock six dinners by title and reprice their combined packages with each alternative.
        titles = [meal[0] for meal in pool]
        if any(name not in titles for name in fixed):
            raise NoFeasiblePlan("原菜單條件已變更，請重新排週")
        locked = tuple(titles.index(name) for name in fixed)
        combos = (locked+(i,) for i, name in enumerate(titles) if name != skip)
    else:
        combos = combinations_with_replacement(range(len(pool)),count)
    for combo in combos:
        diversity=len(set(combo))
        if not urgent and best and diversity < -best[0][1]: continue
        amounts=Counter()
        for i in combo:
            for name,q,unit in pool[i][2]:
                amounts[(name,unit)]+=q*people
        purchases=[]
        total=Decimal(0)
        for (name,unit),qty in sorted(amounts.items()):
            key=(name,unit,qty)
            if key not in cache:
                cache[key]=select_quotes(quotes[(name,unit)],name,qty,unit)[0]
            quote=cache[key]
            total+=quote['total']
            if total>budget and minimum is not None and total>=minimum: break
            purchases.append(dict(name=name,quantity=qty,unit=unit,offer=quote['offer'],packs=quote['packs'],total=float(quote['total'])))
        else:
            minimum = total if minimum is None else min(minimum,total)
            if total > budget:
                continue
            used = {name for name, _ in amounts}
            priority = tuple(name not in used for name in urgent)
            rank=(priority,-diversity,total,combo)
            if best is None or rank<best[0]:
                best=(rank,purchases)
    if best is None and minimum is not None:
        raise BudgetShortfall(minimum)
    if best is None: raise NoFeasiblePlan('目前沒有符合預算、廚具、忌口及完整報價的七餐方案')
    (_,_,total,combo),purchases=best
    replacement = pool[combo[-1]][0] if fixed else None
    remaining=Counter(combo)
    days=[]
    while remaining:
        for i in sorted(remaining):
            title,tool,needs,steps=pool[i]
            days.append(dict(day=len(days)+1,title=title,tool=tool,
                ingredients=[dict(name=n,quantity=q*people,unit=u) for n,q,u in needs],
                steps=[*steps,'使用食用油與鹽適量調味；食材與調味料須人工核對過敏原，肉品及蛋務必煮熟。']))
            remaining[i]-=1
            if remaining[i]==0: del remaining[i]
    if fixed:
        days = [next(d for d in days if d["title"] == replacement)]
    return total,days,purchases

