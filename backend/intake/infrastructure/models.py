"""Intake persistence: recognition evidence and the daily Gemini usage counter."""
from datetime import date, datetime
from sqlalchemy import (BigInteger, Date, DateTime, ForeignKey,
    Identity, Integer, String, func)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column
from ...kernel.db import Base


class OCRRecord(Base):
    __tablename__="ocr_records"
    id: Mapped[int]=mapped_column(BigInteger,Identity(),primary_key=True)
    user_id: Mapped[int]=mapped_column(ForeignKey("users.id"))
    result_json: Mapped[dict]=mapped_column(JSONB)
    status: Mapped[str]=mapped_column(String(30))
    created_at: Mapped[datetime]=mapped_column(DateTime(timezone=True),server_default=func.now())

class GeminiUsage(Base):
    __tablename__ = "gemini_usage"
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    usage_date: Mapped[date] = mapped_column(Date, primary_key=True)
    calls: Mapped[int] = mapped_column(Integer)
