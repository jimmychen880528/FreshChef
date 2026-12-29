"""M7 member operations. The original shopping endpoints retain their semantics."""
from fastapi import APIRouter, Request, Response
from ..kernel.schemas import FoodName
from sqlalchemy import select
from ..pricing import api as pricing
from ..kernel.envelope import ok
from ..kernel.deps import Member, Ident
from ..kernel.ratelimit import rate
from ..inventory import api as inventory
from .models import ShoppingItem
from ..kernel.errors import fail
from ..kernel.security import invalid
from ..identity.api import authorized
from .router import merge_pending, owned, shopping_list
from .schemas import RestockInput, ShoppingInput

router = APIRouter(prefix="/api/v1")
# Real fetches (cache misses) per member per minute; repeats served from cache are not counted.
LIVE_FETCHES_PER_MINUTE = 20


def limited_compare(request, user_id, name):
    return pricing.compare_cached(
        name, before_fetch=lambda: rate(request, "live_prices", str(user_id), LIVE_FETCHES_PER_MINUTE))


@router.post("/shopping/repurchase", operation_id="m7_repurchase")
def repurchase(data: ShoppingInput, claims: Member):
    if data.checked:
        invalid("再次採買必須為待買")
    with authorized(claims) as (s,u,_):
        merge_pending(s,u.id,[data])
        return ok(shopping_list(s,u.id))


@router.get("/shopping/live-prices", operation_id="m7_price_search")
def search_prices(keyword: FoodName, claims: Member, request: Request, response: Response):
    with authorized(claims) as (_, u, _):
        user_id = u.id
    response.headers["Cache-Control"] = "no-store"
    return ok(limited_compare(request, user_id, keyword))


@router.get("/shopping/items/{id}/live-prices",operation_id="m7_live_prices")
def live_prices(id:Ident,claims:Member,request:Request,response:Response):
    with authorized(claims) as (s,u,_):
        name=owned(s,u.id,id).name
        user_id=u.id
    # Never hold the user lock or DB transaction during external I/O.
    response.headers["Cache-Control"] = "no-store"
    return ok(dict(limited_compare(request, user_id, name), keyword=name))


@router.post("/shopping/restock",status_code=201,operation_id="m7_restock")
def restock(data:RestockInput,claims:Member):
    with authorized(claims) as (s,u,_):
        ids=[card.item_id for card in data.items]+data.remove_pending
        rows={r.id:r for r in s.scalars(select(ShoppingItem).where(
            ShoppingItem.user_id==u.id,ShoppingItem.id.in_(ids)
        ).order_by(ShoppingItem.id).with_for_update())}
        if len(rows)!=len(ids):
            fail(404,"NOT_FOUND","採買項目已失效或不可存取")
        if any(rows[k].checked for k in data.remove_pending):
            invalid("採買狀態已改變，請重新確認")
        created=[]
        for card in data.items:
            row=rows[card.item_id]
            if not row.checked or row.name!=card.name:
                invalid("採買項目已修改或尚未勾選")
            ingredient=inventory.add_batch(s,u.id,{
                "name":row.name,"storage":card.storage,"stock_status":"remaining",
                "purchase_date":card.purchase_date,"expiry_date":card.expiry_date,
                "expiry_source":card.expiry_source,
            },source="shopping_restock")
            created.append(ingredient)
        for row in rows.values():
            s.delete(row)
        s.flush()
        return ok(dict(created=len(created),ingredient_ids=[r.id for r in created]))
