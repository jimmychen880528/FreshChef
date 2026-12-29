"""Meal planning persistence: weekly plans and their per-day meals."""
from datetime import date, datetime
from decimal import Decimal
from sqlalchemy import (BigInteger, Date, DateTime, ForeignKey,
    Identity, Numeric, SmallInteger, String, func)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column
from ...kernel.db import Base


class WeeklyMealPlan(Base):
    __tablename__="weekly_meal_plans"
    id: Mapped[int]=mapped_column(BigInteger,Identity(),primary_key=True)
    user_id: Mapped[int]=mapped_column(ForeignKey("users.id"))
    draft_signature: Mapped[str|None]=mapped_column(String(64), unique=True)
    week_start: Mapped[date|None]=mapped_column(Date)
    budget: Mapped[Decimal]=mapped_column(Numeric(12,2))
    people: Mapped[int]=mapped_column(SmallInteger)
    scope: Mapped[str]=mapped_column(String(32),server_default="dinner")
    estimated_total: Mapped[Decimal]=mapped_column(Numeric(12,2))
    days: Mapped[list]=mapped_column(JSONB)
    purchases: Mapped[list]=mapped_column(JSONB)
    created_at: Mapped[datetime]=mapped_column(DateTime(timezone=True),server_default=func.now())

class WeeklyMealDay(Base):
    __tablename__ = "weekly_meal_plan_days"
    plan_id: Mapped[int] = mapped_column(ForeignKey("weekly_meal_plans.id", ondelete="CASCADE"), primary_key=True)
    day: Mapped[int] = mapped_column(SmallInteger, primary_key=True)
    meal: Mapped[dict] = mapped_column(JSONB)
