"""Nutrition persistence: the food nutrition reference table."""
from datetime import datetime
from decimal import Decimal
from sqlalchemy import DateTime, Numeric, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column
from ..kernel.db import Base


class FoodNutrition(Base):
    __tablename__="food_nutrition"
    id: Mapped[str]=mapped_column(String(100),primary_key=True)
    name: Mapped[str]=mapped_column(String(200))
    aliases: Mapped[str]=mapped_column(Text)
    description: Mapped[str]=mapped_column(Text)
    energy: Mapped[Decimal|None]=mapped_column(Numeric(14,6))
    protein: Mapped[Decimal|None]=mapped_column(Numeric(14,6))
    carbs: Mapped[Decimal|None]=mapped_column(Numeric(14,6))
    fat: Mapped[Decimal|None]=mapped_column(Numeric(14,6))
    sugar: Mapped[Decimal|None]=mapped_column(Numeric(14,6))
    sodium: Mapped[Decimal|None]=mapped_column(Numeric(14,6))
    fiber: Mapped[Decimal|None]=mapped_column(Numeric(14,6))
    source_url: Mapped[str]=mapped_column(String(1000))
    source_version: Mapped[str]=mapped_column(String(100))
    imported_at: Mapped[datetime]=mapped_column(DateTime(timezone=True),server_default=func.now())
