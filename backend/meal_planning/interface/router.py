"""API-059～061：會員七晚餐預算規劃及快照轉採買。"""
from fastapi import APIRouter
from sqlalchemy import select
from ...kernel.envelope import ok, utc
from ...kernel.errors import fail
from ...kernel.security import invalid
from ...identity.api import authorized
from ...kernel.deps import Member, Ident
from ...models import WeeklyMealPlan
from ...recipes import api as recipes
from ...household import api as household
from ...household.api import restrictions_for
from ...recipes.api import catalog_rows, snapshot, save_recipe, owned_recipe
from ...kernel.clock import today_tw
from ...recipes.api import legacy_key, features, annotate, catalog_key
from ...recipes.api import profile_for, rating_for, save_rating
from ...recipes.api import RecipeRatingInput
from ...recipes.api import catalog_recipes, rank_recipes, TO_TASTE
from ...pricing.api import get_offers
from ...shopping.api import merge_pending, shopping_list, ConfirmedItems
from ..application.preferences import blocked, weekly_profile
from ..domain.meal_plan import MealPlan
from ..infrastructure.repository import SqlMealPlanRepository
from .draft_router import router as weekly_router
from .schemas import MealPlanInput, PreferencePreviewInput
from ..application.planner import build_plan, NoFeasiblePlan

router=APIRouter(prefix="/api/v1")

def rated_day(session, day):
    # Earlier M6 snapshots used recipe_id for the catalog ID. Verify provenance
    # before resolving old data, and never modify an already signed snapshot.
    if day.get("preference_key"):
        return day
    if day.get("recipe_id") and day.get("source_url"):
        row = recipes.catalog_entry(session, day["recipe_id"])
        if row and row.title.strip() == day["title"] and row.source_url == day["source_url"]:
            return dict(day, preference_key=catalog_key({"source":row.source, "external_id":row.external_id}),
                        preference_features=features(row.ingredients, row.cuisine_tag),
                        required_kitchenware=row.required_kitchenware)
    return dict(day, preference_key=legacy_key(day["title"]))


def serialize(session,row,profile):
    days=[]
    for day in row.days:
        key=rated_day(session, day)["preference_key"]
        days.append({**day,"preference_key":key,"rating":profile.stars.get(key)})
    return dict(id=row.id,budget=float(row.budget),people=row.people,scope=row.scope,
        estimated_total=float(row.estimated_total),days=days,purchases=row.purchases,created_at=utc(row.created_at))

def owned(s,uid,ident,lock=False):
    q=select(WeeklyMealPlan).where(WeeklyMealPlan.id==ident,WeeklyMealPlan.user_id==uid)
    row=s.scalar(q.with_for_update() if lock else q)
    if row is None:fail(404,"NOT_FOUND","計畫不存在或不可存取")
    return row

@router.post("/meal-plans",status_code=201,operation_id="post_meal_plans")
def create(data:MealPlanInput,claims:Member):
    with authorized(claims) as (s,u,_):
        restrictions=restrictions_for(s,u.id)
        tools=household.owned_tool_names(s,u.id,lock=True)
        profile=weekly_profile(s,u.id)
        try:
            total,days,purchases=build_plan(data.budget,data.people,tools,restrictions,get_offers(s),catalog_rows(s),profile)
        except NoFeasiblePlan as exc:fail(422,"NO_FEASIBLE_PLAN",str(exc))
        # 每個報價完整複製到 JSONB，不透過外鍵重新計價。
        plans=SqlMealPlanRepository(s)
        saved=plans.add(MealPlan(owner_id=u.id,budget=data.budget,people=data.people,estimated_total=total,days=days,purchases=purchases))
        plans.trim_history(u.id)
        return ok(serialize(s,plans.row(saved.id),profile))

def build_preference_preview(rows,people,foods,tools,owned_ids,restrictions,profile,today):
    """無報價方案為獨立純規則，可離線驗證。"""
    owned_names={t["name"] for t in tools if t["id"] in owned_ids}
    rows=[r for r in rows if r["required_kitchenware"] and set(r["required_kitchenware"])<=owned_names]
    lookup={catalog_key({"source":r["catalog_source"],"external_id":r["external_id"]}):r["catalog_id"] for r in rows}
    params={"servings":people,"difficulty":"all","allow_missing":True,
            "exclude_dislikes":True,"prioritize_expiring":True,"count":len(rows)}
    valid=[annotate(r,profile) for r in catalog_recipes(rows,params,foods,tools,restrictions,require_stock=False)]
    valid=[r for r in valid if not blocked(profile,r["preference_key"],r["title"])]
    valid=rank_recipes(valid,params,foods,today,owned_ids)
    valid.sort(key=lambda r:-r["preference_score"])
    if not valid: raise NoFeasiblePlan("沒有符合家庭限制與已擁有廚具的目錄食譜，請先匯入食譜並設定廚具")
    days=[]
    for n in range(7):
        r=valid[n%len(valid)]
        days.append({"day":n+1,"title":r["title"],"tool":"、".join(r["required_kitchenware"]),
            "catalog_id":lookup[r["preference_key"]],"rating":r["rating"],"preference_key":r["preference_key"],
            "ingredients":[{"name":i["name"],"unit":i["unit"],"quantity":None if i["unit"]==TO_TASTE else i["quantity"]} for i in r["ingredients"]],
            "steps":r["steps"]})
    return days

@router.post("/meal-plans/preference-preview",operation_id="post_meal_plan_preference_preview")
def preference_preview(data:PreferencePreviewInput,claims:Member):
    """無預算估價的七日目錄食譜預覽；僅評價會持久化，不建立報價快照。"""
    with authorized(claims) as (s,u,_):
        today=today_tw()
        foods,tools,owned_ids,restrictions=snapshot(s,u.id,{},today)
        try:
            days=build_preference_preview(catalog_rows(s),data.people,foods,tools,owned_ids,restrictions,weekly_profile(s,u.id),today)
        except NoFeasiblePlan as exc: fail(422,"NO_FEASIBLE_PLAN",str(exc))
        return ok(days)

@router.get("/meal-plans/{id}",operation_id="get_meal_plans_id_")
def get(id:Ident,claims:Member):
    with authorized(claims) as (s,u,_):return ok(serialize(s,owned(s,u.id,id),profile_for(s,u.id)))

@router.post("/meal-plans/{id}/shopping",operation_id="post_meal_plans_id_shopping")
def to_shopping(id:Ident,data:ConfirmedItems,claims:Member):
    with authorized(claims) as (s,u,_):
        plan=owned(s,u.id,id,True)
        valid={(i["name"],i["unit"]) for i in plan.purchases}
        if any((i.name,i.unit) not in valid for i in data.items):invalid("項目不在本計畫採買清單")
        merge_pending(s,u.id,data.items)
        return ok(shopping_list(s,u.id))


@router.put("/meal-plans/{id}/days/{day}/rating",operation_id="put_meal_plan_day_rating")
def rate_day(id:Ident,day:Ident,body:RecipeRatingInput,claims:Member):
    with authorized(claims) as (s,u,_):
        plan=owned(s,u.id,id)
        item=next((d for d in plan.days if d["day"]==day),None)
        if item is None: fail(404,"NOT_FOUND","此日食譜不存在")
        item=rated_day(s, item)
        key=item["preference_key"]
        old=rating_for(s,u.id,key)
        if old:
            return ok(save_rating(s,owned_recipe(s,u.id,old.recipe_id),body.stars,[]))
        foods,tools,_,_=snapshot(s,u.id,{},today_tw())
        raw=dict(title=item["title"],servings=plan.people,minutes=item.get("minutes"),
            difficulty=item.get("difficulty","medium"),ingredients=item["ingredients"],steps=item["steps"],
            required_kitchenware=item.get("required_kitchenware",[item["tool"]]),tags=[])
        data={"servings":plan.people,"difficulty":"all","exclude_dislikes":False,"allow_missing":True}
        candidates=catalog_recipes([raw],data,foods,tools,[],require_stock=False)
        if not candidates: invalid("食譜內容不完整，無法保存評價快照")
        candidate={**candidates[0],"preference_key":key,
            "preference_features":item.get("preference_features") or features(item["ingredients"])}
        saved=save_recipe(s,u.id,None,candidate)
        return ok(save_rating(s,owned_recipe(s,u.id,saved["id"]),body.stars,saved["ingredients"]))

router.include_router(weekly_router)
