"""採買與比價純規則；只比較確切同名同單位，不進行單位換算。"""
from decimal import Decimal,ROUND_CEILING
from .shopping_schemas import decimal_number

STORES=("全聯","家樂福","愛買","大全聯","好市多")
FIELDS=("store","product_name","price","currency","package_quantity","unit","source_type","source_url","observed_at","availability")

def confirmed_quantities(items):
    """同批同名同單位取最大需求值，不將勾選當作入庫或扣庫存。"""
    result={}
    for item in items:
        key=(item.name,item.unit)
        result[key]=max(result.get(key,Decimal(0)),item.quantity)
    return result

def filter_values(keyword,store):
    if keyword is not None:
        keyword=keyword.strip()
        if not 1<=len(keyword)<=80 or "\x00" in keyword: raise ValueError("keyword 須為 1～80 字元")
        keyword.encode("utf-8")
    store=store.strip()
    if store and store not in STORES: raise ValueError("賣場不合法")
    return keyword,store

def select_quotes(offers,name,quantity,unit,source_type=None):
    """供週晚餐重用；呼叫者應依 verified/demo 分開估價，缺貨不列入。
    不假設觀測報價目前仍有貨，不轉換重量/數量單位。
    """
    need=decimal_number(quantity,3);rows=[]
    for offer in offers:
        if offer["product_name"]!=name or offer["unit"]!=unit or offer["availability"]=="out_of_stock" or offer["currency"]!="TWD":
            continue
        if source_type is not None and offer["source_type"]!=source_type: continue
        pack=decimal_number(offer["package_quantity"],3)
        price=decimal_number(offer["price"],2)
        packs=int((need/pack).to_integral_value(rounding=ROUND_CEILING))
        rows.append(dict(offer=offer,packs=packs,total=price*packs,unit_price=price/pack))
    return sorted(rows,key=lambda x:(x["total"],x["unit_price"],x["offer"]["store"]))
