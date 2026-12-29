"""Pricing persistence: price comparison observations."""
from datetime import datetime
from decimal import Decimal
from sqlalchemy import (BigInteger, CHAR, DateTime, Identity, Numeric, String)
from sqlalchemy.orm import Mapped, mapped_column
from ...kernel.db import Base


class PriceComparison(Base):
    __tablename__="price_comparisons"
    id: Mapped[int]=mapped_column(BigInteger,Identity(),primary_key=True)
    store: Mapped[str]=mapped_column(String(100))
    product_name: Mapped[str]=mapped_column(String(200))
    price: Mapped[Decimal]=mapped_column(Numeric(12,2))
    currency: Mapped[str]=mapped_column(CHAR(3),server_default="TWD")
    package_quantity: Mapped[Decimal]=mapped_column(Numeric(12,3))
    unit: Mapped[str]=mapped_column(String(30))
    source_type: Mapped[str]=mapped_column(String(32),server_default="demo")
    source_url: Mapped[str|None]=mapped_column(String(1000))
    observed_at: Mapped[datetime|None]=mapped_column(DateTime(timezone=True))
    availability: Mapped[str]=mapped_column(String(32),server_default="unknown")
