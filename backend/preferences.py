"""會員食譜偏好：穩定識別碼、食材/菜系特徵與可解釋分數。不依賴 LLM。"""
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
