"""API-022、054～058：會員廚具與後台廚具主檔，停用保留歷史關聯。"""
import json
from typing import Annotated,Literal
from fastapi import APIRouter,Query
from sqlalchemy import select,delete,func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.dialects.postgresql import insert
from ..kernel.envelope import ok,message  # noqa: F401
from ..kernel.errors import fail
from ..kernel.security import invalid
from ..kernel.deps import Ident, Member, Admin
from ..identity.api import audit, authorized
from .models import Kitchenware,UserKitchenware
from ..kernel.schemas import MasterCreate,MasterPatch
from .schemas import Ownership

router=APIRouter(prefix="/api/v1")

def master_data(row): return {"id":row.id,"name":row.name,"active":row.active}

def find(s,model,ident,active=False):
    query=select(model).where(model.id==ident)
    if active: query=query.where(model.active.is_(True))
    row=s.scalar(query.with_for_update())
    if row is None: fail(404,"NOT_FOUND","主檔不存在或已停用")
    return row

@router.get("/kitchenware",operation_id="operation_API_022")
def tools(claims:Member,q:Annotated[str|None,Query(max_length=40)]=None,owned:Literal["true","false"]|None=None):
    with authorized(claims) as (s,u,_):
        stmt=select(Kitchenware,UserKitchenware.kitchenware_id).outerjoin(UserKitchenware,(UserKitchenware.kitchenware_id==Kitchenware.id)&(UserKitchenware.user_id==u.id)).where(Kitchenware.active.is_(True))
        if q:
            if "\x00" in q: invalid("q 不合法")
            stmt=stmt.where(func.strpos(func.lower(Kitchenware.name),q.lower())>0)
        if owned is not None: stmt=stmt.where(UserKitchenware.kitchenware_id.is_not(None) if owned=="true" else UserKitchenware.kitchenware_id.is_(None))
        return ok([{"id":r.id,"name":r.name,"owned":link is not None} for r,link in s.execute(stmt.order_by(Kitchenware.id))])

@router.put("/kitchenware/{id}/ownership",operation_id="operation_API_054")
def ownership(id:Ident,data:Ownership,claims:Member):
    with authorized(claims) as (s,u,_):
        row=find(s,Kitchenware,id,True)
        if data.owned:
            s.execute(insert(UserKitchenware).values(user_id=u.id,kitchenware_id=id).on_conflict_do_nothing(index_elements=["user_id","kitchenware_id"]))
        else:
            s.execute(delete(UserKitchenware).where(UserKitchenware.user_id==u.id,UserKitchenware.kitchenware_id==id))
        return ok({"id":id,"name":row.name,"owned":data.owned})

def list_master(model,claims,action):
    with authorized(claims) as (s,a,_):
        result=[master_data(r) for r in s.scalars(select(model).order_by(model.id))]
        audit(s,a.id,a.username,action,"success")
        return ok(result)

def mutate(model,claims,action,values,ident=None):
    try:
        with authorized(claims) as (s,a,_):
            if ident is None:
                row=model(**values);s.add(row);before=None
            else:
                row=find(s,model,ident);before=master_data(row)
                for k,v in values.items():
                    if getattr(row,k)!=v: setattr(row,k,v)
            s.flush();s.refresh(row)
            after=master_data(row)
            audit(s,a.id,a.username,action,"success",json.dumps({"before":before,"after":after},ensure_ascii=False))
            return ok(after)
    except IntegrityError as exc:
        if getattr(exc.orig,"sqlstate",None)=="23505": fail(409,"CONFLICT","主檔名稱已存在（含停用項目）")
        raise

@router.get("/admin/tools",operation_id="operation_API_055")
def list_tools(claims:Admin): return list_master(Kitchenware,claims,"list_tools")

@router.post("/admin/tools",status_code=201,operation_id="operation_API_056")
def create_tool(data:MasterCreate,claims:Admin): return mutate(Kitchenware,claims,"create_tool",data.model_dump())

@router.patch("/admin/tools/{id}",operation_id="operation_API_057")
def patch_tool(id:Ident,data:MasterPatch,claims:Admin): return mutate(Kitchenware,claims,"update_tool",data.model_dump(exclude_unset=True),id)

@router.delete("/admin/tools/{id}",operation_id="operation_API_058")
def disable_tool(id:Ident,claims:Admin): return mutate(Kitchenware,claims,"disable_tool",{"active":False},id)
