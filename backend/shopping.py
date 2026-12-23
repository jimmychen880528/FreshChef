"""API-030～033、040；每次操作鎖定本人會員，且不影響庫存。"""
from fastapi import APIRouter
from sqlalchemy import select
from .auth import ok,message
from .security import authorized,invalid,fail
from .ingredients import Member,Ident
from .models import ShoppingItem,Recipe,RecipeIngredient
from .shopping_schemas import ShoppingInput,ShoppingPatch,ShoppingFromRecipe
from .synonyms import canonical

router=APIRouter(prefix="/api/v1")

def serialize(row):
    return dict(id=row.id,name=row.name,quantity=float(row.quantity),unit=row.unit,checked=row.checked)

def shopping_list(s,uid):
    return [serialize(r) for r in s.scalars(select(ShoppingItem).where(ShoppingItem.user_id==uid).order_by(ShoppingItem.id))]

def owned(s,uid,ident):
    row=s.scalar(select(ShoppingItem).where(ShoppingItem.id==ident,ShoppingItem.user_id==uid).with_for_update())
    if row is None: fail(404,"NOT_FOUND","資源不存在或不可存取")
    return row

@router.get("/shopping/items",operation_id="get_shopping_items")
def list_items(claims:Member):
    with authorized(claims) as (s,u,_):return ok(shopping_list(s,u.id))

@router.post("/shopping/items",status_code=201,operation_id="post_shopping_items")
def create_item(data:ShoppingInput,claims:Member):
    with authorized(claims) as (s,u,_):
        row=ShoppingItem(user_id=u.id,**data.model_dump())
        s.add(row);s.flush();return ok(serialize(row))

@router.patch("/shopping/items/{id}",operation_id="patch_shopping_items_id")
def patch_item(id:Ident,data:ShoppingPatch,claims:Member):
    values=data.model_dump(exclude_unset=True)
    with authorized(claims) as (s,u,_):
        row=owned(s,u.id,id)
        for k,v in values.items():
            if getattr(row,k)!=v:setattr(row,k,v)
        s.flush();return ok(serialize(row))

@router.delete("/shopping/items/{id}",operation_id="delete_shopping_items_id")
def delete_item(id:Ident,claims:Member):
    with authorized(claims) as (s,u,_):s.delete(owned(s,u.id,id))
    return message()

def merge_pending(s,uid,items):
    """取同義名稱與單位的待買項目最大需求，不累加、不改已買。"""
    wanted={}
    for item in items:
        key=(canonical(item.name),item.unit)
        wanted[key]=max(wanted.get(key,0),item.quantity)
    rows=list(s.scalars(select(ShoppingItem).where(ShoppingItem.user_id==uid,
        ShoppingItem.checked.is_(False)).order_by(ShoppingItem.quantity.desc(),ShoppingItem.id).with_for_update()))
    for (name,unit),qty in wanted.items():
        row=next((candidate for candidate in rows
                  if candidate.unit==unit and canonical(candidate.name)==name),None)
        if row is None:
            row=ShoppingItem(user_id=uid,name=name,unit=unit,quantity=qty,checked=False)
            s.add(row)
            rows.append(row)
        elif row.quantity<qty:
            row.quantity=qty
    s.flush()

@router.post("/shopping/from-recipe",operation_id="post_shopping_from_recipe")
def from_recipe(data:ShoppingFromRecipe,claims:Member):
    with authorized(claims) as (s,u,_):
        recipe=s.scalar(select(Recipe.id).where(Recipe.id==data.recipe_id,Recipe.user_id==u.id).with_for_update())
        if recipe is None:fail(404,"NOT_FOUND","食譜不存在或不可存取")
        missing={(canonical(name),unit) for name,unit in s.execute(select(RecipeIngredient.name,RecipeIngredient.unit).where(
            RecipeIngredient.user_id==u.id,RecipeIngredient.recipe_id==recipe,RecipeIngredient.available.is_(False)))}
        # 驗證整批，僅接受已保存的缺料名稱及單位，數量由使用者確認。
        if any((canonical(x.name),x.unit) not in missing for x in data.items):
            invalid("採買項目不在此食譜缺料清單")
        merge_pending(s,u.id,data.items)
        return ok(shopping_list(s,u.id))
