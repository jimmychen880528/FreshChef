"""Daily Gemini vision quota: caps paid calls per member and site-wide, counted in PostgreSQL.

A call is reserved before the request leaves for Gemini and is never refunded, because a
timed-out or failed call may still be billed.
"""
import os
from sqlalchemy import func, select, text
from sqlalchemy.dialects.postgresql import insert
from .models import GeminiUsage

DEFAULT_USER_LIMIT = 20
DEFAULT_GLOBAL_LIMIT = 500
# Serialises reservations so concurrent members cannot overshoot the site-wide cap.
LOCK_KEY = 0x4D32_5155  # "M2QU"


def limit(name, default):
    raw = os.getenv(name, "").strip()
    try:
        value = int(raw) if raw else default
    except ValueError:
        return default
    return value if value > 0 else default


def reserve(session, user_id, day):
    """Count one Gemini call for user_id on day; False when either daily cap is reached."""
    session.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": LOCK_KEY})
    total = session.scalar(select(func.coalesce(func.sum(GeminiUsage.calls), 0))
                           .where(GeminiUsage.usage_date == day))
    if total >= limit("M2_DAILY_GLOBAL_LIMIT", DEFAULT_GLOBAL_LIMIT):
        return False
    used = session.scalar(select(GeminiUsage.calls)
                          .where(GeminiUsage.user_id == user_id, GeminiUsage.usage_date == day)) or 0
    if used >= limit("M2_DAILY_USER_LIMIT", DEFAULT_USER_LIMIT):
        return False
    session.execute(insert(GeminiUsage).values(user_id=user_id, usage_date=day, calls=1)
                    .on_conflict_do_update(index_elements=["user_id", "usage_date"],
                                           set_={"calls": GeminiUsage.calls + 1}))
    return True
