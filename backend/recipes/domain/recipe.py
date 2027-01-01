"""Recommendations, the recipes saved from them, and the shared recipe catalog (domain model and ports)."""

from dataclasses import dataclass
from typing import Protocol

from .taste import features as taste_features, snapshot_key


@dataclass
class Recommendation:
    """One recommendation run; its request decides which kitchenware counted as usable when it was made."""

    owner_id: int
    request: dict
    model: str | None
    prompt_version: str | None
    status: str  # "success" when it produced recipes, "empty" otherwise
    id: int | None = None

    @classmethod
    def of(cls, owner_id, request, model, prompt_version, recipes):
        return cls(
            owner_id,
            {k: v for k, v in request.items() if k not in ("exclude_titles", "diets", "only_tools", "one_pot")},
            model,
            prompt_version,
            "success" if recipes else "empty",
        )


@dataclass
class IngredientLine:
    name: str
    quantity: object
    unit: str
    available: bool
    ingredient_id: int | None = None


@dataclass
class SavedRecipe:
    """A recipe a member was offered (and may rate or cook). Ingredients, steps and kitchenware travel with it."""

    owner_id: int
    title: str
    servings: int
    difficulty: str
    ingredients: list[IngredientLine]
    steps: list[str]
    tool_ids: list[int]
    image_url: str | None = None
    base_servings: int | None = None
    minutes: int | None = None
    warnings: list | None = None
    preference_key: str | None = None
    preference_features: list | None = None
    recommendation_id: int | None = None
    id: int | None = None

    @property
    def key(self):
        """Stable identity for ratings: the catalog key when known, otherwise one derived from this snapshot."""
        return self.preference_key or snapshot_key(self.id)

    def ensure_preference(self):
        """Give an old or imported snapshot the key and features ratings are filed under. True when anything changed."""
        changed = self.preference_key is None
        if changed:
            self.preference_key = self.key
        if self.preference_features is None:
            self.preference_features = taste_features([{"name": i.name} for i in self.ingredients])
            changed = True
        return changed


@dataclass
class CatalogEntry:
    """One recipe of the shared catalog (read only for members)."""

    id: int
    source: str
    external_id: str
    source_url: str
    source_license: str
    source_text: str | None
    title: str
    cuisine_tag: str
    tags: list
    ingredients: list
    steps: list
    required_kitchenware: list
    servings: int
    minutes: int | None
    difficulty: str


class RecipeRepository(Protocol):
    def add_recommendation(self, recommendation: Recommendation) -> Recommendation: ...
    def add(self, recipe: SavedRecipe) -> SavedRecipe: ...
    def get(self, owner_id, recipe_id, *, lock=False) -> SavedRecipe | None: ...
    def save_preference(self, recipe: SavedRecipe) -> None: ...
    def request_of(self, recommendation_id) -> dict | None: ...
    def cooked(self, owner_id) -> list[SavedRecipe]: ...  # newest cooking first, one entry per cooking


class CatalogRepository(Protocol):
    def all(self) -> list[CatalogEntry]: ...
    def get(self, catalog_id) -> CatalogEntry | None: ...
    def page(self, *, cuisine=None, query=None, offset=0, limit=100) -> list[CatalogEntry]: ...
