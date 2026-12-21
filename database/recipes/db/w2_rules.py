# -*- coding: utf-8 -*-
"""W2 規則（Zoe 12/20 的 W2 工作清單 B-M4-1）：
主要食材要全部在 200 樣主檔（master_200.txt）內；調味料、辛香料、蛋不算主要食材。
這裡列出現有食材名稱怎麼對到主檔，和哪些名稱算調味料／主食。由 build_sql.py 使用。"""
import os
HERE = os.path.dirname(os.path.abspath(__file__))
LIST200 = open(os.path.join(HERE, "master_200.txt"), encoding="utf-8").read().split()
assert len(LIST200) == 200
CAT = {}
for i, n in enumerate(LIST200):
    CAT[n] = "蔬菜" if i < 100 else "肉類" if i < 145 else "海鮮" if i < 185 else "豆"
# 現有食材名 → 主檔名稱（名稱寫法不同但同一樣東西）
MAP = {'豆苗':'豆苗','珠蔥':'珠蔥','番茄':'牛番茄','豆芽菜':'綠豆芽','五花肉':'豬五花','紅甜椒':'甜椒','黃甜椒':'甜椒',
 '木耳':'黑木耳','木耳絲':'黑木耳','帶皮芋頭':'芋頭','豌豆仁':'青豆仁','冷凍青豆':'青豆仁',
 '玉米粒':'玉米','甜玉米':'玉米','鱸魚片':'鱸魚','梅乾菜':'梅干菜','芥藍菜':'芥蘭菜',
 '荷蘭豆':'豌豆莢','大腸':'豬大腸','台式香腸':'香腸','長豇豆':'長豆','客家酸菜':'酸菜',
 '無頭鴨':'鴨肉','桶筍':'麻竹筍','炸豆皮':'豆皮','蒜苗或青蔥':'蒜苗','韭菜或青蔥':'韭菜',
 '豆腐':'板豆腐'}
# 名稱太籠統、要改成主檔裡的某個部位才算（算「可改名後符合」）
VAGUE = {'雞肉':'雞胸肉/雞腿等','豬肉':'豬肉片/豬肉絲等','牛肉':'牛肉片等','中卷':'透抽',
 '魷魚':'魷魚','乾魷魚':'魷魚','魷魚乾':'魷魚','熱燻鮭魚':'鮭魚','萵苣':'A菜/美生菜等','筍乾':'竹筍(乾)','筍絲':'竹筍(乾)'}
# 調味料、辛香料、蛋、液體、粉類：規則上不算主要食材
EXCL = set('''薑黃 鮮味露 清酒 豬油 吐司 胡椒鹽 米穀粉 糙米粉 鳳梨汁 薑汁 椒鹽粉 義大利香料 蒜片 鹹蛋黃 酥炸粉 咖哩塊 咖哩粉 香鬆 醋精 素蠔油 苦茶油 可可粉 柴魚片 味精 豆豉 鐵觀音茶 碧螺春 龍壽茶 荔枝啤酒 韓式泡菜 味噌 芝麻醬 鮮美露 辣油 油蔥酥 起司絲 鮮奶油 辣椒絲 蔥絲 檸檬汁 花椒粒 茶葉 黃耆 紅棗 可可茶包 高粱酒 奶油 黑糖 砂糖 二砂糖 味精 當歸 川芎 熟地 甘草 肉桂 黨蔘 當歸湯 烤肉醬 泰國辣椒 薑黃粉 白胡椒粉 滷包 玉米粉 柴魚醬油 薑泥 山葵 當歸葉 白芝麻 冰糖 細砂糖 麻油 橄欖油 紅辣椒 青辣椒 蒜末 薑絲 蔥花 雞蛋 鹹鴨蛋 皮蛋 薑粉 椰奶 椰漿 花椒 蜂蜜 清酒 乾辣椒 乾辣椒段 不甜雪莉酒 伍斯特醬 南薑 卡宴辣椒粉 奶油 無鹽奶油 奶油或沙拉油
枸杞 檸檬汁 萊姆汁 泡打粉 泰國檸檬葉 檸檬葉 泰式甜辣醬 泰式紅咖哩醬 泰式綠咖哩醬 帕能咖哩醬 瑪莎曼咖哩醬 番茄糊 番茄泥 羅勒 羅勒葉 薄荷 紫蘇葉
肉桂棒 辣椒片 鴨醬 海鮮醬 鮮奶油 牛奶 月桂葉 白醋或檸檬汁 白醋或米醋 素蠔油或醬油 紹興酒 羅望子醬 肉荳蔻粉 芫荽籽粉 孜然粉 葛拉姆馬薩拉 蒜粉 蘇打粉
蘋果醋 墨西哥辣椒 調味米醋 豆鼓 辣味露 丁香 辣椒粉 速發酵母 酥炸粉 醃漬物湯汁 醋精 金桔醬 吉士粉 南薑醬 韓式辣椒醬 香菜籽 高湯或水 梅子醬 樹子醬 桔醬 柳橙皮屑
洋蔥鹽 鮮味露 泰式辣椒醬 麵粉水 椰糖 地瓜葉水 在來米粉 麵包粉 黃金麵包粉 白麵包預拌粉 起司絲 檸檬 柳橙汁 鳳梨汁 金桔 紅棗乾 鹹冬瓜醬'''.split())
# 主食類（米、麵、皮）：主檔沒有，規則沒說算不算
STAPLE = set('湯圓 白米 白飯 米線 河粉 麵條 冬粉 米粉 細米粉 寬版河粉 米粉／河粉 烏龍麵 天使麵 油麵 春捲皮 餛飩皮 水餃皮 越南米紙 吐司 哈斯麵包 炸春捲'.split())

CUISINE = {"台式": "台式", "客家": "台式", "中式": "台式", "日式": "日式", "泰式": "東南亞", "越式": "東南亞",
           "義式": "義式", "西式": "西式", "韓式": "韓式", "東南亞": "東南亞"}
COOKWARE = ["炒鍋", "平底鍋", "湯鍋", "電鍋", "烤箱", "氣炸鍋", "微波爐", "蒸籠"]
import re as _re
def infer_cookware(steps):
    """依步驟文字判斷要用的廚具（只用固定 8 項）。是推測，不是來源寫的。"""
    t = "".join(steps); out = []
    def add(x):
        if x not in out: out.append(x)
    if "氣炸" in t: add("氣炸鍋")
    if "微波" in t: add("微波爐")
    if _re.search("烤箱|預熱|烤盤|烘烤|焗烤", t): add("烤箱")
    if "電鍋" in t: add("電鍋")
    elif "蒸籠" in t: add("蒸籠")
    elif "蒸" in t: add("電鍋")
    if _re.search("平底鍋|煎", t): add("平底鍋")
    if _re.search("炒|爆香|熱鍋|熱油|油鍋|炸|下鍋|起油鍋", t): add("炒鍋")
    if _re.search("煮|燉|滾|川燙|汆燙|燙熟|湯|熬", t): add("湯鍋")
    return out
def classify(names_pantry):
    """names_pantry: [(標準化食材名, is_pantry)] → (status, 主檔食材, 要改名的, 主食, 不在主檔的)"""
    inn, vague, out, staple = set(), set(), set(), set()
    for item in names_pantry:
        ing, pantry = item[0], item[1]
        raw = item[2] if len(item) > 2 else ing
        if pantry or ing in EXCL or raw in EXCL: continue
        if raw in LIST200: inn.add(raw); continue
        if ing in LIST200: inn.add(ing)
        elif ing in MAP: inn.add(MAP[ing])
        elif ing in VAGUE: vague.add(ing)
        elif ing in STAPLE: staple.add(ing)
        else: out.add(ing)
    if out: st = "不符合"
    elif not (inn or vague): st = "沒有主檔食材"
    elif vague: st = "改名後符合"
    else: st = "符合"
    return st, sorted(inn), sorted(vague), sorted(staple), sorted(out)
