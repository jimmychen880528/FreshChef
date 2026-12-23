"""API-010～020：會員隔離、日期狀態、庫存與類別關聯（SQLAlchemy ORM）。"""
from datetime import timedelta
from typing import Annotated, Literal
from fastapi import APIRouter, Depends, Query, Path
from sqlalchemy import select, delete, text, func
from .auth import ok, message, utc
from .security import Claims, authorized, require, invalid, fail, now
from .models import Ingredient, IngredientCategory, FoodCategory, FoodCatalog, FoodCatalogCategory
from .recognition_categories import OFFICIAL_CATEGORIES
from .inventory_rules import estimate_expiry as suggest_expiry, expiry_status, normalize_food_name, storage_rule, today_tw
from .inventory_schemas import IngredientCreate, IngredientPatch, PhotoIntakeBatch, Consume, Estimate, Status
from .synonyms import canonical

router=APIRouter(prefix="/api/v1")
Member=Annotated[Claims,Depends(require("user"))]
Ident=Annotated[int,Path(ge=1,lt=2**63)]
QueryID=Annotated[int|None,Query(ge=1,lt=2**63)]
STATUSES=("expired","expiring","fresh","unknown","depleted")
COLUMNS=("id","name","catalog_id","purchase_date","expiry_date","opened_date","expiry_source","batch_source","storage","notes","stock_status","updated_at","review_pending","shelf_life")

def days_value(days:int=Query(3)):
    if days not in (1,3,5): invalid("days 僅接受 1、3、5")
    return days

def bool_query(value):
    if value not in ("true","false"): invalid("布林查詢參數僅接受 true、false")
    return value=="true"

def owned(session,uid,ident,lock=False):
    stmt=select(Ingredient).where(Ingredient.id==ident,Ingredient.user_id==uid,Ingredient.deleted_at.is_(None))
    row=session.scalar(stmt.with_for_update() if lock else stmt)
    if row is None: fail(404,"NOT_FOUND","資源不存在或不可存取")
    return row

def cat_map(session,uid,ids):
    result={i:[] for i in ids}
    for start in range(0,len(ids),500):
        query=select(IngredientCategory.ingredient_id,FoodCategory.id,FoodCategory.name).join(FoodCategory,FoodCategory.id==IngredientCategory.category_id).join(Ingredient,Ingredient.id==IngredientCategory.ingredient_id).where(Ingredient.user_id==uid,Ingredient.deleted_at.is_(None),Ingredient.id.in_(ids[start:start+500])).order_by(FoodCategory.id)
        for ident,cid,name in session.execute(query):
            result[ident].append((cid,name))
    return result

def serialize(row,cats,today,days=3):
    result={k:getattr(row,k) for k in COLUMNS}
    result["category_ids"]=[i for i,_ in cats]
    result["status"]=expiry_status(row.stock_status,row.expiry_date,today,days)
    result["updated_at"]=utc(row.updated_at)
    for k in ("purchase_date","expiry_date","opened_date"):
        result[k]=result[k].isoformat() if result[k] else None
    result["notes"]=row.notes or ""
    return result

def single(session,uid,row):
    return serialize(row,cat_map(session,uid,[row.id])[row.id],today_tw())

def checked_refs(session,data,existing=()):
    if data.get("catalog_id") is not None:
        if session.scalar(select(FoodCatalog.id).where(FoodCatalog.id==data["catalog_id"]).with_for_update(read=True)) is None:
            invalid("catalog_id 不存在")
    for cid in data.get("category_ids",[]):
        row=session.scalar(select(FoodCategory).where(FoodCategory.id==cid).with_for_update(read=True))
        if row is None or (not row.active and cid not in existing):
            invalid("分類不存在或已停用")

def replace_cats(session,row,ids):
    # row 已在同一交易內依會員 ID 鎖定，關聯僅對該食材修改。
    session.execute(delete(IngredientCategory).where(IngredientCategory.ingredient_id==row.id))
    session.add_all([IngredientCategory(ingredient_id=row.id,category_id=i) for i in ids])

def list_rows(session,uid,category=None,keyword=None,storage=None,include=False):
    q=select(Ingredient).where(Ingredient.user_id==uid,Ingredient.deleted_at.is_(None))
    if not include: q=q.where(Ingredient.stock_status=="remaining")
    if category is not None:
        q=q.where(select(IngredientCategory.ingredient_id).where(IngredientCategory.ingredient_id==Ingredient.id,IngredientCategory.category_id==category).exists())
    if keyword:
        if "\x00" in keyword: invalid("keyword 不合法")
        q=q.where(func.strpos(func.lower(Ingredient.name),keyword.lower())>0)
    if storage=="unknown": q=q.where(Ingredient.storage.is_(None))
    elif storage is not None: q=q.where(Ingredient.storage==storage)
    return list(session.scalars(q.order_by(Ingredient.id)))

def sort_rows(rows,cats,sort_by,order):
    def value(row):
        if sort_by=="category": return min((n for _,n in cats[row["id"]]),default=None)
        if sort_by=="status": return STATUSES.index(row["status"])
        return row[sort_by]
    return sorted([r for r in rows if value(r) is not None],key=value,reverse=order=="desc")+[r for r in rows if value(r) is None]

def estimate_values(name,storage,purchase_date,opened_date=None,shelf_life=None):
    rule=storage_rule(name)
    chosen_storage=storage or (rule["storage"] if rule else None)
    return suggest_expiry(name,chosen_storage,purchase_date,opened_date,shelf_life)

def create_batch(session,uid,values,source="confirmed_intake",*,estimate_missing=None):
    """Create one stock batch through the M3-owned inventory path."""
    values=dict(values)
    shelf_life=values.get("shelf_life")
    normalized_name=normalize_food_name(values["name"])
    canonical_name=canonical(normalized_name)
    if canonical_name!=normalized_name and values.get("expiry_date") is None:
        # An alias recognized from intake must not create a second stock entry
        # when its canonical food is already present. An explicitly supplied
        # expiry identifies a separate batch and must always be retained.
        existing=list(session.scalars(select(Ingredient).where(
            Ingredient.user_id==uid,Ingredient.deleted_at.is_(None),
            Ingredient.stock_status=="remaining").order_by(Ingredient.expiry_date,Ingredient.id)))
        match=next((row for row in existing if canonical(row.name)==canonical_name),None)
        if match is not None:
            return match
    if values.get("purchase_date") is None:
        values["purchase_date"]=today_tw()
    if values.get("storage") is None and estimate_missing is not False:
        rule=storage_rule(values["name"])
        if rule is not None:
            values["storage"]=rule["storage"]
    should_estimate = estimate_missing is not False
    if values.get("expiry_date") is None and should_estimate:
        try:
            suggestion=estimate_values(values["name"],values.get("storage"),values["purchase_date"],
                                       values.get("opened_date"),shelf_life)
        except OverflowError:
            invalid("估算日期超出範圍")
        values["expiry_date"]=suggestion["estimated_date"]
        values["expiry_source"]="estimated" if suggestion["estimated_date"] else "unknown"
    elif (estimate_missing is not False and values.get("expiry_date") is not None
          and values.get("expiry_source","unknown")=="unknown"):
        values["expiry_source"]="label"
    checked_refs(session,values)
    categories=values.pop("category_ids",[])
    row=Ingredient(user_id=uid,batch_source=source,**values)
    session.add(row)
    session.flush()
    replace_cats(session,row,categories)
    session.flush()
    session.refresh(row)
    return row

def remaining_batches(session,uid,include_expired=True,today=None):
    today=today or today_tw()
    rows=list(session.scalars(select(Ingredient).where(
        Ingredient.user_id==uid,Ingredient.deleted_at.is_(None),Ingredient.stock_status=="remaining"
    )))
    if not include_expired:
        rows=[row for row in rows if row.expiry_date is None or row.expiry_date>=today]
    return sorted(rows,key=lambda row:(row.expiry_date is None,row.expiry_date or today,row.id))

def priority_items(session,uid,days=3,today=None):
    today=today or today_tw()
    cutoff=today+timedelta(days=days)
    return [row for row in remaining_batches(session,uid,include_expired=False,today=today)
            if row.expiry_date is not None and row.expiry_date<=cutoff]

def change_stock_status(session,row,new,cooking_id=None,log_noop=False):
    old=row.stock_status
    if old!=new or log_noop:
        session.execute(text("INSERT INTO ingredient_usage_logs(user_id,ingredient_id,cooking_id,before_status,after_status) VALUES (:uid,:id,:cid,:old,:new)"),
                        {"uid":row.user_id,"id":row.id,"cid":cooking_id,"old":old,"new":new})
    if old!=new:
        row.stock_status=new

@router.get("/dashboard",operation_id="get_dashboard")
def dashboard(claims:Member,days:int=Depends(days_value)):
    with authorized(claims) as (s,u,_):
        today=today_tw()
        rows=list_rows(s,u.id)
        states=[expiry_status(r.stock_status,r.expiry_date,today,days) for r in rows]
        expiring=sorted([r for r,st in zip(rows,states) if st=="expiring"],key=lambda r:(r.expiry_date,r.id))
        cats=cat_map(s,u.id,[r.id for r in expiring])
        pending=s.scalar(text("SELECT count(*) FROM shopping_items WHERE user_id=:uid AND checked=FALSE"),{"uid":u.id})
        return ok({"ingredient_count":len(rows),"expired_count":states.count("expired"),"unknown_expiry_count":states.count("unknown"),"expiring_count":len(expiring),"shopping_pending_count":pending,"expiring_items":[serialize(r,cats[r.id],today,days) for r in expiring]})

@router.get("/ingredients",operation_id="get_ingredients")
def ingredients(claims:Member,days:int=Depends(days_value),status:Status|None=None,category_id:QueryID=None,keyword:str|None=None,storage:Literal["refrigerated","frozen","room_temperature","unknown"]|None=None,sort_by:Literal["status","category","purchase_date","expiry_date","opened_date","name"]="status",order:Literal["asc","desc"]="asc",include_depleted:Literal["true","false"]="false"):
    with authorized(claims) as (s,u,_):
        rows=list_rows(s,u.id,category_id,keyword,storage,bool_query(include_depleted))
        cats=cat_map(s,u.id,[r.id for r in rows])
        today=today_tw()
        result=[serialize(r,cats[r.id],today,days) for r in rows]
        if status: result=[r for r in result if r["status"]==status]
        return ok(sort_rows(result,cats,sort_by,order))

@router.post("/ingredients",status_code=201,operation_id="post_ingredients")
def create(data:IngredientCreate,claims:Member):
    values=data.model_dump(exclude_unset=True)
    with authorized(claims) as (s,u,_):
        row=create_batch(s,u.id,values)
        return ok(single(s,u.id,row))

# Each confirmed photo page is one transaction; errors roll back the whole page.
@router.post("/ingredients/photo-intake",status_code=201,operation_id="post_ingredients_photo_intake")
def photo_intake(data:PhotoIntakeBatch,claims:Member):
    with authorized(claims) as (s,u,_):
        result=[]
        for item in data.items:
            values=item.model_dump()
            estimate_missing=values.pop("estimate_expiry")
            values["review_pending"]=True
            values["expiry_source"]="label" if item.expiry_date and estimate_missing is not False else "unknown"
            # 新確認頁的 M3 日期由伺服器重算，沿用庫存既有 estimated 標記。
            if estimate_missing is None:
                estimate_missing=bool(values.get("shelf_life"))
            row=create_batch(s,u.id,values,estimate_missing=estimate_missing)
            result.append(single(s,u.id,row))
        return ok(result)

# 固定字串路由必須在 /ingredients/{id} 之前註冊。
@router.get("/ingredients/expiring",operation_id="get_ingredients_expiring")
def expiring(claims:Member,days:int=Depends(days_value)):
    with authorized(claims) as (s,u,_):
        today=today_tw()
        rows=sorted([r for r in list_rows(s,u.id) if expiry_status(r.stock_status,r.expiry_date,today,days)=="expiring"],key=lambda r:(r.expiry_date,r.id))
        cats=cat_map(s,u.id,[r.id for r in rows])
        return ok([serialize(r,cats[r.id],today,days) for r in rows])

@router.get("/ingredients/categories",operation_id="get_ingredients_categories")
def categories(claims:Member, scope:Literal["all","recognition"]="all"):
    with authorized(claims) as (s,_,__):
        query = select(FoodCategory).where(FoodCategory.active.is_(True)).order_by(FoodCategory.id)
        rows = list(s.scalars(query))
        if scope == "recognition":
            by_name = {row.name: row for row in rows}
            rows = [by_name[name] for name in OFFICIAL_CATEGORIES if name in by_name]
        return ok([{"id":row.id,"name":row.name,"active":row.active} for row in rows])

@router.get("/ingredients/catalog",operation_id="get_ingredients_catalog")
def catalog(claims:Member,keyword:str="",category_id:QueryID=None):
    with authorized(claims) as (s,_,__):
        q=select(FoodCatalog)
        if keyword:
            if "\x00" in keyword: invalid("keyword 不合法")
            clean=keyword.strip()
            normalized=canonical(clean)
            if normalized!=clean.casefold():
                q=q.where(func.lower(FoodCatalog.name)==normalized.lower())
            else:
                q=q.where(func.strpos(func.lower(FoodCatalog.name),clean.lower())>0)
        if category_id is not None:
            q=q.where(select(FoodCatalogCategory.catalog_id).join(FoodCategory,FoodCategory.id==FoodCatalogCategory.category_id).where(FoodCatalogCategory.catalog_id==FoodCatalog.id,FoodCategory.id==category_id,FoodCategory.active.is_(True)).exists())
        items=[]
        for row in s.scalars(q.order_by(FoodCatalog.id)):
            ids=list(s.scalars(select(FoodCategory.id).join(FoodCatalogCategory,FoodCategory.id==FoodCatalogCategory.category_id).where(FoodCatalogCategory.catalog_id==row.id,FoodCategory.active.is_(True)).order_by(FoodCategory.id)))
            item={"id":row.id,"name":row.name,"category_ids":ids}
            if row.default_unit is not None: item["default_unit"]=row.default_unit
            items.append(item)
        return ok(items)

@router.post("/ingredients/estimate-expiry",operation_id="post_ingredients_estimate_expiry")
def estimate(data:Estimate,claims:Member):
    with authorized(claims):
        result=estimate_values(data.name,data.storage,data.purchase_date or today_tw(),data.opened_date,data.shelf_life)
        if result["estimated_date"] is not None:
            result["estimated_date"]=result["estimated_date"].isoformat()
        return ok(result)

@router.get("/ingredients/{id}",operation_id="get_ingredients_id")
def detail(id:Ident,claims:Member):
    with authorized(claims) as (s,u,_): return ok(single(s,u.id,owned(s,u.id,id)))

def transition(s,row,new,code):
    if row.stock_status=="depleted" and new=="remaining":
        fail(code,"CONFLICT" if code==409 else "VALIDATION_ERROR","已用完不可恢復有剩餘，請新增食材")
    change_stock_status(s,row,new)

@router.patch("/ingredients/{id}",operation_id="patch_ingredients_id")
def patch(id:Ident,data:IngredientPatch,claims:Member):
    values=data.model_dump(exclude_unset=True)
    with authorized(claims) as (s,u,_):
        row=owned(s,u.id,id,True)
        existing=[i for i,_ in cat_map(s,u.id,[id])[id]]
        checked_refs(s,values,existing)
        cats=values.pop("category_ids",None)
        if "stock_status" in values: transition(s,row,values.pop("stock_status"),400)
        for k,v in values.items():
            if getattr(row,k)!=v: setattr(row,k,v)
        if cats is not None and cats!=existing:
            replace_cats(s,row,cats)
            row.updated_at=now()
        s.flush();s.refresh(row)
        return ok(single(s,u.id,row))

@router.delete("/ingredients/{id}",operation_id="delete_ingredients_id")
def remove(id:Ident,claims:Member):
    with authorized(claims) as (s,u,_): owned(s,u.id,id,True).deleted_at=now()
    return message()

@router.post("/ingredients/{id}/consume",operation_id="post_ingredients_id_consume")
def consume(id:Ident,data:Consume,claims:Member):
    with authorized(claims) as (s,u,_):
        row=owned(s,u.id,id,True)
        transition(s,row,data.stock_status,409)
        s.flush();s.refresh(row)
        return ok(single(s,u.id,row))
