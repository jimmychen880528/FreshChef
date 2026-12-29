"""API-063：完整十欄、最多 500 筆、只能維護 demo 合成報價。"""
from decimal import Decimal
from typing import Annotated,Literal
from pydantic import Field,field_validator,model_validator
from ...kernel.schemas import StrictBody, Unit, FoodName
from ...kernel.numbers import decimal_number

class DemoOffer(StrictBody):
    store: Literal["全聯","家樂福","愛買","大全聯","好市多"]
    product_name: FoodName
    price: Decimal
    currency: Literal["TWD"]
    package_quantity: Decimal
    unit: Unit
    source_type: Literal["demo"]
    source_url: None
    observed_at: None
    availability: Literal["in_stock","out_of_stock","unknown"]

    @field_validator("price",mode="before")
    @classmethod
    def price_precision(cls,v):return decimal_number(v,2)

    @field_validator("package_quantity",mode="before")
    @classmethod
    def package_precision(cls,v):return decimal_number(v,3)

class PriceOffersInput(StrictBody):
    offers: Annotated[list[DemoOffer],Field(max_length=500)]

    @model_validator(mode="after")
    def unique(self):
        keys={(o.store,o.product_name,o.unit,o.package_quantity) for o in self.offers}
        if len(keys)!=len(self.offers):raise ValueError("報價重複：同賣場、食材、單位、包裝量")
        return self
