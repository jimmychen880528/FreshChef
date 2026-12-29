"""SQLAlchemy adapter for the MealPlan aggregate."""
from sqlalchemy import delete, select

from ..domain.meal_plan import HISTORY_LIMIT, MealPlan
from .models import WeeklyMealDay, WeeklyMealPlan


class SqlMealPlanRepository:
    def __init__(self, session):
        self.session = session

    def find_id_by_signature(self, owner_id, signature):
        return self.session.scalar(select(WeeklyMealPlan.id).where(
            WeeklyMealPlan.user_id == owner_id, WeeklyMealPlan.draft_signature == signature))

    def add(self, plan: MealPlan):
        row = WeeklyMealPlan(user_id=plan.owner_id, week_start=plan.week_start, budget=plan.budget, people=plan.people,
                             scope=plan.scope, estimated_total=plan.estimated_total, days=plan.days,
                             purchases=plan.purchases, draft_signature=plan.draft_signature)
        self.session.add(row)
        self.session.flush()
        self.session.add_all(WeeklyMealDay(plan_id=row.id, day=d["day"], meal=d) for d in plan.days)
        self.session.flush()
        plan.id = row.id
        return plan

    def row(self, plan_id):
        """The stored row with server defaults (created_at) loaded, for serializers."""
        row = self.session.get(WeeklyMealPlan, plan_id)
        self.session.refresh(row)
        return row

    def trim_history(self, owner_id):
        # Both creation paths hold the member row lock until this transaction commits.
        expired = (select(WeeklyMealPlan.id).where(WeeklyMealPlan.user_id == owner_id)
                   .order_by(WeeklyMealPlan.created_at.desc(), WeeklyMealPlan.id.desc()).offset(HISTORY_LIMIT))
        self.session.execute(delete(WeeklyMealPlan).where(
            WeeklyMealPlan.user_id == owner_id, WeeklyMealPlan.id.in_(expired)
        ).execution_options(synchronize_session=False))

    def latest_id_for_week(self, owner_id, week_start):
        return self.session.scalar(select(WeeklyMealPlan.id).where(
            WeeklyMealPlan.user_id == owner_id, WeeklyMealPlan.week_start == week_start
        ).order_by(WeeklyMealPlan.created_at.desc(), WeeklyMealPlan.id.desc()).limit(1))

    def recent(self, owner_id):
        query = (select(WeeklyMealPlan.id, WeeklyMealPlan.week_start, WeeklyMealPlan.created_at,
                        WeeklyMealPlan.people, WeeklyMealPlan.budget)
                 .where(WeeklyMealPlan.user_id == owner_id)
                 .order_by(WeeklyMealPlan.created_at.desc(), WeeklyMealPlan.id.desc()).limit(HISTORY_LIMIT))
        return [dict(id=r.id, week_start=r.week_start, created_at=r.created_at, people=r.people, budget=float(r.budget))
                for r in self.session.execute(query)]
