"""原版七餐候選與最佳化規則。完整採買、不扣庫存、不調整每人份量。"""
from collections import Counter,defaultdict
from decimal import Decimal
from itertools import combinations_with_replacement
from .recipe_rules import conflict
from .preferences import PreferenceProfile, catalog_key, legacy_key, features
from .master_lists import ALLERGEN_CATEGORIES
from .shopping_rules import select_quotes

class NoFeasiblePlan(ValueError): pass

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

def build_plan(budget, people, tools, restrictions, offers, catalog=(), profile=None):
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
