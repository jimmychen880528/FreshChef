"""W2 drafts are signed snapshots. Only confirmation writes a plan."""
from datetime import date, timedelta
from decimal import Decimal
import hashlib
import hmac
import json
import time
import os
from .weekly_catalog import canonical, load_catalog
from .weekly_preferences import weekly_profile, blocked
from .recipe_rules import conflict
from .weekly_stock import fridge, applied
from .weekly_prices import live_prices

from fastapi import APIRouter
from pydantic import Field, field_validator
from sqlalchemy import delete, select

from .auth import ok
from .ingredients import Member
from .inventory_rules import today_tw
from .inventory_schemas import StrictBody
from .llm_client import get_llm_client, LLMError
from .meal_plan_rules import build_plan, reprice, BudgetShortfall, NoFeasiblePlan
from .meal_plan_schemas import MealPlanInput
from .models import Ingredient, Kitchenware, UserKitchenware, WeeklyMealDay, WeeklyMealPlan
from .prices import get_offers
from .recipes import restrictions_for
from .security import authorized, fail, key

router = APIRouter()
GROUPS = {
    "蔬菜": {"菠菜", "小白菜", "絲瓜", "地瓜葉", "茄子", "白花椰菜", "青江菜", "芹菜", "青椒", "甜椒", "玉米筍", "黑木耳", "金針菇", "小黃瓜", "白蘿蔔", "香菇", "杏鮑菇", "洋蔥", "青花菜", "牛番茄", "高麗菜", "紅蘿蔔"},
    "蛋白質": {"豬肉絲", "豬絞肉", "雞胸肉", "板豆腐", "雞蛋", "雞腿肉", "豆腐", "豬肉"},
    "主食": {"地瓜", "白米", "白飯"},
}


class Draft(MealPlanInput):
    week_start: str
    exclude: bool = False
    preferences: bool = False

    @field_validator("week_start")
    @classmethod
    def monday(cls, value):
        start = date.fromisoformat(value)
        if start.weekday() or start > date.max - timedelta(days=6):
            raise ValueError("請選擇週一")
        return start.isoformat()


class Confirmation(StrictBody):
    snapshot: str = Field(max_length=100000)
    signature: str = Field(pattern="^[0-9a-f]{64}$")


def signature(snapshot):
    return hmac.new(key().encode(), b"m6-draft:"+snapshot.encode(), hashlib.sha256).hexdigest()


def weekly_restrictions(session, uid, exclude_dislikes):
    return [r for r in restrictions_for(session, uid)
            if exclude_dislikes or r["kind"] in {"allergen", "avoid"}]


def arrange(days, urgent, preferences, client, *, preserve_order=False):
    mode = "規則排程"
    if client:
        try:
            result = client.chat_json(
                '安排七晚晚餐，優先使用即期食材。只回傳 JSON {"order":[0,1,2,3,4,5,6]}，每個索引一次。',
                {"meals": [d["title"] for d in days], "expiring": urgent, "preferences": preferences})
            order = result.get("order") if isinstance(result, dict) else None
            if (isinstance(order, list) and all(type(i) is int for i in order)
                    and sorted(order) == list(range(7))):
                days = [days[i] for i in order]
                mode = "AI 排程"
        except LLMError:
            pass
    remaining = list(days)
    result = []
    pending = list(urgent)
    while remaining:
        def rank(meal):
            names = {item["name"] for item in meal["ingredients"]}
            repeat = bool(result and meal.get("main_group") and
                          meal["main_group"] == result[-1].get("main_group"))
            return tuple(name not in names for name in pending), repeat
        day = remaining[0] if preserve_order else min(remaining, key=rank)
        remaining.remove(day)
        names = {item["name"] for item in day["ingredients"]}
        day["fresh"] = [name for name in pending if name in names]
        pending = [name for name in pending if name not in names]
        day["missing_groups"] = [k for k, group in GROUPS.items() if not names & group]
        day["day"] = len(result)+1
        result.append(day)
    return result, mode


def price_inputs(session):
    if os.getenv("M6_MARKET_CACHE"):
        offers = live_prices()
        if not offers:
            fail(503, "PRICE_PENDING", "正在更新賣場價格，暫無可用報價，請稍後再試。")
        return offers, load_catalog(session, offers)
    offers = get_offers(session)
    return offers, load_catalog(session, offers, os.getenv("M6_LOCAL_DEMO") == "1")


@router.post("/meal-plans/draft")
def draft(data: Draft, claims: Member):
    start = date.fromisoformat(data.week_start)
    with authorized(claims) as (s, user, _):
        uid = user.id
        tools = set(s.scalars(select(Kitchenware.name).join(UserKitchenware)
                              .where(UserKitchenware.user_id == uid, Kitchenware.active.is_(True))))
        restrictions = weekly_restrictions(s, uid, data.exclude)
        preferences = weekly_profile(s, uid, data.preferences)
        urgent = list(dict.fromkeys(s.scalars(select(Ingredient.name).where(
            Ingredient.user_id == uid, Ingredient.deleted_at.is_(None),
            Ingredient.stock_status == "remaining",
            Ingredient.expiry_date.between(max(start, today_tw()), start+timedelta(days=6))
        ).order_by(Ingredient.expiry_date, Ingredient.id))))
        stock = fridge(s, uid, start, today_tw())
        offers, catalog = price_inputs(s)
    urgent = list(dict.fromkeys(canonical(name) for name in urgent))
    args = data.budget, data.people, tools, restrictions, offers
    try:
        total, days, purchases = build_plan(*args, urgent=urgent, catalog=catalog, stock=stock, week=start, profile=preferences)
    except BudgetShortfall as error:
        if error.affordable is not None:
            fail(422, "LOW_BUDGET", f"{error}。目前預算可安排 {error.affordable} 天。")
        for count in range(6, 0, -1):
            try:
                build_plan(*args, count=count, catalog=catalog, stock=stock, urgent=urgent, week=start, profile=preferences)
                break
            except NoFeasiblePlan:
                continue
        else:
            count = 0
        fail(422, "LOW_BUDGET", f"{error}。目前預算可安排 {count} 天。")
    except NoFeasiblePlan as error:
        fail(422, "NO_FEASIBLE_PLAN", str(error))
    original = list(days)
    # Send only selected dish names in preference order, never the member rating history.
    preferred = None
    if data.preferences and preferences.stars:
        def score(day):
            return preferences.score(day["preference_key"], day["preference_features"])
        preferred = [d["title"] for d in sorted(days, key=score, reverse=True) if score(d) > 0]
    days, mode = arrange(days, urgent, preferred, get_llm_client())
    if stock and applied(original, stock) != applied(days, stock):
        # An AI reorder may move a meal past the last usable day of a batch.
        cost = reprice(days, offers, stock, data.budget)
        if cost and cost[0] <= data.budget:
            total, purchases = cost
        else:
            days, mode = arrange(original, urgent, None, None, preserve_order=True)
    plan = dict(user_id=uid, week_start=data.week_start, people=data.people,
                budget=float(data.budget), estimated_total=int(total), scope="dinner",
                days=days, purchases=purchases)
    return preview(plan, mode, data.exclude, bool(data.preferences and preferences.stars), data.preferences)


def preview(plan, mode, exclude, available, enabled):
    snapshot = json.dumps({"expires": int(time.time())+1800, "plan": plan, "mode": mode,
                           "exclude": exclude, "available": available, "enabled": enabled}, ensure_ascii=False)
    return ok(dict(plan=plan, mode=mode, preference_available=available,
                   snapshot=snapshot, signature=signature(snapshot)))


def verified(data, uid):
    if not hmac.compare_digest(signature(data.snapshot), data.signature):
        fail(400, "INVALID_DRAFT", "草稿無效，請重新排週")
    payload = json.loads(data.snapshot)
    if payload["plan"]["user_id"] != uid or payload["expires"] <= time.time():
        fail(400, "INVALID_DRAFT", "草稿已失效，請重新排週")
    return payload


class Swap(Confirmation):
    day: int = Field(ge=1, le=7)


@router.post("/meal-plans/swap")
def swap(data: Swap, claims: Member):
    with authorized(claims) as (s, user, _):
        payload = verified(data, user.id)
        plan = payload["plan"]
        enabled = payload.get("enabled", payload["available"])
        profile = weekly_profile(s, user.id, enabled)
        stock = fridge(s, user.id, date.fromisoformat(plan["week_start"]), today_tw())
        tools = set(s.scalars(select(Kitchenware.name).join(UserKitchenware)
                              .where(UserKitchenware.user_id == user.id, Kitchenware.active.is_(True))))
        restrictions = weekly_restrictions(s, user.id, payload["exclude"])
        offers, catalog = price_inputs(s)
    days = plan["days"]
    old = days[data.day-1]
    previous = old.get("replaced", [])
    fixed = [d["title"] for d in days if d["day"] != data.day]
    try:
        total, choices, purchases = build_plan(
            Decimal(str(plan["budget"])), plan["people"], tools, restrictions, offers,
            catalog=catalog, stock=stock, swap_day=data.day, profile=profile, previous=previous, fixed=fixed, skip=old["title"], urgent=old["fresh"])
    except NoFeasiblePlan as error:
        fail(422, "NO_SWAP", f"換菜失敗，保留原草稿。{error}")
    replacement = arrange(choices, old["fresh"], None, None)[0][0]
    replacement["day"] = data.day
    replacement["replaced"] = [name for name in previous if name != old["title"]][-15:] + [old["title"]]
    days[data.day-1] = replacement
    plan.update(estimated_total=int(total), purchases=purchases)
    return preview(plan, payload["mode"], payload["exclude"], bool(enabled and profile.stars), enabled)


PLAN_LIMIT = 30


def trim_plan_history(session, user_id):
    # Both creation paths hold the member row lock until this transaction commits.
    expired = (select(WeeklyMealPlan.id)
               .where(WeeklyMealPlan.user_id == user_id)
               .order_by(WeeklyMealPlan.created_at.desc(), WeeklyMealPlan.id.desc())
               .offset(PLAN_LIMIT))
    session.execute(delete(WeeklyMealPlan).where(
        WeeklyMealPlan.user_id == user_id, WeeklyMealPlan.id.in_(expired)
    ).execution_options(synchronize_session=False))


@router.post("/meal-plans/confirm", status_code=201)
def confirm(data: Confirmation, claims: Member):
    with authorized(claims) as (s, user, _):
        payload = verified(data, user.id)
        plan = payload["plan"]
        # authorized holds the user row lock through commit, including retries.
        existing = s.scalar(select(WeeklyMealPlan.id).where(
            WeeklyMealPlan.user_id == user.id, WeeklyMealPlan.draft_signature == data.signature))
        if existing is not None:
            return ok({"id": existing})
        profile = weekly_profile(s, user.id, False)
        restrictions = weekly_restrictions(s, user.id, payload["exclude"])
        for day in plan["days"]:
            texts = [day["title"], *day["steps"], *(i["name"] for i in day["ingredients"])]
            if blocked(profile, day.get("preference_key"), day["title"]) or conflict(texts, restrictions):
                fail(422, "PLAN_CHANGED", "評價或家庭限制已變更，請重新產生草稿。")
        row = WeeklyMealPlan(**plan, draft_signature=data.signature)
        s.add(row)
        s.flush()
        s.add_all(WeeklyMealDay(plan_id=row.id, day=d["day"], meal=d) for d in row.days)
        s.flush()
        trim_plan_history(s, user.id)
        return ok({"id": row.id})


@router.get("/meal-plans/week/{start}")
def by_week(start: date, claims: Member):
    with authorized(claims) as (s, user, _):
        ident = s.scalar(select(WeeklyMealPlan.id).where(
            WeeklyMealPlan.user_id == user.id, WeeklyMealPlan.week_start == start
        ).order_by(WeeklyMealPlan.created_at.desc(), WeeklyMealPlan.id.desc()).limit(1))
        return ok({"id": ident})

@router.get("/meal-plans")
def history(claims: Member):
    with authorized(claims) as (s, user, _):
        query = (select(WeeklyMealPlan.id, WeeklyMealPlan.week_start, WeeklyMealPlan.created_at,
                        WeeklyMealPlan.people, WeeklyMealPlan.budget)
                 .where(WeeklyMealPlan.user_id == user.id)
                 .order_by(WeeklyMealPlan.created_at.desc(), WeeklyMealPlan.id.desc())
                 .limit(PLAN_LIMIT))
        return ok([dict(id=row.id, week_start=row.week_start, created_at=row.created_at,
                        people=row.people, budget=float(row.budget)) for row in s.execute(query)])
