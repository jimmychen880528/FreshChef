"""Public surface of the meal planning context for other contexts (read only)."""
from datetime import timedelta
from sqlalchemy import select
from .infrastructure.models import WeeklyMealPlan


def plan_covering(session, owner_id, day):
    """The member's newest weekly plan that includes ``day``: {"id","budget","estimated_total",
    "days":[{"date","title"}]}, or None.

    Older plans saved without a start date cannot be placed on the calendar and are left out."""
    row = session.scalar(select(WeeklyMealPlan).where(
        WeeklyMealPlan.user_id == owner_id, WeeklyMealPlan.week_start.between(day - timedelta(days=6), day)
    ).order_by(WeeklyMealPlan.created_at.desc(), WeeklyMealPlan.id.desc()).limit(1))
    if row is None:
        return None
    return {"id": row.id, "budget": float(row.budget), "estimated_total": float(row.estimated_total), "days": [{"date": row.week_start + timedelta(days=d["day"] - 1), "title": d["title"]}
                                   for d in sorted(row.days, key=lambda d: d["day"])]}
