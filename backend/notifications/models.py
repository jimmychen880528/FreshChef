"""Notification persistence: in-app expiry notifications."""
from datetime import date, datetime
from sqlalchemy import BigInteger, Boolean, Date, DateTime, ForeignKey, Identity, String, func
from sqlalchemy.orm import Mapped, mapped_column
from ..kernel.db import Base


class Notification(Base):
    __tablename__="notifications"
    id: Mapped[int]=mapped_column(BigInteger,Identity(),primary_key=True)
    user_id: Mapped[int]=mapped_column(ForeignKey("users.id"))
    ingredient_id: Mapped[int]=mapped_column(ForeignKey("ingredients.id"))
    type: Mapped[str]=mapped_column(String(32))
    message: Mapped[str]=mapped_column(String(500))
    read: Mapped[bool]=mapped_column(Boolean,server_default="false")
    expiry_date: Mapped[date]=mapped_column(Date)
    created_at: Mapped[datetime]=mapped_column(DateTime(timezone=True),server_default=func.now())
