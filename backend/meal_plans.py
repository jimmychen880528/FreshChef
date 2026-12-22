"""API-059～061：會員七晚餐預算規劃及快照轉採買。"""
from fastapi import APIRouter
from sqlalchemy import select
from .auth import ok,utc
from .security import authorized,invalid,fail
from .ingredients import Member,Ident
from .models import WeeklyMealPlan,Kitchenware,UserKitchenware
from .recipes import restrictions_for
from .prices import get_offers
from .shopping import merge_pending,shopping_list
from .shopping_schemas import ConfirmedItems
from .weekly import router as weekly_router, trim_plan_history
from .meal_plan_schemas import MealPlanInput
from .meal_plan_rules import build_plan,NoFeasiblePlan

router=APIRouter(prefix="/api/v1")

def serialize(row):
    return dict(id=row.id,budget=float(row.budget),people=row.people,scope=row.scope,
        estimated_total=float(row.estimated_total),days=row.days,purchases=row.purchases,created_at=utc(row.created_at))

def owned(s,uid,ident,lock=False):
    q=select(WeeklyMealPlan).where(WeeklyMealPlan.id==ident,WeeklyMealPlan.user_id==uid)
    row=s.scalar(q.with_for_update() if lock else q)
    if row is None:fail(404,"NOT_FOUND","計畫不存在或不可存取")
    return row

@router.post("/meal-plans",status_code=201,operation_id="post_meal_plans")
def create(data:MealPlanInput,claims:Member):
    with authorized(claims) as (s,u,_):
        restrictions=restrictions_for(s,u.id)
        tools=set(s.scalars(select(Kitchenware.name).join(UserKitchenware,UserKitchenware.kitchenware_id==Kitchenware.id)
            .where(UserKitchenware.user_id==u.id,Kitchenware.active.is_(True))
            .with_for_update(read=True,of=Kitchenware)))
        try:
            total,days,purchases=build_plan(data.budget,data.people,tools,restrictions,get_offers(s))
        except NoFeasiblePlan as exc:fail(422,"NO_FEASIBLE_PLAN",str(exc))
        # 每個報價完整複製到 JSONB，不透過外鍵重新計價。
        row=WeeklyMealPlan(user_id=u.id,budget=data.budget,people=data.people,scope="dinner",
            estimated_total=total,days=days,purchases=purchases)
        s.add(row);s.flush();s.refresh(row)
        trim_plan_history(s, u.id)
        return ok(serialize(row))

@router.get("/meal-plans/{id}",operation_id="get_meal_plans_id_")
def get(id:Ident,claims:Member):
    with authorized(claims) as (s,u,_):return ok(serialize(owned(s,u.id,id)))

@router.post("/meal-plans/{id}/shopping",operation_id="post_meal_plans_id_shopping")
def to_shopping(id:Ident,data:ConfirmedItems,claims:Member):
    with authorized(claims) as (s,u,_):
        plan=owned(s,u.id,id,True)
        valid={(i["name"],i["unit"]) for i in plan.purchases}
        if any((i.name,i.unit) not in valid for i in data.items):invalid("項目不在本計畫採買清單")
        merge_pending(s,u.id,data.items)
        return ok(shopping_list(s,u.id))

router.include_router(weekly_router)
