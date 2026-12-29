"""採買規則：報價與估價規則在 pricing context（pricing.api），這裡只放採買清單本身的規則。"""
from decimal import Decimal


def confirmed_quantities(items):
    """同批同名同單位取最大需求值，不將勾選當作入庫或扣庫存。"""
    result={}
    for item in items:
        key=(item.name,item.unit)
        result[key]=max(result.get(key,Decimal(0)),item.quantity)
    return result
