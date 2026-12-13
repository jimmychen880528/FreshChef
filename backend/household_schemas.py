"""家庭與通知輸入模型；維持原 YAML 欄位、欄位限制與 PATCH 行為。"""
from typing import Annotated
from pydantic import Field,StringConstraints,field_validator,model_validator
from .inventory_schemas import StrictBody

Name=Annotated[str,StringConstraints(strict=True,strip_whitespace=True,min_length=1,max_length=100)]
KINDS={"allergens":"allergen","avoid_foods":"avoid","dislikes":"dislike"}

class FamilySettingsInput(StrictBody):
    servings: Annotated[int,Field(strict=True,ge=1,le=12)]

class FamilyFields(StrictBody):
    name: Name|None=None
    notes: str|None=None
    allergens: list[Name]|None=None
    avoid_foods: list[Name]|None=None
    dislikes: list[Name]|None=None

    @field_validator("allergens","avoid_foods","dislikes")
    @classmethod
    def normalize_restrictions(cls,value):
        if value is None: return value
        for name in value:
            if "\x00" in name:
                raise ValueError("食材名稱不可含 NUL")
            name.encode("utf-8")
        # 保留首次出現的順序；資料表另有唯一鍵。
        return list(dict.fromkeys(value))

    @field_validator("notes")
    @classmethod
    def limit_notes(cls,value):
        if value is not None and len(value.encode("utf-8"))>65535:
            raise ValueError("備註超出原資料庫長度")
        return value

    @model_validator(mode="after")
    def reject_nulls(self):
        if any(getattr(self,k) is None for k in self.model_fields_set):
            raise ValueError("已傳入的欄位不得為 null")
        return self

class MemberCreate(FamilyFields):
    name: Name

class MemberPatch(FamilyFields):
    @model_validator(mode="after")
    def nonempty(self):
        if not self.model_fields_set:
            raise ValueError("PATCH 不可為空")
        return self

class NotificationUpdate(StrictBody):
    read: bool
