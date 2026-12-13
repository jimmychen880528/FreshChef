"""API-041/062/063：公開資料、管理者唯讀 verified 及整批 demo 維護。"""
from fastapi import APIRouter
from sqlalchemy import select,func,text,delete
from sqlalchemy.exc import OperationalError,IntegrityError
from .auth import ok,utc,audit
from .security import invalid,fail,authorized
from .db import transaction
from .models import PriceComparison
from .shopping_rules import FIELDS,filter_values
from .masters import Admin
from .price_schemas import PriceOffersInput
from .price_admin_rules import replacement_detail

router=APIRouter(prefix="/api/v1")

def serialize(row):
    data={k:getattr(row,k) for k in FIELDS}
    for k in ("price","package_quantity"):data[k]=float(data[k])
    data["observed_at"]=utc(data["observed_at"])
    return data

def get_offers(s,keyword=None,store="",source_type=None):
    q=select(PriceComparison)
    if keyword is not None:q=q.where(func.strpos(func.lower(PriceComparison.product_name),keyword.lower())>0)
    if store:q=q.where(PriceComparison.store==store)
    if source_type is not None:q=q.where(PriceComparison.source_type==source_type)
    return [serialize(r) for r in s.scalars(q.order_by(PriceComparison.source_type,PriceComparison.store,
        PriceComparison.product_name,PriceComparison.unit,PriceComparison.package_quantity))]

@router.get("/shopping/prices",operation_id="get_shopping_prices")
def public_prices(keyword:str|None=None,store:str=""):
    try:keyword,store=filter_values(keyword,store)
    except ValueError as exc:invalid(str(exc))
    try:
        with transaction() as s:return ok(get_offers(s,keyword,store))
    except OperationalError:fail(503,"SERVICE_UNAVAILABLE","報價服務暫時無法使用")

@router.get("/admin/price-offers",operation_id="get_admin_price_offers")
def admin_list(claims:Admin):
    with authorized(claims) as (s,a,_):
        result=get_offers(s)
        audit(s,a.id,a.username,"list_price_offers","success")
        return ok(result)

@router.put("/admin/price-offers",operation_id="put_admin_price_offers")
def admin_replace(data:PriceOffersInput,claims:Admin):
    try:
        with authorized(claims) as (s,a,_):
            # 即使 demo 目前是空的，不同管理者/交易也必須序列化全表寫入。
            # PostgreSQL SHARE ROW EXCLUSIVE 允許一般 SELECT，排斥其他寫入及本鎖。
            # 先完整驗證 body，再取得鎖、讀取舊資料、覆蓋 demo、稽核並一起提交。
            s.execute(text("LOCK TABLE price_comparisons IN SHARE ROW EXCLUSIVE MODE"))
            before=get_offers(s,source_type="demo")
            s.execute(delete(PriceComparison).where(PriceComparison.source_type=="demo"))
            s.add_all([PriceComparison(**o.model_dump()) for o in data.offers])
            s.flush()
            after=get_offers(s,source_type="demo")
            audit(s,a.id,a.username,"replace_demo_price_offers","success",replacement_detail(before,after))
            return ok(after)
    except IntegrityError as exc:
        # 唯一鍵衝突時已由外層 transaction rollback，原資料和稽核皆不部分提交。
        if getattr(exc.orig,"sqlstate",None)=="23505":invalid("報價重複")
        raise
