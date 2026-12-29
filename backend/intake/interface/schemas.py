"""照片入庫確認頁的請求模型（逐筆沿用庫存欄位規則）。"""
from datetime import date
from typing import Annotated
from pydantic import Field, StringConstraints, field_validator

from ...inventory.api import IngredientFields, Storage
from ...kernel.schemas import StrictBody, ID, FoodName


class PhotoIntakeItem(StrictBody):
    """Quick save accepts unknown storage instead of inventing a location."""
    name: FoodName
    storage: Storage|None=None
    category_ids: list[ID]=Field(default_factory=list)
    purchase_date: date
    expiry_date: date|None=None
    estimate_expiry: bool|None=None
    shelf_life: Annotated[str, StringConstraints(strict=True, strip_whitespace=True, min_length=1, max_length=40)]|None=None
    _dates=field_validator("purchase_date","expiry_date",mode="before")(IngredientFields.parse_date.__func__)

    @field_validator("category_ids")
    @classmethod
    def unique_categories(cls,value):
        return sorted(set(value))


class PhotoIntakeBatch(StrictBody):
    items: Annotated[list[PhotoIntakeItem], Field(min_length=1,max_length=6)]
