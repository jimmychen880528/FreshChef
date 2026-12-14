"""API-042～044：會員站內效期通知，讀取時生成並以原唯一鍵去重。"""
from datetime import timedelta
from typing import Literal
from fastapi import APIRouter,Depends
from sqlalchemy import case,and_,select,update
from sqlalchemy.dialects.postgresql import insert
from .auth import ok,message,utc
from .security import authorized,fail
from .ingredients import Member,Ident,days_value,bool_query,cat_map,tips_for
from .inventory_rules import today_tw
from .models import Ingredient,Notification
from .household_schemas import NotificationUpdate
from .notification_rules import notification_type,notification_message

router=APIRouter(prefix="/api/v1")

def serialize(n,tip):
    """GET 列表與 PATCH 共用，確保兩者回應形狀一致（含保鮮建議 tip，可為 null）。"""
    return {"id":n.id,"ingredient_id":n.ingredient_id,"type":n.type,
            "message":n.message,"read":n.read,"created_at":utc(n.created_at),"tip":tip}

@router.get("/notifications",operation_id="get_notifications")
def list_notifications(claims:Member,days:int=Depends(days_value),unread_only:Literal["true","false"]="false"):
    unread=bool_query(unread_only)
    with authorized(claims) as (s,u,_):
        today=today_tw()
        cutoff=today+timedelta(days=days)
        # authorized 鎖定本會員。與庫存更新共用交易及同一日期基準。
        eligible=(Ingredient.user_id==u.id,Ingredient.deleted_at.is_(None),
                  Ingredient.stock_status=="remaining",Ingredient.expiry_date.is_not(None),
                  Ingredient.expiry_date<=cutoff)
        rows=list(s.scalars(select(Ingredient).where(*eligible).order_by(Ingredient.id)))
        pending=[]
        for row in rows:
            kind=notification_type(row.stock_status,row.deleted_at,row.expiry_date,today,days)
            if kind:
                pending.append({"user_id":u.id,"ingredient_id":row.id,"type":kind,
                    "message":notification_message(row.name,kind,row.expiry_date),"expiry_date":row.expiry_date})
        # 同會員＋食材＋類別＋效期，重複查詢不增加通知，也不覆蓋已讀狀態。
        for start in range(0,len(pending),500):
            s.execute(insert(Notification.__table__).values(pending[start:start+500])
                      .on_conflict_do_nothing(index_elements=["user_id","ingredient_id","type","expiry_date"]))
        # 舊提醒保留在資料庫；只顯示目前有效的日期、狀態及範圍。
        q=select(Notification).join(Ingredient,and_(Ingredient.id==Notification.ingredient_id,
                        Ingredient.user_id==Notification.user_id)).where(
              Notification.user_id==u.id,*eligible,
              Notification.expiry_date==Ingredient.expiry_date,
              Notification.type==case((Ingredient.expiry_date<today,"expired"),else_="expiring"))
        if unread: q=q.where(Notification.read.is_(False))
        # 保鮮建議：規則表只讀一次；顯示的通知必定屬於上面的 eligible 食材。
        tips=tips_for(s,rows,cat_map(s,u.id,[r.id for r in rows]))
        return ok([serialize(n,tips.get(n.ingredient_id)) for n in s.scalars(q.order_by(Ingredient.expiry_date,Notification.id))])

@router.patch("/notifications/{id}",operation_id="patch_notifications_id")
def mark_read(id:Ident,data:NotificationUpdate,claims:Member):
    with authorized(claims) as (s,u,_):
        n=s.scalar(select(Notification).where(Notification.user_id==u.id,Notification.id==id).with_for_update())
        if n is None: fail(404,"NOT_FOUND","通知不存在或不可存取")
        if n.read!=data.read: n.read=data.read
        food=s.scalar(select(Ingredient).where(Ingredient.id==n.ingredient_id,Ingredient.user_id==u.id))
        tip=tips_for(s,[food],cat_map(s,u.id,[food.id]))[food.id] if food else None
        return ok(serialize(n,tip))

@router.post("/notifications/read-all",operation_id="post_notifications_read_all")
def read_all(claims:Member):
    with authorized(claims) as (s,u,_):
        s.execute(update(Notification).where(Notification.user_id==u.id,Notification.read.is_(False)).values(read=True))
    return message()
