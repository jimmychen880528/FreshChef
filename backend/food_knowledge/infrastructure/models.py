"""Food knowledge persistence: category and catalog master data."""
from datetime import datetime
from sqlalchemy import (BigInteger, DateTime, ForeignKey,
    Identity, String, func)
from sqlalchemy.orm import Mapped, mapped_column
from ...kernel.db import Base, MasterFields


class FoodCategory(MasterFields,Base):
    __tablename__="food_categories"

class FoodCatalog(Base):
    __tablename__="food_catalog"
    id: Mapped[int]=mapped_column(BigInteger,Identity(),primary_key=True)
    name: Mapped[str]=mapped_column(String(100))
    default_unit: Mapped[str|None]=mapped_column(String(30))
    created_at: Mapped[datetime]=mapped_column(DateTime(timezone=True),server_default=func.now())

class FoodCatalogCategory(Base):
    __tablename__="food_catalog_categories"
    catalog_id: Mapped[int]=mapped_column(ForeignKey("food_catalog.id"),primary_key=True)
    category_id: Mapped[int]=mapped_column(ForeignKey("food_categories.id"),primary_key=True)
