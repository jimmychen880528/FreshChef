"""食物名稱：團隊食材主檔 200 樣（W2）的正式名稱、大類展開（FOOD_CLASSES）與對話可辨識的名稱（food_names）。名單放在 backend/data/ingredient_names_200.json，增修只改那個檔。

用途：檢查食譜的主要食材是否都在主檔（scripts/import_recipe_library.py）、從對話裡認出食材名稱（recipe_chat）。
資料庫的品種表（D-1，backend/seed/ingredients.csv）由資料庫負責人載入；這裡只讀名稱，不寫資料庫。
"""
import json
import unicodedata
from functools import lru_cache
from ...kernel.paths import DATA_DIR
from .matching import WHOLE_NAMES
from .synonyms import SYNONYMS

PATH=DATA_DIR/"ingredient_names_200.json"

@lru_cache(maxsize=1)
def categories()->dict[str,tuple[str,...]]:
    """類別（蔬菜、肉類、海鮮、豆）→ 正式名稱。"""
    data=json.loads(PATH.read_text(encoding="utf-8"))["categories"]
    return {k:tuple(v) for k,v in data.items()}

@lru_cache(maxsize=1)
def names()->frozenset[str]:
    return frozenset(n for group in categories().values() for n in group)


def normalize_food_name(name):
    return unicodedata.normalize("NFKC", name or "").strip()


# 使用者會用一個大類的說法：展開成食材主檔裡的名稱。
_LEAFY=22   # 主檔「蔬菜」的前 22 樣是葉菜
FOOD_CLASSES={"海鮮":categories()["海鮮"],"蔬菜":categories()["蔬菜"],
              "青菜":categories()["蔬菜"][:_LEAFY],"菇類":("香菇","乾香菇","鴻喜菇","金針菇","杏鮑菇","秀珍菇","蘑菇","草菇","鮑魚菇"),
              "豆製品":categories()["豆"],"肉":categories()["肉類"]}


@lru_cache(maxsize=1)
def food_names():
    """認得的食材名稱（食材主檔 200 樣＋同義詞），長的在前，兩個字以上。"""
    found={*names(),*WHOLE_NAMES,*SYNONYMS,*(a for v in SYNONYMS.values() for a in v),*FOOD_CLASSES,"雞肉","豬肉","牛肉","羊肉"}
    return sorted((n for n in found if len(n)>=2),key=lambda n:(-len(n),n))
