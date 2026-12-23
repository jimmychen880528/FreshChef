"""M7 member operations. The original shopping endpoints retain their semantics."""
from fastapi import APIRouter, Response
from .inventory_schemas import FoodName
from sqlalchemy import select
from . import shopping_live
from .auth import ok
from .ingredients import Member, Ident, create_batch
from .models import ShoppingItem
from .security import authorized, fail, invalid
from .shopping import merge_pending, owned, shopping_list
from .shopping_schemas import RestockInput, ShoppingInput

router = APIRouter(prefix="/api/v1")


@router.post("/shopping/repurchase", operation_id="m7_repurchase")
def repurchase(data: ShoppingInput, claims: Member):
    if data.checked:
        invalid("再次採買必須為待買")
    with authorized(claims) as (s,u,_):
        merge_pending(s,u.id,[data])
        return ok(shopping_list(s,u.id))


@router.get("/shopping/live-prices", operation_id="m7_price_search")
def search_prices(keyword: FoodName, claims: Member, response: Response):
    with authorized(claims):
        pass
    response.headers["Cache-Control"] = "no-store"
    return ok(shopping_live.compare(keyword))


@router.get("/shopping/items/{id}/live-prices",operation_id="m7_live_prices")
def live_prices(id:Ident,claims:Member,response:Response):
    with authorized(claims) as (s,u,_):
        name=owned(s,u.id,id).name
    # Never hold the user lock or DB transaction during external I/O.
    response.headers["Cache-Control"] = "no-store"
    return ok(dict(shopping_live.compare(name), keyword=name))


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
            ingredient=create_batch(s,u.id,{
                "name":row.name,"storage":card.storage,"stock_status":"remaining",
                "purchase_date":card.purchase_date,"expiry_date":card.expiry_date,
                "expiry_source":card.expiry_source,
            },source="shopping_restock")
            created.append(ingredient)
        for row in rows.values():
            s.delete(row)
        s.flush()
        return ok(dict(created=len(created),ingredient_ids=[r.id for r in created]))
