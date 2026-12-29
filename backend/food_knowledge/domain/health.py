"""少油少鹽判定：依 recipe_catalog 每筆的調味料份量與作法，可解釋的經驗規則。

這不是醫學或營養標準，只是讓「少油少鹽」勾選在食譜資料庫模式下有作用的粗略篩選。
份量換算與門檻都是約略值，取整並偏保守；結果附理由，方便人工檢查規則是否合理。
"""
import re
from .synonyms import norm

# 每人份門檻。取「一天常見建議量的約三分之一（一餐）」的量級，再取整：
# 油：一天約 4～6 茶匙 → 一餐約 2 茶匙 ≈ 10 毫升。
# 鹽：一天約 6 克鹽 → 一餐約 2 克。
OIL_ML_PER_SERVING=10
SALT_G_PER_SERVING=2

# 份量是「適量」「少許」等沒有數字的單位時，以一般家庭一道菜（整道，不是每人）的常見用量估算：
# 油 1 大匙、鹽半茶匙（約 3 克；家常菜「鹽適量」通常少於 1 茶匙）、醬料 1 大匙。
# 這是經驗估計，不是醫學或營養標準。
UNSPECIFIED={"oil":15,"salt":3,"sauce":15}

# 單位換算成毫升或克（1 毫升約當 1 克）。「匙」「勺」沒寫大小時當作大匙（估多）。
UNIT={"克":1,"g":1,"公克":1,"毫升":1,"ml":1,"cc":1,"湯匙":15,"大匙":15,"匙":15,"勺":15,"大勺":15,
      "茶匙":5,"小匙":5,"小勺":5,"滴":0.05,"杯":240,"碗":250}

# 油脂換算成「油」的比例（約略脂肪含量，取整）：植物油、豬油 1；奶油（butter）約 0.8；
# 鮮奶油約 0.35；奶油乳酪約 0.33。
OILS={**{n:1.0 for n in ("食用油","油","沙拉油","橄欖油","香油","麻油","黑麻油","豬油","花生油","蔥油",
                         "葵花油","植物油","調和油","蔬菜油")},
      "奶油":0.8,"無鹽奶油":0.8,"鮮奶油":0.35,"動物性鮮奶油":0.35,"奶油乳酪":0.33}
# 外部（TheMealDB）翻不到中文的英文名稱（已小寫）。油脂：Rapeseed Oil、Ghee、Goose Fat…比例 1；
# 奶油、人造奶油比例 0.8（同 OILS 的奶油）；butter beans 是豆子不算。
ENGLISH_FAT=((re.compile(r"\b(?:butter(?! beans?\b)|margarine)\b"),0.8),
             (re.compile(r"\b(?:oil|lard|ghee|dripping|suet|(?:goose|duck|bacon|beef) fat)\b"),1.0))
# 鹽：Sea Salt、Kosher Salt…（salted 不算）；高湯塊沒有可用份量時以鹽的 3 克估算。醬料比例同 SAUCES 的醬油類。
ENGLISH_SALT=((re.compile(r"\bsalt\b|\bstock cubes?\b|\bbouillon\b"),"salt",1.0),
              (re.compile(r"\b(?:soy|oyster|fish) sauce\b"),"sauce",0.15))

def english(name,rules):
    return next((rule[1:] for rule in rules if rule[0].search(name)),None)
SALT={"鹽","食鹽"}
# 醬料的含鹽比例（每毫升或每克約含幾克鹽），取整：醬油類約 15%，甜辣類醬料約 5%。
SAUCES={**{n:0.15 for n in ("醬油","生抽","老抽","醬油膏","柴魚醬油","鰹魚醬油","蒸魚豉油","蠔油","豆瓣醬",
                            "味噌","豆豉","魚露")},
        **{n:0.05 for n in ("沙茶醬","甜麵醬","辣椒醬","韓式辣椒醬","辣醬","番茄醬")}}

# 作法：catalog 的「料理方式:炸」標籤，或步驟提到炸（排除「炸醬」）、大量用油。
FRIED_TAG="料理方式:炸"
FRIED_STEP=re.compile(r"炸(?!醬)|多點油|大量(?:的)?油|半鍋油|寬油")

def amount(item,kind):
    """整道菜的用量（毫升或克）；沒有可用數字時用 UNSPECIFIED 估算。"""
    factor=UNIT.get(norm(str(item.get("unit",""))))
    qty=item.get("quantity")
    if factor is None or type(qty) not in (int,float) or qty<=0: return UNSPECIFIED[kind]
    return qty*factor

def assess(row):
    """回傳 {'low':bool,'fried':bool,'oil_ml':每人份油,'salt_g':每人份鹽,'reasons':[...]}。"""
    servings=max(1,int(row.get("servings") or 2))
    oil=salt=0.0
    for item in row.get("ingredients") or []:
        name=norm(str(item.get("name","")))
        if name in OILS: oil+=amount(item,"oil")*OILS[name]
        elif (fat:=english(name,ENGLISH_FAT)): oil+=amount(item,"oil")*fat[0]
        elif (salty:=english(name,ENGLISH_SALT)): salt+=amount(item,salty[0])*salty[1]
        elif name in SALT: salt+=amount(item,"salt")
        elif name in SAUCES: salt+=amount(item,"sauce")*SAUCES[name]
    fried=FRIED_TAG in (row.get("tags") or []) or any(FRIED_STEP.search(str(s)) for s in row.get("steps") or [])
    oil,salt=round(oil/servings,1),round(salt/servings,1)
    reasons=[]
    if fried: reasons.append("有油炸或大量用油的步驟")
    if oil>OIL_ML_PER_SERVING: reasons.append(f"每人份油約 {oil:g} 毫升，超過 {OIL_ML_PER_SERVING}")
    if salt>SALT_G_PER_SERVING: reasons.append(f"每人份鹽約 {salt:g} 克，超過 {SALT_G_PER_SERVING}")
    return {"low":not reasons,"fried":fried,"oil_ml":oil,"salt_g":salt,"reasons":reasons}

def is_low_oil_low_salt(row):
    return assess(row)["low"]
