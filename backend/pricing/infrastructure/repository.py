"""Read side of price observations."""
from sqlalchemy import func, select
from ...kernel.envelope import utc
from ..domain.quotes import FIELDS
from .models import PriceComparison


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
