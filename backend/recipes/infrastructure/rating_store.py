"""會員評價持久化。呼叫者必須在 authorized() 的交易與會員鎖內。"""
from ..domain.rating import rate
from .repositories import SqlRatingRepository, SqlRecipeRepository
from ..domain.taste import PreferenceProfile


def profile_for(s, uid):
    return PreferenceProfile(SqlRatingRepository(s).rows(uid))


def key_for(row):
    return row.key


def rating_for(s, uid, key):
    return SqlRatingRepository(s).get(uid, key)


def save_rating(s, row, stars, ingredients):
    """Rate a SavedRecipe. Old snapshots get their preference key and features filed first."""
    if row.ensure_preference():
        SqlRecipeRepository(s).save_preference(row)
    rating = rate(SqlRatingRepository(s), row.owner_id, row.key, row.id, stars, row.preference_features)
    return {"preference_key": row.key, "rating": stars, "recipe_id": rating.recipe_id}
