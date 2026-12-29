"""原契約與不可信模型輸出的嚴格驗證。"""

from typing import Annotated, Literal
from decimal import Decimal, InvalidOperation
from uuid import UUID
from pydantic import Field, StringConstraints, field_validator, model_validator
from ...kernel.schemas import StrictBody
from ...inventory.api import Stock
from ...kernel.schemas import ID, FoodName
from ...food_knowledge.api import diets as diets_rules

Difficulty = Literal["easy", "medium", "hard"]
IDs = Annotated[list[ID], Field(max_length=1000)]
MAX_COUNT = 10  # 推薦道數上限（B-M4-2）


class RecipeRequest(StrictBody):
    ingredient_ids: IDs | None = None
    primary_ingredient_id: ID | None = None
    kitchenware_ids: IDs | None = None
    member_ids: IDs | None = None
    servings: Annotated[int, Field(ge=1, le=12)]
    exclude_dislikes: bool = True
    allow_missing: bool = True
    prioritize_expiring: bool = True
    low_oil_low_salt: bool = False
    count: Annotated[int, Field(ge=1, le=MAX_COUNT)] = 3
    apply_preferences: bool = False  # 套用偏好（B-M4-3）：喜歡的菜系與 4–5 星優先、1–2 星不出現；預設不套用
    difficulty: Literal["all", "easy", "medium", "hard"] = "all"
    # 換一批：這幾輪已經看過的菜名。先給沒看過的；真的沒有了才回頭用看過的，並在理由註明。
    exclude_titles: Annotated[
        list[Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]],
        Field(max_length=200),
    ] = []

    @field_validator("ingredient_ids", "kitchenware_ids", "member_ids")
    @classmethod
    def unique(cls, v):
        if v is None or len(v) != len(set(v)):
            raise ValueError("ID 不得為 null 或重複")
        return v


ChatText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


class ChatRequest(RecipeRequest):
    """POST /recipes/chat：今日推薦的全部欄位，加上這次的描述與先前的描述（只有使用者說的話，由舊到新）。"""

    message: ChatText
    history: Annotated[list[ChatText], Field(max_length=5)] = []
    # 這段對話先前說過的飲食限制（上一次回應的 diets 原樣帶回）：history 只有 5 則，不帶會忘記。
    diets: Annotated[list[Annotated[str, StringConstraints(max_length=30)]], Field(max_length=20)] = []

    @field_validator("diets")
    @classmethod
    def known_diets(cls, v):
        if not all(map(diets_rules.valid, v)):
            raise ValueError("不認得的飲食限制")
        return v


class Consumption(StrictBody):
    ingredient_id: ID
    stock_status: Stock


class CompleteRecipe(StrictBody):
    consumptions: Annotated[list[Consumption], Field(min_length=1, max_length=1000)]
    request_id: str

    @field_validator("request_id")
    @classmethod
    def uuid(cls, v):
        if len(v) != 36 or str(UUID(v)) != v.lower():
            raise ValueError("必須為標準 UUID")
        return v.lower()

    @model_validator(mode="after")
    def unique(self):
        if len({x.ingredient_id for x in self.consumptions}) != len(self.consumptions):
            raise ValueError("食材 ID 重複")
        return self


Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Unit = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=30)]
Step = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
Warning = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]


class CandidateIngredient(StrictBody):
    name: FoodName
    quantity: Decimal
    unit: Unit

    @field_validator("quantity", mode="before")
    @classmethod
    def quantity_ok(cls, v):
        if type(v) not in (int, float):
            raise ValueError("數量須為數值")
        try:
            d = Decimal(str(v))
            if not d.is_finite() or d <= 0 or d > 999999 or d != d.quantize(Decimal("0.001")):
                raise ValueError("數量限制")
            return d
        except InvalidOperation:
            raise ValueError("數量格式")


class Candidate(StrictBody):
    title: Title
    difficulty: Difficulty
    minutes: Annotated[int, Field(ge=1, le=65535)]
    ingredients: Annotated[list[CandidateIngredient], Field(min_length=1, max_length=100)]
    steps: Annotated[list[Step], Field(min_length=1, max_length=50)]
    kitchenware_ids: Annotated[list[ID], Field(max_length=50)]
    warnings: Annotated[list[Warning], Field(max_length=20)] = Field(default_factory=list)

    @field_validator("steps", "warnings")
    @classmethod
    def legal_list(cls, v):
        for x in v:
            if "\x00" in x:
                raise ValueError("文字含 NUL")
            x.encode("utf-8")
        return v


class RecipeRatingInput(StrictBody):
    stars: Annotated[int, Field(ge=1, le=5)]
