"""API-010～020：庫存 HTTP 介面。授權、驗證與回應包裝在這裡，規則在 domain，流程在 application。"""
from typing import Literal
from fastapi import APIRouter, Depends

from ...food_knowledge import api as food
from ...identity.api import authorized
from .schemas import IngredientCreate, IngredientPatch, Consume, Estimate, Status
from ...kernel.clock import today_tw
from ...kernel.deps import Member, Ident, QueryID, days_value, bool_query
from ...kernel.envelope import ok, message
from ...kernel.security import invalid, now
from ..application import use_cases
from ..domain.errors import BatchNotFound
from ..domain.expiry import expiry_status
from ..infrastructure.read_queries import cat_map, list_rows, pending_shopping_count
from ..infrastructure.wiring import services
from . import presenters

router = APIRouter(prefix="/api/v1")


@router.get("/dashboard", operation_id="get_dashboard")
def dashboard(claims: Member, days: int = Depends(days_value)):
    with authorized(claims) as (s, u, _):
        today = today_tw()
        rows = list_rows(s, u.id)
        states = [expiry_status(r.stock_status, r.expiry_date, today, days) for r in rows]
        expiring = sorted([r for r, st in zip(rows, states) if st == "expiring"], key=lambda r: (r.expiry_date, r.id))
        cats = cat_map(s, u.id, [r.id for r in expiring])
        pending = pending_shopping_count(s, u.id)
        return ok({"ingredient_count": len(rows), "expired_count": states.count("expired"),
                   "unknown_expiry_count": states.count("unknown"), "expiring_count": len(expiring),
                   "shopping_pending_count": pending,
                   "expiring_items": [presenters.serialize(r, cats[r.id], today, days) for r in expiring]})


@router.get("/ingredients", operation_id="get_ingredients")
def ingredients(claims: Member, days: int = Depends(days_value), status: Status | None = None,
                category_id: QueryID = None, keyword: str | None = None,
                storage: Literal["refrigerated", "frozen", "room_temperature", "unknown"] | None = None,
                sort_by: Literal["status", "category", "purchase_date", "expiry_date", "opened_date", "name"] = "status",
                order: Literal["asc", "desc"] = "asc", include_depleted: Literal["true", "false"] = "false"):
    with authorized(claims) as (s, u, _):
        rows = list_rows(s, u.id, category_id, keyword, storage, bool_query(include_depleted))
        cats = cat_map(s, u.id, [r.id for r in rows])
        today = today_tw()
        result = [presenters.serialize(r, cats[r.id], today, days) for r in rows]
        if status:
            result = [r for r in result if r["status"] == status]
        return ok(presenters.sort_rows(result, cats, sort_by, order))


@router.post("/ingredients", status_code=201, operation_id="post_ingredients")
def create(data: IngredientCreate, claims: Member):
    values = data.model_dump(exclude_unset=True)
    with authorized(claims) as (s, u, _):
        batch = use_cases.add_batch(services(s), u.id, values, today=today_tw())
        return ok(presenters.single(s, u.id, batch))


# 固定字串路由必須在 /ingredients/{id} 之前註冊。
@router.get("/ingredients/expiring", operation_id="get_ingredients_expiring")
def expiring(claims: Member, days: int = Depends(days_value)):
    with authorized(claims) as (s, u, _):
        today = today_tw()
        rows = sorted([r for r in list_rows(s, u.id) if expiry_status(r.stock_status, r.expiry_date, today, days) == "expiring"],
                      key=lambda r: (r.expiry_date, r.id))
        cats = cat_map(s, u.id, [r.id for r in rows])
        return ok([presenters.serialize(r, cats[r.id], today, days) for r in rows])


@router.get("/ingredients/categories", operation_id="get_ingredients_categories")
def categories(claims: Member, scope: Literal["all", "recognition"] = "all"):
    with authorized(claims) as (s, _, __):
        return ok(food.list_categories(s, scope))


@router.get("/ingredients/catalog", operation_id="get_ingredients_catalog")
def catalog(claims: Member, keyword: str = "", category_id: QueryID = None):
    with authorized(claims) as (s, _, __):
        if keyword and "\x00" in keyword:
            invalid("keyword 不合法")
        return ok(food.search_catalog(s, keyword, category_id))


@router.post("/ingredients/estimate-expiry", operation_id="post_ingredients_estimate_expiry")
def estimate(data: Estimate, claims: Member):
    with authorized(claims) as (s, _, __):
        result = use_cases.estimate(services(s), data.name, data.storage, data.purchase_date or today_tw(),
                                    data.opened_date, data.shelf_life)
        if result["estimated_date"] is not None:
            result["estimated_date"] = result["estimated_date"].isoformat()
        return ok(result)


@router.get("/ingredients/{id}", operation_id="get_ingredients_id")
def detail(id: Ident, claims: Member):
    with authorized(claims) as (s, u, _):
        batch = services(s).repo.get(u.id, id)
        if batch is None:
            raise BatchNotFound()
        return ok(presenters.single(s, u.id, batch))


@router.patch("/ingredients/{id}", operation_id="patch_ingredients_id")
def patch(id: Ident, data: IngredientPatch, claims: Member):
    values = data.model_dump(exclude_unset=True)
    with authorized(claims) as (s, u, _):
        batch = use_cases.patch_batch(services(s), u.id, id, values, now=now())
        return ok(presenters.single(s, u.id, batch))


@router.delete("/ingredients/{id}", operation_id="delete_ingredients_id")
def remove(id: Ident, claims: Member):
    with authorized(claims) as (s, u, _):
        use_cases.delete_batch(services(s), u.id, id, now=now())
    return message()


@router.post("/ingredients/{id}/consume", operation_id="post_ingredients_id_consume")
def consume(id: Ident, data: Consume, claims: Member):
    with authorized(claims) as (s, u, _):
        batch = use_cases.consume(services(s), u.id, id, data.stock_status)
        return ok(presenters.single(s, u.id, batch))
