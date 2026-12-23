"""M4 偏好開關與 M5 會員星等記憶；忌口與過敏篩選永遠優先。"""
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

    def decorate(self,recipe): return recipe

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
    """無偏好資料的替身，可供離線測試。"""
    def load(self,session,user_id): return Preferences()


import hashlib
import json
from collections import defaultdict
from .synonyms import canonical
from .recipe_rules import is_staple


def identity(namespace, *values):
    return hashlib.sha256(json.dumps([namespace, *values], ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()


def catalog_key(row):
    return identity("catalog", row["source"], row["external_id"])


def legacy_key(title):
    return identity("weekly-legacy", title)


def snapshot_key(recipe_id):
    return identity("legacy-snapshot", recipe_id)


def features(ingredients, cuisine=None):
    names = sorted({canonical(i["name"]) for i in ingredients if not is_staple(canonical(i["name"]))})
    return ["food:" + n for n in names] + (["cuisine:" + cuisine] if cuisine and cuisine not in ("其他", "未分類") else [])


class PreferenceProfile:
    """評價最新值取代舊值；1、2 星降權，3 星中性，4、5 星加權。
    未評價食譜從相關食材及菜系學習，單次評價的相關分數有縮減。
    """
    def __init__(self, ratings=()):
        self.stars = {}
        votes = defaultdict(list)
        for key, stars, fs in ratings:
            self.stars[key] = stars
            for f in set(fs or []):
                votes[f].append(stars - 3)
        self.affinity = {f: sum(v) / (len(v) + 1) for f, v in votes.items()}

    def score(self, key, fs):
        if key in self.stars:
            return 4 * (self.stars[key] - 3)
        food = [self.affinity[f] for f in set(fs or []) if f.startswith("food:") and f in self.affinity]
        cuisine = [self.affinity[f] for f in set(fs or []) if f.startswith("cuisine:") and f in self.affinity]
        return round((sum(food) / len(food) if food else 0) * 2 + (sum(cuisine) / len(cuisine) if cuisine else 0), 4)


def annotate(recipe, profile):
    key = recipe.get("preference_key")
    return {**recipe, "rating": profile.stars.get(key), "preference_score": profile.score(key, recipe.get("preference_features"))}


class RatingPreferences(Preferences):
    """以來源與食譜 ID 辨認評價；未評價菜使用相關食材及菜系分數。"""
    def __init__(self,profile):
        super().__init__(frozenset(f[8:] for f,v in profile.affinity.items()
                                   if f.startswith("cuisine:") and v>0),profile.stars)
        object.__setattr__(self,"profile",profile)

    def star(self,recipe):
        return self.profile.stars.get(recipe.get("preference_key"))

    def decorate(self,recipe):
        return annotate(recipe,self.profile)

    def rank(self,recipe):
        n=self.star(recipe) or 0
        if self.empty: return ()
        return (-(n if n>=LIKED_MIN else 0),-self.profile.score(recipe.get("preference_key"),recipe.get("preference_features")),
                recipe.get("cuisine") not in self.cuisines)

    def reason(self,recipe):
        if recipe.get("cuisine") in self.cuisines:
            return f"你喜歡的菜系：{recipe['cuisine']}"
        if self.star(recipe) is None and self.profile.score(recipe.get("preference_key"),recipe.get("preference_features"))>0:
            return "符合你過去喜歡的食材或菜系"
        return ""


class StoredPreferences:
    def load(self,session,user_id):
        from .rating_store import profile_for
        return RatingPreferences(profile_for(session,user_id))


def get_preference_reader()->PreferenceReader:
    return StoredPreferences()
