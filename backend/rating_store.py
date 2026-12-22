"""會員評價持久化。呼叫者必須在 authorized() 的交易與會員鎖內。"""
from sqlalchemy import select, func
from .models import RecipeRating
from .preferences import PreferenceProfile, snapshot_key, features


def profile_for(s, uid):
    rows = s.execute(select(RecipeRating.preference_key, RecipeRating.stars, RecipeRating.features).where(RecipeRating.user_id == uid))
    return PreferenceProfile(rows)


def key_for(row):
    return row.preference_key or snapshot_key(row.id)


def rating_for(s, uid, key):
    return s.get(RecipeRating, (uid, key))


def save_rating(s, row, stars, ingredients):
    key = key_for(row)
    if row.preference_key is None:
        row.preference_key = key
    if row.preference_features is None:
        row.preference_features = features(ingredients)
    rating = rating_for(s, row.user_id, key)
    if rating is None:
        rating = RecipeRating(user_id=row.user_id, preference_key=key, recipe_id=row.id,
                              stars=stars, features=row.preference_features)
        s.add(rating)
    else:
        rating.stars = stars
        rating.updated_at = func.now()
        # 保留首次評價的料理快照，避免日記產生重複列。
    s.flush()
    return {"preference_key": key, "rating": stars, "recipe_id": rating.recipe_id}
