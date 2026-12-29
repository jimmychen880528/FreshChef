"""SQLAlchemy adapters for the recipes domain ports."""

from sqlalchemy import func, select

from ..domain.cooking import CookingRecord
from ..domain.rating import RecipeRating
from ..domain.recipe import CatalogEntry, IngredientLine, SavedRecipe
from .models import (
    CookingHistory,
    Recipe,
    RecipeCatalog,
    RecipeIngredient,
    RecipeKitchenware,
    RecipeRating as RatingRow,
    RecipeStep,
    Recommendation,
)


class SqlRatingRepository:
    def __init__(self, session):
        self.session = session

    def get(self, owner_id, preference_key):
        row = self.session.get(RatingRow, (owner_id, preference_key))
        return None if row is None else RecipeRating(owner_id, preference_key, row.recipe_id, row.stars, row.features)

    def add(self, rating):
        self.session.add(
            RatingRow(
                user_id=rating.owner_id,
                preference_key=rating.preference_key,
                recipe_id=rating.recipe_id,
                stars=rating.stars,
                features=rating.features,
            )
        )
        self.session.flush()

    def save(self, rating):
        row = self.session.get(RatingRow, (rating.owner_id, rating.preference_key))
        row.stars = rating.stars
        row.updated_at = func.now()
        self.session.flush()
        rating.changed = False

    def latest_first(self, owner_id):
        rows = self.session.scalars(
            select(RatingRow)
            .where(RatingRow.user_id == owner_id)
            .order_by(RatingRow.updated_at.desc(), RatingRow.preference_key)
        )
        return [RecipeRating(r.user_id, r.preference_key, r.recipe_id, r.stars, r.features) for r in rows]

    def titled(self, owner_id):
        """[(preference_key, stars, features, recipe title)] for every recipe the member rated."""
        return self.session.execute(
            select(RatingRow.preference_key, RatingRow.stars, RatingRow.features, Recipe.title)
            .join(Recipe, Recipe.id == RatingRow.recipe_id)
            .where(RatingRow.user_id == owner_id, Recipe.user_id == owner_id)
        ).all()

    def rows(self, owner_id):
        return self.session.execute(
            select(RatingRow.preference_key, RatingRow.stars, RatingRow.features).where(RatingRow.user_id == owner_id)
        )


class SqlCookingRepository:
    def __init__(self, session):
        self.session = session

    @staticmethod
    def _record(row):
        return CookingRecord(row.user_id, row.recipe_id, row.request_id, row.request_hash, row.result_json, row.id)

    def find(self, owner_id, request_id, *, lock=False):
        query = select(CookingHistory).where(
            CookingHistory.user_id == owner_id, CookingHistory.request_id == request_id
        )
        row = self.session.scalar(query.with_for_update() if lock else query)
        return None if row is None else self._record(row)

    def add(self, record):
        row = CookingHistory(
            user_id=record.owner_id,
            recipe_id=record.recipe_id,
            request_id=record.request_id,
            request_hash=record.request_hash,
            result_json=record.result or {},
        )
        self.session.add(row)
        self.session.flush()
        record.id = row.id
        return record

    def save(self, record):
        self.session.get(CookingHistory, record.id).result_json = record.result


class SqlRecipeRepository:
    """Saved recipes with their ingredients, steps and kitchenware, and the recommendations they came from."""

    def __init__(self, session):
        self.session = session

    def add_recommendation(self, recommendation):
        row = Recommendation(
            user_id=recommendation.owner_id,
            request_json=recommendation.request,
            model=recommendation.model,
            prompt_version=recommendation.prompt_version,
            status=recommendation.status,
        )
        self.session.add(row)
        self.session.flush()
        recommendation.id = row.id
        return recommendation

    def add(self, recipe):
        s = self.session
        row = Recipe(
            user_id=recipe.owner_id,
            recommendation_id=recipe.recommendation_id,
            title=recipe.title,
            image_url=recipe.image_url,
            servings=recipe.servings,
            base_servings=recipe.base_servings,
            preference_key=recipe.preference_key,
            preference_features=recipe.preference_features,
            minutes=recipe.minutes,
            difficulty=recipe.difficulty,
            warnings=recipe.warnings,
        )
        s.add(row)
        s.flush()
        s.add_all(
            [
                RecipeIngredient(
                    user_id=recipe.owner_id,
                    recipe_id=row.id,
                    ingredient_id=i.ingredient_id,
                    name=i.name,
                    quantity=i.quantity,
                    unit=i.unit,
                    available=i.available,
                )
                for i in recipe.ingredients
            ]
        )
        s.add_all([RecipeStep(recipe_id=row.id, step_no=n, instruction=t) for n, t in enumerate(recipe.steps, 1)])
        s.add_all([RecipeKitchenware(recipe_id=row.id, kitchenware_id=i) for i in recipe.tool_ids])
        s.flush()
        recipe.id = row.id
        return recipe

    def _load(self, row):
        s = self.session
        ingredients = [
            IngredientLine(r.name, r.quantity, r.unit, r.available, r.ingredient_id)
            for r in s.scalars(
                select(RecipeIngredient)
                .where(RecipeIngredient.user_id == row.user_id, RecipeIngredient.recipe_id == row.id)
                .order_by(RecipeIngredient.id)
            )
        ]
        steps = list(
            s.scalars(select(RecipeStep.instruction).where(RecipeStep.recipe_id == row.id).order_by(RecipeStep.step_no))
        )
        tool_ids = list(
            s.scalars(select(RecipeKitchenware.kitchenware_id).where(RecipeKitchenware.recipe_id == row.id))
        )
        return SavedRecipe(
            row.user_id,
            row.title,
            row.servings,
            row.difficulty,
            ingredients,
            steps,
            tool_ids,
            image_url=row.image_url,
            base_servings=row.base_servings,
            minutes=row.minutes,
            warnings=row.warnings,
            preference_key=row.preference_key,
            preference_features=row.preference_features,
            recommendation_id=row.recommendation_id,
            id=row.id,
        )

    def get(self, owner_id, recipe_id, *, lock=False):
        query = select(Recipe).where(Recipe.id == recipe_id, Recipe.user_id == owner_id)
        row = self.session.scalar(query.with_for_update() if lock else query)
        return None if row is None else self._load(row)

    def save_preference(self, recipe):
        row = self.session.get(Recipe, recipe.id)
        row.preference_key, row.preference_features = recipe.preference_key, recipe.preference_features
        self.session.flush()

    def request_of(self, recommendation_id):
        return self.session.scalar(select(Recommendation.request_json).where(Recommendation.id == recommendation_id))

    def cooked(self, owner_id):
        rows = self.session.scalars(
            select(Recipe)
            .join(CookingHistory, (CookingHistory.recipe_id == Recipe.id) & (CookingHistory.user_id == Recipe.user_id))
            .where(Recipe.user_id == owner_id)
            .order_by(CookingHistory.created_at.desc(), CookingHistory.id.desc())
        )
        return [self._load(r) for r in rows]


class SqlCatalogRepository:
    """The shared recipe catalog (read only here; imports go through infrastructure.library)."""

    def __init__(self, session):
        self.session = session

    @staticmethod
    def _entry(r):
        return CatalogEntry(
            r.id,
            r.source,
            r.external_id,
            r.source_url,
            r.source_license,
            r.source_text,
            r.title,
            r.cuisine_tag,
            r.tags,
            r.ingredients,
            r.steps,
            r.required_kitchenware,
            r.servings,
            r.minutes,
            r.difficulty,
        )

    def all(self):
        return [self._entry(r) for r in self.session.scalars(select(RecipeCatalog).order_by(RecipeCatalog.id))]

    def get(self, catalog_id):
        row = self.session.get(RecipeCatalog, catalog_id)
        return None if row is None else self._entry(row)

    def page(self, *, cuisine=None, query=None, offset=0, limit=100):
        stmt = select(RecipeCatalog).order_by(RecipeCatalog.id)
        if cuisine:
            stmt = stmt.where(RecipeCatalog.cuisine_tag == cuisine)
        if query:
            stmt = stmt.where(func.strpos(func.lower(RecipeCatalog.title), query.lower()) > 0)
        return [self._entry(r) for r in self.session.scalars(stmt.offset(offset).limit(limit))]
