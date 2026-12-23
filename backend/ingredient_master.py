"""團隊食材主檔 200 樣（W2）的正式名稱。名單放在 backend/data/ingredient_names_200.json，增修只改那個檔。

用途：檢查食譜的主要食材是否都在主檔（scripts/import_recipe_library.py）、從對話裡認出食材名稱（recipe_chat）。
資料庫的品種表（D-1，backend/seed/ingredients.csv）由資料庫負責人載入；這裡只讀名稱，不寫資料庫。
"""
import json
from functools import lru_cache
from pathlib import Path

PATH=Path(__file__).resolve().parent/"data"/"ingredient_names_200.json"

@lru_cache(maxsize=1)
def categories()->dict[str,tuple[str,...]]:
    """類別（蔬菜、肉類、海鮮、豆）→ 正式名稱。"""
    data=json.loads(PATH.read_text(encoding="utf-8"))["categories"]
    return {k:tuple(v) for k,v in data.items()}

@lru_cache(maxsize=1)
def names()->frozenset[str]:
    return frozenset(n for group in categories().values() for n in group)
