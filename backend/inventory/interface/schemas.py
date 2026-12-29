"""食材 Pydantic 驗證；保留 V1.3.5 欄位與 PATCH 未傳語意。"""
from datetime import date
import re
from typing import Annotated, Literal
from pydantic import StringConstraints, field_validator, model_validator

from ...kernel.schemas import StrictBody, ID, FoodName

Storage=Literal["refrigerated","frozen","room_temperature"]
Stock=Literal["remaining","depleted"]
ExpirySource=Literal["label","estimated","unknown"]
Status=Literal["expired","expiring","fresh","unknown","depleted"]
Days=Literal[1,3,5]

class IngredientFields(StrictBody):
    name: FoodName|None=None
    storage: Storage|None=None
    catalog_id: ID|None=None
    category_ids: list[ID]|None=None
    purchase_date: date|None=None
    expiry_date: date|None=None
    opened_date: date|None=None
    expiry_source: ExpirySource|None=None
    stock_status: Stock|None=None
    notes: str|None=None
    shelf_life: Annotated[str, StringConstraints(strict=True, strip_whitespace=True, min_length=1, max_length=40)]|None=None

    @field_validator("purchase_date","expiry_date","opened_date",mode="before")
    @classmethod
    def parse_date(cls,value):
        if value is None:
            return None
        if not isinstance(value,str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}",value):
            raise ValueError("日期格式 YYYY-MM-DD")
        result=date.fromisoformat(value)
        if result.year<1000:
            raise ValueError("日期超出原資料庫範圍")
        return result

    @field_validator("category_ids")
    @classmethod
    def unique_categories(cls,value):
        return sorted(set(value)) if value is not None else None

    @field_validator("notes")
    @classmethod
    def notes_limit(cls,value):
        if value is not None and len(value.encode("utf-8"))>65535:
            raise ValueError("備註太長")
        return value

    @model_validator(mode="after")
    def nonnull_fields(self):
        for field in self.model_fields_set-{"catalog_id","purchase_date","expiry_date","opened_date","shelf_life"}:
            if getattr(self,field) is None:
                raise ValueError(f"{field} 不得為 null")
        return self

class IngredientCreate(IngredientFields):
    name: FoodName
    storage: Storage
    expiry_source: ExpirySource="unknown"
    stock_status: Stock="remaining"

class IngredientPatch(IngredientFields):
    # Only an explicit user review may clear the server-managed flag.
    review_pending: Literal[False]|None=None

    @field_validator("review_pending",mode="before")
    @classmethod
    def explicit_false(cls,value):
        if value is not False:
            raise ValueError("review_pending 只接受 false")
        return value
    @model_validator(mode="after")
    def nonempty(self):
        if not self.model_fields_set:
            raise ValueError("PATCH 不可為空")
        return self


class Consume(StrictBody):
    stock_status: Stock

class Estimate(StrictBody):
    name: FoodName
    storage: Storage|None=None
    purchase_date: date
    opened_date: date|None=None
    shelf_life: Annotated[str, StringConstraints(strict=True, strip_whitespace=True, min_length=1, max_length=40)]|None=None
    _dates=field_validator("purchase_date","opened_date",mode="before")(IngredientFields.parse_date.__func__)
