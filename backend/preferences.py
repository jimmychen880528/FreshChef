"""「套用偏好」（B-M4-3）：喜歡的菜系與 4–5 星排前面、1–2 星不出現；開關沒開就完全不套用。

評分與菜系的資料不屬於 M4：星等由 M5（B-M5-1／B-M5-5 get_preference_summary）、喜歡的菜系由 M1（B-M1-2 get_cuisines）提供。
這裡只定義 M4 需要的介面 PreferenceReader。那兩張票合併前，正式環境用 NoPreferences（沒有資料，開關打開也不改變結果，
畫面會說明「還沒有評分或口味資料」）。接上時新增一個實作，並改 get_preference_reader() 一行，其他程式不用動。

忌口永遠優先：偏好只在忌口檢查之後排序與排除，5 星的菜含忌口一樣不會出現。
"""
from dataclasses import dataclass,field
from typing import Protocol
from sqlalchemy.orm import Session
from .synonyms import norm

HIDDEN_MAX=2   # 1–2 星不出現
LIKED_MIN=4    # 4–5 星排前面

def dish_key(title:str)->str:
    """一道菜的識別：正規化後的菜名（B-M5-1 是對「一道菜」評分，不是對某一次推薦）。"""
    return norm(title)

@dataclass(frozen=True)
class Preferences:
    cuisines:frozenset[str]=frozenset()             # 喜歡的菜系（master_lists.CUISINES 的寫法）
    stars:dict[str,int]=field(default_factory=dict)   # dish_key(菜名) → 1～5 星

    @property
    def empty(self)->bool: return not self.cuisines and not self.stars

    def star(self,recipe)->int|None: return self.stars.get(dish_key(recipe["title"]))

    def hidden(self,recipe)->bool:
        n=self.star(recipe)
        return n is not None and n<=HIDDEN_MAX

    def rank(self,recipe)->tuple:
        """排序鍵，小的在前：5 星 → 4 星 → 喜歡的菜系 → 其他。"""
        n=self.star(recipe) or 0
        return (-(n if n>=LIKED_MIN else 0),recipe.get("cuisine") not in self.cuisines)

    def reason(self,recipe)->str:
        n=self.star(recipe) or 0
        parts=[f"你給過 {n} 星"] if n>=LIKED_MIN else []
        if recipe.get("cuisine") in self.cuisines: parts.append(f"你喜歡的菜系：{recipe['cuisine']}")
        return "、".join(parts)

class PreferenceReader(Protocol):
    def load(self,session:Session,user_id:int)->Preferences:
        """讀這位使用者的偏好；沒有資料時回空的 Preferences()，不回 None。"""
        ...

class NoPreferences:
    """M5／M1 的資料還沒接上時使用。"""
    def load(self,session,user_id): return Preferences()

def get_preference_reader()->PreferenceReader:
    """FastAPI Depends 用的工廠。M5 的 provides.py 合併後，在這裡換成讀它的實作。"""
    return NoPreferences()
