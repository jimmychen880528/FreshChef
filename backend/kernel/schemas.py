"""Base request model shared by every context's Pydantic schemas."""
from typing import Annotated
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator, model_validator


class StrictBody(BaseModel):
    model_config=ConfigDict(extra="forbid",strict=True)

    @field_validator("*",mode="before")
    @classmethod
    def legal_text(cls,v):
        if isinstance(v,str):
            if "\x00" in v:
                raise ValueError("不可包含 NUL")
            v.encode("utf-8")
        return v


MasterName=Annotated[str,StringConstraints(strict=True,strip_whitespace=True,min_length=1,max_length=40)]


class MasterCreate(StrictBody):
    name: MasterName


class MasterPatch(StrictBody):
    name: MasterName|None=None
    active: bool|None=None
    @model_validator(mode="after")
    def nonempty(self):
        if not self.model_fields_set or any(getattr(self,k) is None for k in self.model_fields_set):
            raise ValueError("必須提供 name 或 active")
        return self

Unit=Annotated[str,StringConstraints(strict=True,strip_whitespace=True,min_length=1,max_length=30)]

ID=Annotated[int,Field(strict=True,ge=1,lt=2**63)]
FoodName=Annotated[str,StringConstraints(strict=True,strip_whitespace=True,min_length=1,max_length=80)]
