"""隔離 PostgreSQL：保存期限規則匯入、DB 約束、estimate-expiry API 與到期提醒的 tip。只允許 5434/freshchef_test，結束時還原規則表。"""
import os,secrets
from datetime import timedelta
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select,delete,insert
from sqlalchemy.exc import IntegrityError
from backend.main import create_app
from backend.db import transaction,database_url
from backend.models import FoodCategory,FoodCatalog,FoodCatalogCategory,ShelfLifeRule,User,UserSession,FamilySettings,Ingredient,Notification
from backend.inventory_rules import today_tw
from backend.shelf_life_rules import COLUMNS,parse_rules_csv,NO_RULE_BASIS
from scripts.import_shelf_life_rules import apply_rows

pytestmark=pytest.mark.skipif(os.getenv("FRESHCHEF_PG_TEST")!="1",reason="須明確啟用 PostgreSQL 獨立驗收")

def test_shelf_life_workflow(monkeypatch):
    url=database_url()
    assert (url.host,url.port,url.database,url.username)==("127.0.0.1",5434,"freshchef_test","freshchef_test")
    monkeypatch.setenv("JWT_SECRET_KEY",secrets.token_hex(32))
    tag=secrets.token_hex(6);pw=secrets.token_urlsafe(18)
    email=f"shelf-{tag}@example.invalid"
    cat_a,cat_b,food,item=f"肉-{tag}",f"蔬菜-{tag}",f"水煮蛋-{tag}",f"雞胸肉-{tag}"
    table=ShelfLifeRule.__table__
    client=TestClient(create_app())
    def call(path,data,status=200,token=None):
        r=client.post("/api/v1"+path,json=data,headers={"Authorization":"Bearer "+token} if token else {})
        assert r.status_code==status,(path,r.status_code,r.text)
        return r.json().get("data")
    def get(path,token):
        r=client.get("/api/v1"+path,headers={"Authorization":"Bearer "+token})
        assert r.status_code==200,(path,r.status_code,r.text)
        return r.json()["data"]
    src="來源,https://example.org/src,授權,原文,2026-12-01"
    csv_text="\n".join((",".join(COLUMNS),
        f"{food},,refrigerated,false,4,4,剝殼後儘早吃完,{src}",
        f",{cat_a},refrigerated,false,2,7,放 7℃ 以下,{src}",
        f",{cat_a},frozen,false,365,365,真空冷凍,{src}",
        f",{cat_b},refrigerated,false,5,7,分類 b,{src}",
        f",{cat_b},refrigerated,true,1,2,開封後,{src}"))+"\n"
    original=None;cids=[];catalog_id=None
    try:
        with transaction() as s:
            original=[dict(r) for r in s.execute(select(table)).mappings()]
            for n in (cat_a,cat_b):
                c=FoodCategory(name=n);s.add(c);s.flush();cids.append(c.id)
            c=FoodCatalog(name=item);s.add(c);s.flush();catalog_id=c.id
            s.add(FoodCatalogCategory(catalog_id=catalog_id,category_id=cids[0]))
        call("/auth/register",{"email":email,"password":pw,"display_name":"驗收"},201)
        u=call("/auth/login",{"email":email,"password":pw})["access_token"]
        req=lambda **k:{"storage":"refrigerated","purchase_date":"2026-12-01",**k}
        # 尚未匯入：維持原契約 null。
        assert call("/ingredients/estimate-expiry",req(name=food),token=u)["estimated_date"] is None
        call("/ingredients/estimate-expiry",req(name=food),401)
        call("/ingredients/estimate-expiry",req(name=food,category_ids=[0]),400,u)

        # 匯入：未知分類整批失敗，不留下部分資料。
        with pytest.raises(ValueError): apply_rows(parse_rules_csv(csv_text.replace(cat_b,"不存在-"+tag)))
        with transaction() as s: assert s.query(ShelfLifeRule).count()==len(original)
        assert apply_rows(parse_rules_csv(csv_text))=={"deleted":len(original),"inserted":5}

        r=call("/ingredients/estimate-expiry",req(name=f" {food} "),token=u)
        assert r=={"estimated_date":"2026-12-05","basis":"來源：來源","tip":"剝殼後儘早吃完","warning":"僅供參考，不代表食用安全"}
        # 品名查不到 → 目錄品項的分類（cat_a, 取 days_min=2）。
        assert call("/ingredients/estimate-expiry",req(name=item,category_ids=[cids[1]]),token=u)["estimated_date"]=="2026-12-03"
        assert call("/ingredients/estimate-expiry",req(name=item,storage="frozen"),token=u)["estimated_date"]=="2027-12-01"
        # 目錄查不到 → 請求帶入的分類。
        assert call("/ingredients/estimate-expiry",req(name="未知-"+tag,category_ids=[cids[1]]),token=u)["estimated_date"]=="2026-12-06"
        # 開封：只用開封規則、從開封日起算；沒有開封規則就回 null。
        assert call("/ingredients/estimate-expiry",req(name="未知-"+tag,category_ids=[cids[1]],opened_date="2026-12-10"),token=u)["estimated_date"]=="2026-12-11"
        none=call("/ingredients/estimate-expiry",req(name=food,opened_date="2026-12-02"),token=u)
        assert none["estimated_date"] is None and none["basis"]==NO_RULE_BASIS and "tip" not in none
        assert call("/ingredients/estimate-expiry",req(name="未知-"+tag),token=u)["estimated_date"] is None

        # 到期提醒的 tip：品名有規則 → tip；查不到 → null。三個端點一致。
        tomorrow=(today_tw()+timedelta(days=1)).isoformat()
        with_tip=call("/ingredients",{"name":food,"storage":"refrigerated","expiry_date":tomorrow},201,u)["id"]
        no_tip=call("/ingredients",{"name":"未知-"+tag,"storage":"refrigerated","expiry_date":tomorrow},201,u)["id"]
        expect={with_tip:"剝殼後儘早吃完",no_tip:None}
        assert {x["id"]:x["tip"] for x in get("/ingredients/expiring?days=1",u)}==expect
        assert {x["id"]:x["tip"] for x in get("/dashboard?days=1",u)["expiring_items"]}==expect
        notes=get("/notifications?days=1",u)
        assert {x["ingredient_id"]:x["tip"] for x in notes}==expect

        # DB 約束：目標恰好一個、天數範圍、品名大小寫唯一。
        base=dict(storage="room_temperature",opened=False,days_min=1,days_max=1,tip="t",source_name="s",
                  source_url="https://example.org",license="l",source_quote="q",checked_on="2026-12-01")
        for bad in (dict(food_name=None,category_id=None),dict(food_name="x-"+tag,category_id=cids[0]),
                    dict(food_name="y-"+tag,category_id=None,days_min=2),dict(food_name=food.upper(),category_id=None,storage="refrigerated"),
                    dict(food_name="z-"+tag,category_id=None,source_url="http://example.org")):
            with pytest.raises(IntegrityError):
                with transaction() as s: s.execute(insert(table).values(**{**base,**bad}))
    finally:
        with transaction() as s:
            s.execute(delete(table))
            if original: s.execute(insert(table),original)
            if catalog_id: s.execute(delete(FoodCatalogCategory).where(FoodCatalogCategory.catalog_id==catalog_id));s.execute(delete(FoodCatalog).where(FoodCatalog.id==catalog_id))
            if cids: s.execute(delete(FoodCategory).where(FoodCategory.id.in_(cids)))
            uid=s.scalar(select(User.id).where(User.email==email))
            if uid:
                for m in (Notification,Ingredient,UserSession,FamilySettings): s.execute(delete(m).where(m.user_id==uid))
                s.execute(delete(User).where(User.id==uid))
