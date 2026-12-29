"""Inventory persistence: ingredient batches and their category links."""
from datetime import date, datetime
from sqlalchemy import (BigInteger, Boolean, Date, DateTime, ForeignKey,
    Identity, String, Text, func)
from sqlalchemy.orm import Mapped, mapped_column
from ...kernel.db import Base


class Ingredient(Base):
    __tablename__="ingredients"
    id: Mapped[int]=mapped_column(BigInteger,Identity(),primary_key=True)
    user_id: Mapped[int]=mapped_column(ForeignKey("users.id"))
    catalog_id: Mapped[int|None]=mapped_column(ForeignKey("food_catalog.id"))
    name: Mapped[str]=mapped_column(String(80))
    storage: Mapped[str|None]=mapped_column(String(32))
    batch_source: Mapped[str|None]=mapped_column(String(32))
    review_pending: Mapped[bool]=mapped_column(Boolean,server_default="false")
    shelf_life: Mapped[str|None]=mapped_column(String(40))
    stock_status: Mapped[str]=mapped_column(String(32),server_default="remaining")
    purchase_date: Mapped[date|None]=mapped_column(Date)
    expiry_date: Mapped[date|None]=mapped_column(Date)
    opened_date: Mapped[date|None]=mapped_column(Date)
    expiry_source: Mapped[str]=mapped_column(String(32),server_default="unknown")
    notes: Mapped[str|None]=mapped_column(Text)
    deleted_at: Mapped[datetime|None]=mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime]=mapped_column(DateTime(timezone=True),server_default=func.now())
    updated_at: Mapped[datetime]=mapped_column(DateTime(timezone=True),server_default=func.now())

class IngredientCategory(Base):
    __tablename__="ingredient_categories"
    ingredient_id: Mapped[int]=mapped_column(ForeignKey("ingredients.id"),primary_key=True)
    category_id: Mapped[int]=mapped_column(ForeignKey("food_categories.id"),primary_key=True)
