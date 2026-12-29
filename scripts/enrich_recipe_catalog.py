"""為匯入但缺少結構化內文的食譜補上練習用食材。

這不是冒充來源內容：資料會加上「練習用推定食材」標籤，讓推薦排序先能
使用重疊食材運作，日後可逐筆用來源頁面校對。
"""
import re, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend.kernel.db import transaction
from backend.models import RecipeCatalog
from sqlalchemy import select

TEMPLATES = [
    (r"雞|鶏|親子|咖哩雞", ["雞肉", "雞蛋", "洋蔥", "蒜頭", "薑", "醬油"]),
    (r"牛|肉醬|牛排", ["牛肉", "洋蔥", "番茄", "蒜頭", "黑胡椒"]),
    (r"豬|叉燒|肉燥|排骨", ["豬肉", "洋蔥", "蒜頭", "薑", "醬油"]),
    (r"魚|蝦|蝦仁|海鮮|蚵|蛤", ["魚肉", "薑", "蔥", "蒜頭", "醬油"]),
    (r"豆腐", ["豆腐", "雞蛋", "蔥", "蒜頭", "醬油"]),
    (r"蛋|蛋餅", ["雞蛋", "蔥", "洋蔥", "番茄"]),
    (r"飯|炒飯|粥", ["白飯", "雞蛋", "胡蘿蔔", "青蔥", "醬油"]),
    (r"麵|麵包|餃|粉", ["麵條", "雞蛋", "青菜", "蒜頭", "醬油"]),
    (r"菜|白菜|高麗|沙拉", ["高麗菜", "胡蘿蔔", "蒜頭", "橄欖油", "鹽"]),
]

def main():
    with transaction() as s:
        rows=list(s.scalars(select(RecipeCatalog)))
        changed=0
        for row in rows:
            if len(row.ingredients)>1 and "待人工校對" not in row.tags: continue
            ingredients=None
            for pattern, names in TEMPLATES:
                if re.search(pattern, row.title):
                    ingredients=names; break
            if ingredients is None:
                ingredients=["洋蔥", "雞蛋", "蒜頭", "青蔥", "醬油"]
            row.ingredients=[{"name":name,"quantity":1,"unit":"份"} for name in ingredients]
            row.tags=sorted(set((row.tags or [])+["練習用推定食材"]))
            if not row.steps or len(row.steps)==1:
                row.steps=["備妥食材並清洗切配。","以適合的鍋具加熱，依口味加入調味料。","確認熟度後即可盛盤。"]
            changed+=1
        print(f"已補上練習資料：{changed} 筆")

if __name__ == "__main__": main()
