"""Assistant request model."""

from typing import Annotated

from pydantic import Field, StringConstraints

from ...kernel.schemas import StrictBody

Said = Annotated[str, StringConstraints(strict=True, strip_whitespace=True, min_length=1, max_length=300)]


class AskInput(StrictBody):
    message: Said
    history: Annotated[list[Said], Field(max_length=5)] = Field(default_factory=list)
    allow_ai: bool = False  # 使用者同意把 message 與 history 送給 AI 判斷
