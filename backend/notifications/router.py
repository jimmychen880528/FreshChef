"""API-042～044：會員站內效期通知，讀取時生成並以原唯一鍵去重。"""
from datetime import timedelta
from typing import Literal
from fastapi import APIRouter,Depends
from sqlalchemy import select,update
from sqlalchemy.dialects.postgresql import insert
from ..kernel.envelope import ok, message, utc
from ..kernel.errors import fail
from ..identity.api import authorized
from ..kernel.deps import Member, Ident, days_value, bool_query
from ..kernel.clock import today_tw
from ..inventory import api as inventory
from .models import Notification
from .schemas import NotificationUpdate
from .rules import notification_type, notification_message

router=APIRouter(prefix="/api/v1")

def serialize(n):
    return {"id":n.id,"ingredient_id":n.ingredient_id,"type":n.type,
            "message":n.message,"read":n.read,"created_at":utc(n.created_at)}

@router.get("/notifications",operation_id="get_notifications")
def list_notifications(claims:Member,days:int=Depends(days_value),unread_only:Literal["true","false"]="false"):
    unread=bool_query(unread_only)
    with authorized(claims) as (s,u,_):
        today=today_tw()
        cutoff=today+timedelta(days=days)
        # authorized 鎖定本會員。與庫存更新共用交易及同一日期基準。
        batches={b.id:b for b in inventory.expiring_batches(s,u.id,cutoff)}
        pending=[];expected={}
        for batch in batches.values():
            kind=notification_type(batch.stock_status,batch.deleted_at,batch.expiry_date,today,days)
            if kind:
                pending.append({"user_id":u.id,"ingredient_id":batch.id,"type":kind,
                    "message":notification_message(batch.name,kind,batch.expiry_date),"expiry_date":batch.expiry_date})
            expected[batch.id]=(batch.expiry_date,"expired" if batch.expiry_date<today else "expiring")
        # 同會員＋食材＋類別＋效期，重複查詢不增加通知，也不覆蓋已讀狀態。
        for start in range(0,len(pending),500):
            s.execute(insert(Notification.__table__).values(pending[start:start+500])
                      .on_conflict_do_nothing(index_elements=["user_id","ingredient_id","type","expiry_date"]))
        # 舊提醒保留在資料庫；只顯示目前有效的日期、狀態及範圍。
        q=select(Notification).where(Notification.user_id==u.id,Notification.ingredient_id.in_(list(batches)))
        if unread: q=q.where(Notification.read.is_(False))
        shown=[n for n in s.scalars(q) if (n.expiry_date,n.type)==expected[n.ingredient_id]]
        shown.sort(key=lambda n:(batches[n.ingredient_id].expiry_date,n.id))
        return ok([serialize(n) for n in shown])

@router.patch("/notifications/{id}",operation_id="patch_notifications_id")
def mark_read(id:Ident,data:NotificationUpdate,claims:Member):
    with authorized(claims) as (s,u,_):
        n=s.scalar(select(Notification).where(Notification.user_id==u.id,Notification.id==id).with_for_update())
        if n is None: fail(404,"NOT_FOUND","通知不存在或不可存取")
        if n.read!=data.read: n.read=data.read
        return ok(serialize(n))

@router.post("/notifications/read-all",operation_id="post_notifications_read_all")
def read_all(claims:Member):
    with authorized(claims) as (s,u,_):
        s.execute(update(Notification).where(Notification.user_id==u.id,Notification.read.is_(False)).values(read=True))
    return message()
