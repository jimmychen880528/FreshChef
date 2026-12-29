"""Shopping persistence: the member's shopping list."""
from datetime import datetime
from decimal import Decimal
from sqlalchemy import BigInteger, Boolean, DateTime, ForeignKey, Identity, Numeric, String, func
from sqlalchemy.orm import Mapped, mapped_column
from ..kernel.db import Base


class ShoppingItem(Base):
    __tablename__="shopping_items"
    id: Mapped[int]=mapped_column(BigInteger,Identity(),primary_key=True)
    user_id: Mapped[int]=mapped_column(ForeignKey("users.id"))
    name: Mapped[str]=mapped_column(String(100))
    quantity: Mapped[Decimal]=mapped_column(Numeric(12,3))
    unit: Mapped[str]=mapped_column(String(30))
    checked: Mapped[bool]=mapped_column(Boolean,server_default="false")
    created_at: Mapped[datetime]=mapped_column(DateTime(timezone=True),server_default=func.now())
    updated_at: Mapped[datetime]=mapped_column(DateTime(timezone=True),server_default=func.now())
