"""A member's rating of one dish: the RecipeRating aggregate and the port that stores it."""
from dataclasses import dataclass, field
from typing import Protocol

from ...kernel.errors import DomainError


class StarsOutOfRange(DomainError):
    def __init__(self):
        super().__init__("評價必須是 1 到 5 星")


@dataclass
class RecipeRating:
    """One rating per (owner, preference_key). The first rated snapshot (recipe_id) is kept on re-rating so the
    diary never shows the same dish twice."""
    owner_id: int
    preference_key: str
    recipe_id: int
    stars: int
    features: list = field(default_factory=list)
    changed: bool = False   # set when an existing rating got new stars; the repository stamps updated_at

    def __post_init__(self):
        if not 1 <= self.stars <= 5:
            raise StarsOutOfRange()

    def rerate(self, stars):
        if not 1 <= stars <= 5:
            raise StarsOutOfRange()
        self.stars, self.changed = stars, True


class RatingRepository(Protocol):
    def get(self, owner_id, preference_key) -> RecipeRating | None: ...
    def add(self, rating: RecipeRating) -> None: ...
    def save(self, rating: RecipeRating) -> None: ...
    def rows(self, owner_id) -> list: ...   # (preference_key, stars, features) for building a taste profile


def rate(repository, owner_id, preference_key, recipe_id, stars, features):
    """Create the rating or move an existing one to the new stars."""
    rating = repository.get(owner_id, preference_key)
    if rating is None:
        rating = RecipeRating(owner_id, preference_key, recipe_id, stars, features)
        repository.add(rating)
    else:
        rating.rerate(stars)
        repository.save(rating)
    return rating
