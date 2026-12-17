"""API-010～020：會員隔離、日期狀態、庫存與類別關聯（SQLAlchemy ORM）。"""
from typing import Annotated, Literal
from fastapi import APIRouter, Depends, Query, Path
from sqlalchemy import select, delete, text, func
from .auth import ok, message, utc
from .security import Claims, authorized, require, invalid, fail, now
from .models import Ingredient, IngredientCategory, FoodCategory, FoodCatalog, FoodCatalogCategory
from .inventory_rules import expiry_status,today_tw,stock_transition,expiry_level,EXPIRY_LEVELS,waste_summary,ending
from .inventory_schemas import IngredientCreate, IngredientPatch, Consume, Estimate, Status
from .models import ShelfLifeRule
from .recipe_rules import norm
from .shelf_life_rules import estimate_expiry, lookup_tip, no_rule

router=APIRouter(prefix="/api/v1")
Member=Annotated[Claims,Depends(require("user"))]
Ident=Annotated[int,Path(ge=1,lt=2**63)]
QueryID=Annotated[int|None,Query(ge=1,lt=2**63)]
STATUSES=("expired","expiring","fresh","unknown","depleted")
COLUMNS=("id","name","catalog_id","purchase_date","expiry_date","opened_date","expiry_source","storage","notes","stock_status","updated_at")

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
    # W1 擴充（選填欄位）：更細的到期分級與剩餘天數，舊用戶端可直接忽略。
    level,days_left=expiry_level(row.stock_status,row.expiry_date,today)
    result["expiry_level"]=level
    result["expiry_level_label"]=EXPIRY_LEVELS[level]
    result["days_left"]=days_left
    result["updated_at"]=utc(row.updated_at)
    for k in ("purchase_date","expiry_date","opened_date"):
        result[k]=result[k].isoformat() if result[k] else None
    result["notes"]=row.notes or ""
    # 擴充欄位：數量以 JSON 數字回傳（不是字串）；未記錄為 null。
    result["quantity"]=float(row.quantity) if row.quantity is not None else None
    result["unit"]=row.unit
    return result

def load_rules(session,storage=None):
    """每次請求只讀一次規則表；規則表很小，直接整批載入。"""
    q=select(ShelfLifeRule)
    if storage is not None: q=q.where(ShelfLifeRule.storage==storage)
    return [{"id":r.id,"food_name":r.food_name,"category_id":r.category_id,"storage":r.storage,
             "opened":r.opened,"days_min":r.days_min,"tip":r.tip,"source_name":r.source_name}
            for r in session.scalars(q)]

def tips_for(session,rows,cats):
    """到期提醒的保鮮建議：品名 → 目錄品項（catalog_id）的分類 → 食材本身的分類。查不到為 None。"""
    rules=load_rules(session) if rows else []
    if not rules: return {r.id:None for r in rows}
    by_catalog={}
    catalog_ids={r.catalog_id for r in rows if r.catalog_id is not None}
    if catalog_ids:
        for cid,cat in session.execute(select(FoodCatalogCategory.catalog_id,FoodCatalogCategory.category_id)
                                       .where(FoodCatalogCategory.catalog_id.in_(catalog_ids))):
            by_catalog.setdefault(cid,[]).append(cat)
    return {r.id:lookup_tip(rules,r.name,r.storage,r.opened_date is not None,by_catalog.get(r.catalog_id,[]),
                            [i for i,_ in cats.get(r.id,[])]) for r in rows}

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

@router.get("/dashboard",operation_id="get_dashboard")
def dashboard(claims:Member,days:int=Depends(days_value)):
    with authorized(claims) as (s,u,_):
        today=today_tw()
        rows=list_rows(s,u.id)
        states=[expiry_status(r.stock_status,r.expiry_date,today,days) for r in rows]
        expiring=sorted([r for r,st in zip(rows,states) if st=="expiring"],key=lambda r:(r.expiry_date,r.id))
        cats=cat_map(s,u.id,[r.id for r in expiring])
        tips=tips_for(s,expiring,cats)
        pending=s.scalar(text("SELECT count(*) FROM shopping_items WHERE user_id=:uid AND checked=FALSE"),{"uid":u.id})
        return ok({"ingredient_count":len(rows),"expired_count":states.count("expired"),"unknown_expiry_count":states.count("unknown"),"expiring_count":len(expiring),"shopping_pending_count":pending,"expiring_items":[{**serialize(r,cats[r.id],today,days),"tip":tips[r.id]} for r in expiring]})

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
        checked_refs(s,values)
        cats=values.pop("category_ids",[])
        row=Ingredient(user_id=u.id,**values)
        s.add(row);s.flush()
        replace_cats(s,row,cats)
        s.flush();s.refresh(row)
        return ok(single(s,u.id,row))

# 固定字串路由必須在 /ingredients/{id} 之前註冊。
@router.get("/ingredients/expiring",operation_id="get_ingredients_expiring")
def expiring(claims:Member,days:int=Depends(days_value)):
    with authorized(claims) as (s,u,_):
        today=today_tw()
        rows=sorted([r for r in list_rows(s,u.id) if expiry_status(r.stock_status,r.expiry_date,today,days)=="expiring"],key=lambda r:(r.expiry_date,r.id))
        cats=cat_map(s,u.id,[r.id for r in rows])
        tips=tips_for(s,rows,cats)
        return ok([{**serialize(r,cats[r.id],today,days),"tip":tips[r.id]} for r in rows])

@router.get("/ingredients/waste-summary",operation_id="get_ingredients_waste_summary")
def waste(claims:Member,days:int=Query(30,ge=7,le=365)):
    """W1 擴充端點：最近 days 天「過期後才用完或刪除」的食材統計（可能浪費）。

    資料來源：
    - 刪除的食材：deleted_at 的台灣日期就是結束日。
    - 已用完的食材：ingredient_usage_logs 裡最後一筆「變成 depleted」的紀錄日期。
    只讀資料，不寫入；計算邏輯在 inventory_rules.waste_summary（純函式）。
    """
    with authorized(claims) as (s,u,_):
        today=today_tw()
        # AT TIME ZONE 'Asia/Taipei'：把 UTC 時間換成台灣日期，避免半夜的資料算到前一天。
        rows=s.execute(text("""
            SELECT i.name, i.expiry_date, i.stock_status,
                   (i.deleted_at AT TIME ZONE 'Asia/Taipei')::date AS deleted_on,
                   (SELECT max(l.created_at AT TIME ZONE 'Asia/Taipei')::date FROM ingredient_usage_logs l
                     WHERE l.user_id=i.user_id AND l.ingredient_id=i.id AND l.after_status='depleted') AS depleted_on
            FROM ingredients i WHERE i.user_id=:uid"""),{"uid":u.id})
        items=[]
        for name,expiry,stock,deleted_on,depleted_on in rows:
            # 結束日判斷在 inventory_rules.ending（純函式）：先用完再刪除時以用完日為準。
            ended_on,how=ending(stock,deleted_on,depleted_on)
            items.append({"name":name,"expiry_date":expiry,"ended_on":ended_on,"ended_how":how})
        return ok(waste_summary(items,today,days))

@router.get("/ingredients/categories",operation_id="get_ingredients_categories")
def categories(claims:Member):
    with authorized(claims) as (s,_,__):
        return ok([{"id":r.id,"name":r.name,"active":r.active} for r in s.scalars(select(FoodCategory).where(FoodCategory.active.is_(True)).order_by(FoodCategory.id))])

@router.get("/ingredients/catalog",operation_id="get_ingredients_catalog")
def catalog(claims:Member,keyword:str="",category_id:QueryID=None):
    with authorized(claims) as (s,_,__):
        q=select(FoodCatalog)
        if keyword:
            if "\x00" in keyword: invalid("keyword 不合法")
            q=q.where(func.strpos(func.lower(FoodCatalog.name),keyword.strip().lower())>0)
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
    with authorized(claims) as (s,_,__):
        # 只用人工查證來源的規則；查不到回 null，不造出可能誤導使用者的日期，也不呼叫 AI。
        rules=load_rules(s,data.storage)
        catalog_categories=[]
        if rules:
            target=norm(data.name)
            ids=[c.id for c in s.scalars(select(FoodCatalog).where(func.lower(FoodCatalog.name)==data.name.lower()))
                 if norm(c.name)==target]
            if ids:
                catalog_categories=list(s.scalars(select(FoodCatalogCategory.category_id).where(FoodCatalogCategory.catalog_id.in_(ids))))
        result=estimate_expiry(rules,data.name,data.storage,data.purchase_date,data.opened_date,
                               catalog_categories,data.category_ids or [])
        return ok(result or no_rule())

@router.get("/ingredients/{id}",operation_id="get_ingredients_id")
def detail(id:Ident,claims:Member):
    with authorized(claims) as (s,u,_): return ok(single(s,u.id,owned(s,u.id,id)))

def transition(s,row,new,code,confirm=False):
    """回傳是否更新了 row（狀態改變或 remaining 確認）；呼叫端據此更新 updated_at。"""
    old=row.stock_status
    plan=stock_transition(old,new,confirm)
    if plan=="reject":
        fail(code,"CONFLICT" if code==409 else "VALIDATION_ERROR","已用完不可恢復有剩餘，請新增食材")
    if plan=="change":
        s.execute(text("INSERT INTO ingredient_usage_logs(user_id,ingredient_id,before_status,after_status) VALUES (:uid,:id,:old,:new)"),{"uid":row.user_id,"id":row.id,"old":old,"new":new})
        row.stock_status=new
    return plan in ("change","confirm")

@router.patch("/ingredients/{id}",operation_id="patch_ingredients_id")
def patch(id:Ident,data:IngredientPatch,claims:Member):
    values=data.model_dump(exclude_unset=True)
    with authorized(claims) as (s,u,_):
        row=owned(s,u.id,id,True)
        existing=[i for i,_ in cat_map(s,u.id,[id])[id]]
        checked_refs(s,values,existing)
        cats=values.pop("category_ids",None)
        # 任何欄位有實際變動才更新 updated_at；PATCH 送相同 stock_status 不算確認。
        changed=transition(s,row,values.pop("stock_status"),400) if "stock_status" in values else False
        for k,v in values.items():
            if getattr(row,k)!=v: setattr(row,k,v);changed=True
        if cats is not None and cats!=existing:
            replace_cats(s,row,cats)
            changed=True
        if changed: row.updated_at=now()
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
        # remaining 再送 remaining＝使用者確認「還有剩」：只更新 updated_at，不寫 log。
        if transition(s,row,data.stock_status,409,confirm=True): row.updated_at=now()
        s.flush();s.refresh(row)
        return ok(single(s,u.id,row))
