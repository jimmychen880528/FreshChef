"""依原契約驗證整週晚餐：預算為十進位，端點不接受日期或額外欄位。"""
from decimal import Decimal,InvalidOperation
from typing import Annotated
from pydantic import Field,field_validator
from .inventory_schemas import StrictBody

class MealPlanInput(StrictBody):
    budget: Decimal
    people: Annotated[int,Field(ge=1,le=12)]

    @field_validator("budget",mode="before")
    @classmethod
    def budget_ok(cls,v):
        if type(v) not in (int,float,Decimal): raise ValueError("預算須為數值")
        try:
            d=Decimal(str(v))
            if not d.is_finite() or not 1<=d<=1000000 or d!=d.quantize(Decimal(".01")):
                raise ValueError("預算 1～1000000 元，最多兩位小數")
            return d
        except InvalidOperation: raise ValueError("預算不合法")

class PreferencePreviewInput(StrictBody):
    people: Annotated[int, Field(ge=1, le=12)]
