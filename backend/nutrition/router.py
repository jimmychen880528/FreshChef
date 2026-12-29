"""API-053：查詢已匯入且標示原契約官方來源的營養樣品。"""
from fastapi import APIRouter
from sqlalchemy import select,func,or_
from sqlalchemy.exc import SQLAlchemyError
from ..kernel.envelope import ok
from ..kernel.errors import fail
from ..kernel.security import invalid
from ..identity.api import authorized
from ..kernel.deps import Member
from .models import FoodNutrition
from .rules import SOURCE,NUTRIENTS,query_text,result_rows

router=APIRouter(prefix="/api/v1")

@router.get("/nutrition",operation_id="operation_API_053")
def lookup(claims:Member,q:str=""):
    try:q=query_text(q)
    except ValueError as exc:invalid(str(exc))
    try:
        with authorized(claims) as (s,u,_):
            if s.scalar(select(FoodNutrition.id).where(FoodNutrition.source_url==SOURCE).limit(1)) is None:
                fail(503,"SERVICE_UNAVAILABLE","尚未匯入官方營養資料")
            cols=("id","name","aliases","description",*NUTRIENTS)
            stmt=select(*(getattr(FoodNutrition,k) for k in cols)).where(FoodNutrition.source_url==SOURCE,
                or_(func.strpos(func.lower(FoodNutrition.name),q.lower())>0,
                    func.strpos(func.lower(FoodNutrition.aliases),q.lower())>0))
            rows=[dict(r) for r in s.execute(stmt).mappings()]
            return ok(dict(items=result_rows(rows,q),source=SOURCE,basis_g=100))
    except SQLAlchemyError:fail(503,"SERVICE_UNAVAILABLE","營養資料暫時無法讀取")
