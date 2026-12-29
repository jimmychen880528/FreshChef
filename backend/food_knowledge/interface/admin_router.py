"""API-049～052：後台食材分類主檔（管理者維護）；停用保留歷史關聯。"""
import json
from fastapi import APIRouter
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from ...kernel.envelope import ok,message
from ...kernel.errors import fail
from ...kernel.deps import Ident, Admin
from ...kernel.schemas import MasterCreate,MasterPatch
from ...identity.api import audit, authorized
from ..infrastructure.models import FoodCategory

router=APIRouter(prefix="/api/v1")

# The helpers below intentionally mirror household/kitchenware.py: sharing them would couple the two
# contexts for the sake of twenty lines.
def master_data(row): return {"id":row.id,"name":row.name,"active":row.active}

def find(s,model,ident,active=False):
    query=select(model).where(model.id==ident)
    if active: query=query.where(model.active.is_(True))
    row=s.scalar(query.with_for_update())
    if row is None: fail(404,"NOT_FOUND","主檔不存在或已停用")
    return row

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

@router.get("/admin/categories",operation_id="get_admin_categories")
def list_categories(claims:Admin): return list_master(FoodCategory,claims,"list_categories")

@router.post("/admin/categories",status_code=201,operation_id="post_admin_categories")
def create_category(data:MasterCreate,claims:Admin): return mutate(FoodCategory,claims,"create_category",data.model_dump())

@router.patch("/admin/categories/{id}",operation_id="patch_admin_categories_id")
def patch_category(id:Ident,data:MasterPatch,claims:Admin): return mutate(FoodCategory,claims,"update_category",data.model_dump(exclude_unset=True),id)

@router.delete("/admin/categories/{id}",operation_id="delete_admin_categories_id")
def disable_category(id:Ident,claims:Admin):
    mutate(FoodCategory,claims,"disable_category",{"active":False},id)
    return message()
