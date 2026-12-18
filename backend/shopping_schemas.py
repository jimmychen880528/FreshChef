"""採買輸入依原 YAML 驗證；數量不能自動四捨五入。"""
from decimal import Decimal,InvalidOperation
from typing import Annotated
from pydantic import Field,StringConstraints,field_validator,model_validator
from .inventory_schemas import StrictBody,FoodName,ID,Storage,IngredientFields,ExpirySource
from datetime import date

Unit=Annotated[str,StringConstraints(strict=True,strip_whitespace=True,min_length=1,max_length=30)]

def decimal_number(value,places=3):
    if type(value) not in (int,float,Decimal): raise ValueError("數量必須為數值")
    try:
        n=Decimal(str(value))
        if not n.is_finite() or not 0<n<=999999 or n!=n.quantize(Decimal(1).scaleb(-places)):
            raise ValueError("數量必須為正數、最多 999999 且精度符合契約")
        return n
    except InvalidOperation: raise ValueError("數量不合法")

class ShoppingFields(StrictBody):
    name: FoodName|None=None
    quantity: Decimal|None=None
    unit: Unit|None=None
    checked: bool|None=None

    @field_validator("quantity",mode="before")
    @classmethod
    def quantity_ok(cls,v): return decimal_number(v)

    @model_validator(mode="after")
    def reject_nulls(self):
        if any(getattr(self,k) is None for k in self.model_fields_set):
            raise ValueError("欄位不可為 null")
        return self

class ShoppingInput(ShoppingFields):
    name: FoodName
    quantity: Decimal
    unit: Unit
    checked: bool=False

class ShoppingPatch(ShoppingFields):
    @model_validator(mode="after")
    def nonempty(self):
        if not self.model_fields_set: raise ValueError("PATCH 不可為空")
        return self

class ConfirmedItems(StrictBody):
    items: Annotated[list[ShoppingInput],Field(min_length=1,max_length=100)]
    @model_validator(mode="after")
    def pending_only(self):
        if any(x.checked for x in self.items): raise ValueError("缺料必須是待買狀態")
        return self

class ShoppingFromRecipe(ConfirmedItems):
    recipe_id: ID


class RestockLine(StrictBody):
    item_id: ID
    name: FoodName
    storage: Storage
    purchase_date: date
    expiry_date: date | None = None
    expiry_source: ExpirySource = "unknown"
    _dates=field_validator("purchase_date","expiry_date",mode="before")(IngredientFields.parse_date.__func__)

    @model_validator(mode="after")
    def validate_dates(self):
        if self.expiry_date and self.expiry_date < self.purchase_date:
            raise ValueError("有效日期不能早於購買日")
        if (self.expiry_date is None) != (self.expiry_source=="unknown"):
            raise ValueError("請確認有效日期來源")
        return self


class RestockInput(StrictBody):
    items: Annotated[list[RestockLine],Field(min_length=1,max_length=100)]
    remove_pending: Annotated[list[ID],Field(max_length=100)] = Field(default_factory=list)

    @model_validator(mode="after")
    def distinct(self):
        ids=[i.item_id for i in self.items]+self.remove_pending
        if len(set(ids))!=len(ids):
            raise ValueError("採買項目重複")
        return self
