"""由菜名、食材與步驟文字推出「過敏原:<11 類>」標記；給網路食譜與食譜庫匯入共用，不靠人工或 AI 標。

比對的詞＝固定清單 v2 §3.1 的品種＋補充品項（allergen_supplement，待 M1 確認）＋下面幾個食譜常見寫法。
依清單 §3.2，調味料不比對（醬油的大豆與小麥、蠔油、魚露、香油都不會標）。
"""
from .allergen_supplement import CATEGORY_EXTRA
from .master_lists import ALLERGEN_CATEGORIES,ALLERGEN_TAG_PREFIX

WORDS={"甲殼類":("蝦","蟹"),"牛奶羊奶":("奶","起司","乳酪"),"蛋":("蛋",),"堅果類":("堅果",),"大豆":("豆腐","豆漿"),
       "含麩質穀物":("麵","吐司","餃子皮"),"亞硫酸鹽類":("金針乾",)}
# 含有關鍵字、但不是那一類的詞（調味料或別的食物）：先拿掉再比對。
NOT_THIS=("蛋白質","豆腐乳","椰奶","蝦醬","蟹醬","甜麵醬","裹面","花生油","芝麻油","芝麻醬油","奶白","魚香","麵豉")

def allergen_tags(texts):
    joined="\n".join(texts)
    for word in NOT_THIS: joined=joined.replace(word,"")
    return [ALLERGEN_TAG_PREFIX+c for c,species in ALLERGEN_CATEGORIES.items()
            if any(w in joined for w in (*species,*CATEGORY_EXTRA.get(c,()),*WORDS.get(c,())))]
