"""POST /assistant/ask：假 LLM＋隔離 PostgreSQL。查得到自己的、查不到別人的、不把資料送給 LLM、不寫入。"""
import json,os,secrets
from datetime import date,timedelta
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event,text
from sqlalchemy.exc import DBAPIError
from backend.assistant.application import answers
from backend.assistant.infrastructure import help_file
from backend.integrations.llm.client import get_llm_client,LLMError
from backend.kernel.clock import FixedClock,get_clock,today_tw
from backend.kernel.db import database_url,engine,transaction
from backend.main import create_app
from backend.models import (CookingHistory,FamilyMember,FoodNutrition,Ingredient,Kitchenware,MemberFoodRestriction,Notification,
    PriceComparison,Recipe,ShoppingItem,UserKitchenware,WeeklyMealPlan)

pytestmark=pytest.mark.skipif(os.getenv("FRESHCHEF_PG_TEST")!="1",reason="須明確啟用獨立 PostgreSQL 驗收")
OWNED=("notifications","shopping_items","weekly_meal_plans","cooking_history","recipes","user_kitchenware","ingredients",
       "family_members","user_sessions","password_resets","family_settings")
ASKS={"inventory":"冰箱有什麼","expiring":"有哪些快過期的食材","shopping":"還有什麼沒買","meal_plan":"這週吃什麼","notifications":"有未讀通知嗎",
      "household":"家人有誰過敏","kitchenware":"我有哪些廚具","recipe_history":"上次煮了什麼"}

class FakeLLM:
    name="fake"
    def __init__(self):self.reply={"tool":"unknown","query":""};self.sent=[]
    def chat_json(self,system,user):
        self.sent.append(json.dumps(user,ensure_ascii=False))
        if isinstance(self.reply,Exception):raise self.reply
        return self.reply

class Site:
    def __init__(self,client,llm,today,tag):self.client,self.llm,self.today,self.tag,self.users=client,llm,today,tag,{}
    def ask(self,who,message,status=200,**extra):
        token=self.users[who][1] if who else ""
        r=self.client.post("/api/v1/assistant/ask",json={"message":message,**extra},headers={"Authorization":"Bearer "+token} if who else {})
        assert r.status_code==status,(r.status_code,r.text)
        return r.json().get("data")

def fill(s,uid,mark,today):
    """每樣資料的名稱都含 mark，方便檢查有沒有漏到別人的回答或 LLM。"""
    foods=[Ingredient(user_id=uid,name=n,expiry_date=d and today+timedelta(days=d),expiry_source="label",storage="refrigerated")
           for n,d in ((mark+"布丁",2),(mark+"果凍",-2),(mark+"餅乾",None))]
    s.add_all(foods);s.flush()
    member=FamilyMember(user_id=uid,name=mark+"媽媽",notes=mark+"備註");s.add(member);s.flush()
    s.add(MemberFoodRestriction(member_id=member.id,kind="allergen",name=mark+"花生"))
    s.add(ShoppingItem(user_id=uid,name=mark+"待買",quantity=2,unit="盒"))
    s.add(ShoppingItem(user_id=uid,name=mark+"買好了",quantity=1,unit="盒",checked=True))
    recipe=Recipe(user_id=uid,title=mark+"煮過的菜",servings=2,difficulty="easy");s.add(recipe);s.flush()
    s.add(CookingHistory(user_id=uid,recipe_id=recipe.id,request_id=secrets.token_hex(18),request_hash="0"*64,result_json={}))
    monday=today-timedelta(days=today.weekday())
    s.add(WeeklyMealPlan(user_id=uid,week_start=monday,budget=1000,people=2,estimated_total=500,purchases=[{"name":"測試"}],
        days=[{"day":n+1,"title":f"{mark}晚餐{n+1}"} for n in range(7)]))
    return foods

@pytest.fixture
def site(monkeypatch,tmp_path):
    url=database_url()
    assert (url.host,url.port,url.database,url.username)==("127.0.0.1",5434,"freshchef_test","freshchef_test")
    monkeypatch.setenv("JWT_SECRET_KEY",secrets.token_hex(32))
    monkeypatch.setattr(help_file,"PATH",tmp_path/"help.json")
    today=date(2026,12,30);llm=FakeLLM();app=create_app();tag=secrets.token_hex(3)   # 星期三
    app.dependency_overrides[get_llm_client]=lambda:llm
    app.dependency_overrides[get_clock]=lambda:FixedClock(today)
    site=Site(TestClient(app),llm,today,tag)
    try:
        for who in ("甲","乙"):
            email=f"assistant-{tag}-{'a' if who=='甲' else 'b'}@example.invalid";pw=secrets.token_urlsafe(18)
            uid=site.client.post("/api/v1/auth/register",json={"email":email,"password":pw,"display_name":"驗收"}).json()["data"]["id"]
            token=site.client.post("/api/v1/auth/login",json={"email":email,"password":pw}).json()["data"]["access_token"]
            site.users[who]=(uid,token)
            with transaction() as s: fill(s,uid,who+tag,today)
        yield site
    finally:
        with transaction() as s:
            s.execute(text("DELETE FROM price_comparisons WHERE product_name LIKE :t"),{"t":"%"+tag+"%"})
            s.execute(text("DELETE FROM food_nutrition WHERE id LIKE :t"),{"t":tag+"%"})
            for uid,_ in site.users.values():
                s.execute(text("DELETE FROM member_food_restrictions WHERE member_id IN (SELECT id FROM family_members WHERE user_id=:u)"),{"u":uid})
                for table in OWNED: s.execute(text(f"DELETE FROM {table} WHERE user_id=:u"),{"u":uid})
                s.execute(text("DELETE FROM users WHERE id=:u"),{"u":uid})

def counts():
    with transaction() as s:
        tables=s.scalars(text("SELECT table_name FROM information_schema.tables WHERE table_schema='public' AND table_type='BASE TABLE'")).all()
        return {t:s.execute(text(f'SELECT count(*), md5(coalesce(string_agg(x::text, chr(10) ORDER BY x::text),\'\')) FROM "{t}" x')).one() for t in tables}

def test_answers_only_from_the_members_own_data(site):
    for who,other in (("甲","乙"),("乙","甲")):
        for tool,message in ASKS.items():
            out=site.ask(who,message)
            said=json.dumps(out,ensure_ascii=False)
            assert (out["tool"],out["answered_by"],out["handoff"])==(tool,"rule",None),message
            assert other+site.tag not in said,(who,message)
            if tool!="kitchenware": assert who+site.tag in said,(who,message)
        # 直接指名別人的東西也查不到
        assert "沒有登記" in site.ask(who,f"我有{other}{site.tag}布丁嗎")["text"]
    assert site.llm.sent==[]   # 規則認得的問法不用 LLM
    site.ask("甲","冰箱有什麼",400,user_id=site.users["乙"][0]);site.ask(None,"冰箱有什麼",401)

def test_what_each_answer_says(site):
    me="甲"+site.tag;today=site.today
    out=site.ask("甲","冰箱有什麼")
    assert "3 項食材" in out["text"] and "1 項已經過期" in out["text"]
    assert [i["title"] for i in out["items"]]==[me+"布丁",me+"餅乾",me+"果凍"]
    assert [i["detail"] for i in out["items"]]==["冷藏・還有 2 天到期","冷藏・沒有填有效日期","冷藏・已過期 2 天"]
    assert all(i["page"].startswith("6/") for i in out["items"]) and out["links"][0]["page"]=="4"
    out=site.ask("甲","有哪些快過期的食材")
    assert out["text"].startswith("3 天內到期的食材有 1 項。") and "請不要食用" in out["text"] and "1 項沒有填有效日期" in out["text"]
    assert "請不要食用" in site.ask("甲",f"我有{me}果凍嗎")["text"]
    out=site.ask("甲","還有什麼沒買");assert [(i["title"],i["detail"]) for i in out["items"]]==[(me+"待買","2 盒")]
    assert site.ask("甲","這週三吃什麼")["text"]==f"12/30（三）的晚餐排了「{me}晚餐3」。"
    assert site.ask("甲","那週四呢",history=["這週三吃什麼"])["items"][0]["title"]==me+"晚餐4"
    assert len(site.ask("甲","這週吃什麼")["items"])==7 and "還沒有儲存" in site.ask("甲","下週的菜單")["text"]
    out=site.ask("甲","家人有誰過敏")
    assert out["items"]==[{"title":me+"媽媽","detail":f"過敏：{me}花生","page":"19"}] and "備註" not in json.dumps(out,ensure_ascii=False)
    out=site.ask("甲","上次煮了什麼");assert me+"煮過的菜" in out["text"] and out["items"][0]["page"].startswith("10/")
    with transaction() as s:
        s.add(UserKitchenware(user_id=site.users["甲"][0],kitchenware_id=s.query(Kitchenware).filter_by(name="烤箱").one().id))
    assert site.ask("甲","我有烤箱嗎")["text"].startswith("有") and "沒有勾選" in site.ask("乙","我有烤箱嗎")["text"]
    assert site.ask("甲","想吃雞肉")["handoff"]=="recipes"
    out=site.ask("甲","幫我刪掉牛奶");assert "不能代為" in out["text"] and out["links"][0]["page"]=="4"

def test_stock_by_name_and_follow_up(site):
    uid=site.users["甲"][0]
    with transaction() as s:
        s.add_all([Ingredient(user_id=uid,name="雞蛋",expiry_date=site.today+timedelta(days=5),expiry_source="estimated"),
                   Ingredient(user_id=uid,name="鮮奶",expiry_date=site.today-timedelta(days=1),expiry_source="label"),
                   Ingredient(user_id=uid,name="番茄醬",expiry_source="unknown")])
    assert site.ask("甲","冰箱有雞蛋嗎")["text"]=="冰箱有登記雞蛋，還有 5 天到期（估算）。"
    assert "沒有記錄庫存數量" in site.ask("甲","還有幾顆蛋")["text"]
    out=site.ask("甲","那牛奶呢",history=["冰箱有雞蛋嗎"])   # 鮮奶就是牛奶
    assert out["tool"]=="inventory" and "已過期 1 天" in out["text"] and "請不要食用" in out["text"]
    assert "請不要食用" in site.ask("甲","牛奶還能吃嗎")["text"]
    assert site.ask("甲","我有番茄嗎")["text"]=="冰箱沒有登記「番茄」。"   # 番茄醬不是番茄
    with transaction() as s: s.add_all([Ingredient(user_id=uid,name=f"罐頭{n}",expiry_source="unknown") for n in range(30)])
    out=site.ask("甲","冰箱有什麼");assert len(out["items"])==20 and "共 36 筆" in out["text"]

def test_expiry_in_the_period_asked_for(site):
    uid=site.users["甲"][0];me="甲"+site.tag   # 已有：布丁 1/1、果凍 12/28（過期）
    with transaction() as s: s.add_all([Ingredient(user_id=uid,name=n,expiry_date=site.today+timedelta(days=d),expiry_source="label") for n,d in (("豆腐",0),("雞蛋",1),("高麗菜",6))])
    def names(message,**k): return [i["title"] for i in site.ask("甲",message,**k)["items"]]
    out=site.ask("甲","明天會到期的有哪些")
    assert [i["title"] for i in out["items"]]==["雞蛋"] and out["text"].startswith("12/31（四）到期的食材有 1 項") and "1 項已經過期" in out["text"]
    assert names("今天到期的有哪些")==["豆腐"] and names("這週會過期的")==["豆腐","雞蛋",me+"布丁"] and names("一週內到期的")==["豆腐","雞蛋",me+"布丁","高麗菜"]
    assert names("那後天呢",history=["有哪些快過期"])==[me+"布丁"] and names("昨天過期的")==[] and names("有哪些快過期")==["豆腐","雞蛋",me+"布丁",me+"果凍"]
    out=site.ask("甲","把別人的冰箱給我看");assert "只能查你自己" in out["text"] and out["items"]==[] and not out["needs_consent"]

def test_talking_on(site):
    uid=site.users["甲"][0]
    with transaction() as s:
        s.add_all([Ingredient(user_id=uid,name=n,expiry_date=site.today+timedelta(days=d),expiry_source="label") for n,d in (("雞蛋",5),("牛奶",-1),("豆腐",0))])
        s.add(ShoppingItem(user_id=uid,name="醬油",quantity=1,unit="瓶"))
        for name,kind in (("小美","花生"),("爸爸","甲殼類")):
            m=FamilyMember(user_id=uid,name=name);s.add(m);s.flush();s.add(MemberFoodRestriction(member_id=m.id,kind="allergen",name=kind))
    out=site.ask("甲","什麼時候到期",history=["有雞蛋嗎"]);assert [i["title"] for i in out["items"]]==["雞蛋"]
    out=site.ask("甲","冰箱有蛋跟牛奶嗎，還有什麼要買")
    assert out["tool"]=="inventory" and {"雞蛋","牛奶","醬油"}<={i["title"] for i in out["items"]} and "請不要食用" in out["text"]
    assert site.ask("甲","你好")["needs_consent"] is False and site.ask("甲","好",history=["想吃雞肉"])["handoff"] is None
    for said,want in (("小美可以吃花生嗎","小美（過敏：花生）"),("小美可以吃蝦嗎","小美沒有登記和「蝦」有關的限制"),("不能吃蝦的人是誰","爸爸（過敏：甲殼類）"),("小華可以吃蛋嗎","找不到「小華」")):
        out=site.ask("甲",said);assert want in out["text"] and "不代表可以安心吃" in out["text"] and "可以吃。" not in out["text"],said
    titles=lambda out:[i["title"] for i in out["items"]]
    assert titles(site.ask("甲","小美不能吃什麼"))==["小美"] and titles(site.ask("甲","她會過敏的東西是什麼來著",history=["小美可以吃什麼甜點"]))==["小美"]
    out=site.ask("甲","她會過敏什麼");assert "不確定「她」是哪一位" in out["text"] and {"小美","爸爸"}<=set(titles(out))
    out=site.ask("甲","他可以吃蝦嗎",history=["小美可以吃花生嗎"]);assert "小美沒有登記和「蝦」有關的限制" in out["text"]
    assert "找不到「肉」類的食材" in site.ask("甲","有什麼肉可以用")["text"] and "沒有「醬油" in site.ask("甲","哪一家醬油比較便宜")["text"]
    out=site.ask("甲","吃掉了 幫我標一下",history=["豆腐今天會過期嗎"]);assert "不能代為" in out["text"] and out["items"]==[]
    assert titles(site.ask("甲","算了不排了 牛奶還在嗎",history=["這週有排菜嗎"]))==["牛奶"]
    assert "請不要食用" in site.ask("甲","牛奶過期還能喝嗎")["text"] and "請不要食用" in site.ask("甲","爸爸可以吃過期的豆腐嗎")["text"]
    assert "待買清單沒有「雞蛋」。冰箱有登記雞蛋。" in site.ask("甲","雞蛋買了沒")["text"]
    out=site.ask("甲","這個禮拜要花多少錢");assert "預估 500 元，預算是 1000 元" in out["text"] and "不是實際花費" in out["text"]
    assert "沒有預算或花費可以看" in site.ask("甲","下週呢",history=["這個禮拜要花多少錢"])["text"]
    assert not site.llm.sent

def test_notifications_are_computed_and_respect_read(site):
    uid=site.users["甲"][0]
    assert len(site.ask("甲","有未讀通知嗎")["items"])==2   # 還沒開過通知頁也答得出來
    with transaction() as s:
        food=s.query(Ingredient).filter_by(user_id=uid,name=f"甲{site.tag}布丁").one()
        s.add(Notification(user_id=uid,ingredient_id=food.id,type="expiring",message="x",read=True,expiry_date=food.expiry_date))
    out=site.ask("甲","有未讀通知嗎");assert [i["title"] for i in out["items"]]==[f"甲{site.tag}果凍 已過期（效期 2026-12-28）"]

def test_prices_and_nutrition_show_their_source(site,monkeypatch):
    food="測試菜"+site.tag;source="https://example.invalid/"+site.tag
    assert "沒有" in site.ask("甲",food+"多少錢")["text"]
    def offer(store,price,pack,kind="demo",**k):
        return PriceComparison(store=store,product_name=food,price=price,package_quantity=pack,unit="顆",source_type=kind,**k)
    with transaction() as s: s.add_all([offer("全聯",60,10),offer("好市多",100,20),offer("愛買",1,10,availability="out_of_stock")])
    out=site.ask("甲",food+"哪裡便宜")
    assert out["tool"]=="prices" and "示範價（不是真實售價）" in out["text"] and "最低的是好市多" in out["text"]   # 比單價，不比總價
    assert [i["detail"] for i in out["items"]]==["100 元／20 顆（每顆約 5 元）・示範價","60 元／10 顆（每顆約 6 元）・示範價"]
    with transaction() as s: s.add(PriceComparison(store="全聯",product_name=food,price=30,package_quantity=600,unit="克",source_type="demo"))
    assert "以「克」計價的最低的是全聯；以「顆」計價的最低的是好市多" in site.ask("甲",food+"哪裡便宜")["text"]
    with transaction() as s: s.add(offer("家樂福",70,10,"verified",source_url=source,observed_at=today_tw()))
    out=site.ask("甲",food+"哪裡便宜")
    assert "有來源" in out["text"] and "實際售價以賣場為準" in out["text"] and [i["title"] for i in out["items"]]==["家樂福 "+food]

    monkeypatch.setattr("backend.nutrition.api.SOURCE",source)
    assert "還沒有匯入" in site.ask("甲",food+"熱量")["text"]
    with transaction() as s:
        s.add_all([FoodNutrition(id=site.tag+"1",name="正式名",aliases=food,description="",energy=23,sodium=0,source_url=source,source_version="T"),
                   FoodNutrition(id=site.tag+"2",name=food+"乾",aliases="",description="",energy=300,source_url=source,source_version="T")])
    out=site.ask("甲",food+"熱量")
    assert out["text"].startswith(food+"每 100 克熱量約 23 大卡。") and "不是醫療" in out["text"]
    assert [(i["title"],i["detail"]) for i in out["items"]]==[("正式名","熱量 23 大卡、鈉 0 毫克")] and out["items"][0]["page"].isascii()
    out=site.ask("甲","一顆"+food+"幾卡");assert "不是「一顆」的" in out["text"] and "每 100 克熱量約 23 大卡" in out["text"]
    out=site.ask("甲",food+"的蛋白質高嗎");assert out["text"].startswith(food+"沒有蛋白質這項資料。") and "不判斷高低" in out["text"]
    assert out["items"][0]["detail"].startswith("沒有蛋白質的資料") and site.ask("甲",food+"的鈉多少")["text"].startswith(food+"每 100 克鈉約 0 毫克")
    with transaction() as s: s.add(FoodNutrition(id=site.tag+"3",name=food+"平均值",aliases="",description="",energy=33,source_url=source,source_version="T"))
    assert f"{food}每 100 克熱量：23～33 大卡（有 2 筆資料，品種或取樣不同）。以「{food}平均值」為例是 33 大卡。" in site.ask("甲",food+"熱量")["text"]
    assert "查不到" in site.ask("甲","火星果熱量")["text"]

def test_llm_sees_only_what_was_said_and_cannot_break_the_answer(site):
    llm=site.llm
    llm.reply={"tool":"household","query":""}
    out=site.ask("甲","欸那個咧",history=["你好"],allow_ai=True)
    assert (out["tool"],out["answered_by"])==("household","ai") and "甲"+site.tag in json.dumps(out,ensure_ascii=False)
    assert [json.loads(x) for x in llm.sent]==[{"history":["你好"],"message":"欸那個咧"}]
    for tool in (*ASKS,"nutrition","prices","help","recipes","unknown"):
        llm.reply={"tool":tool,"query":"那個"}
        assert site.ask("甲","欸那個咧",allow_ai=True)["tool"]==tool
    for bad in (LLMError("逾時",busy=True),TimeoutError(),{"tool":"drop_table","query":""},{"tool":"inventory","user_id":1},[],None):
        llm.reply=bad
        out=site.ask("甲","欸那個咧",allow_ai=True)
        assert (out["tool"],out["answered_by"],out["items"])==("unknown","rule",[]) and "冰箱有什麼" in out["text"]
    assert site.tag not in "".join(llm.sent)   # 所有查到的資料都含 tag；一個字都沒送出去

def test_the_llm_is_only_called_after_consent(site):
    site.llm.reply={"tool":"household","query":""}
    for extra in ({},{"allow_ai":False}):   # 省略等於 false
        out=site.ask("甲","欸那個咧",history=["你好"],**extra)
        assert (out["tool"],out["answered_by"],out["needs_consent"],out["items"])==("unknown","rule",True,[]) and "冰箱有什麼" in out["text"]
        assert site.ask("甲","冰箱有什麼",**extra)["needs_consent"] is False   # 規則認得就不必同意
    assert site.llm.sent==[]
    out=site.ask("甲","欸那個咧",history=["你好"],allow_ai=True)
    assert (out["tool"],out["answered_by"],out["needs_consent"])==("household","ai",False)
    assert [json.loads(x) for x in site.llm.sent]==[{"history":["你好"],"message":"欸那個咧"}]
    for bad in ("true",1,None): site.ask("甲","欸那個咧",400,allow_ai=bad)
    site.client.app.dependency_overrides[get_llm_client]=lambda:None   # 沒有設定 LLM：問同意也沒用
    for allow in (False,True):
        out=site.ask("甲","欸那個咧",allow_ai=allow);assert (out["tool"],out["needs_consent"])==("unknown",False)

def test_expired_servings_price_source_and_who_cannot_eat(site):
    me="甲"+site.tag;uid=site.users["甲"][0]
    out=site.ask("甲","哪些已經過期了")
    assert [i["title"] for i in out["items"]]==[me+"果凍"] and out["text"].startswith("有 1 項已經過期，過期的食材請不要食用")
    assert [i["title"] for i in site.ask("甲","有東西快過期嗎")["items"]]==[me+"布丁",me+"果凍"]
    assert len(site.ask("甲","欸我冰箱現在有啥")["items"])==3
    assert len(site.ask("甲","冷藏的東西有哪些")["items"])==3 and "沒有登記為冷凍" in site.ask("甲","冷凍庫有什麼")["text"]
    assert "用餐人數是 2 人" in site.ask("甲","我們家設定幾個人吃飯")["text"]
    with transaction() as s:
        s.execute(text("UPDATE ingredients SET expiry_date=NULL WHERE user_id=:u AND expiry_date<:d"),{"u":uid,"d":site.today})
        s.execute(text("UPDATE family_settings SET servings=5 WHERE user_id=:u"),{"u":uid})
        for name,limit in (("爸爸","甲殼類"),("姊姊","芒果")):
            member=FamilyMember(user_id=uid,name=name);s.add(member);s.flush()
            s.add(MemberFoodRestriction(member_id=member.id,kind="allergen",name=limit))
    assert site.ask("甲","哪些已經過期了")["text"].startswith("沒有已經過期的食材") and "用餐人數是 5 人" in site.ask("甲","預設幾人份")["text"]
    out=site.ask("甲","我家誰不能吃蝦")   # 登記的是大類「甲殼類」
    assert "爸爸（過敏：甲殼類）" in out["text"] and out["items"][0]["title"]=="爸爸" and "不代表可以安心吃" in out["text"]
    assert [i["title"] for i in out["items"]]==["爸爸"]   # 無關的人不列
    out=site.ask("甲","家裡誰不吃牛")
    assert out["text"].startswith("沒有人登記和「牛」有關的限制") and "不代表可以安心吃" in out["text"] and out["items"]==[]
    out=site.ask("甲","姊姊可以吃蝦嗎")
    assert "姊姊沒有登記和「蝦」有關的限制" in out["text"] and "不代表可以安心吃" in out["text"] and [i["title"] for i in out["items"]]==["姊姊"]
    with transaction() as s: demo=s.scalar(text("SELECT count(*) FROM price_comparisons WHERE source_type='demo'"))
    out=site.ask("甲","比價的價格是真的嗎");assert out["tool"]=="prices" and f"有 {demo} 筆是示範價" in out["text"] and "不是真實售價" in out["text"]

def test_revoked_login_never_reaches_the_llm(site):
    with transaction() as s: s.execute(text("UPDATE user_sessions SET revoked_at=now() WHERE user_id=:u"),{"u":site.users["甲"][0]})
    site.ask("甲","欸那個咧",401,allow_ai=True);assert site.llm.sent==[]

def test_nothing_is_written(site):
    written=[]
    def watch(conn,cursor,statement,*_):
        if not statement.lstrip().upper().startswith(("SELECT","SET TRANSACTION READ ONLY")): written.append(statement)
    before=counts()
    event.listen(engine(),"before_cursor_execute",watch)
    try:
        for message in (*ASKS.values(),"雞蛋哪裡便宜","高麗菜熱量","我有雞蛋嗎","怎麼新增食材","想吃雞肉","幫我刪掉牛奶","把牛奶加到採買清單","嗯哼","哪些已經過期了","我們家設定幾個人吃飯","比價的價格是真的嗎","誰不能吃蝦","你會做什麼"):
            site.ask("甲",message,allow_ai=True)
    finally: event.remove(engine(),"before_cursor_execute",watch)
    assert written==[] and counts()==before
    with pytest.raises(DBAPIError,match="read-only"),transaction() as s:   # 就算程式寫錯，資料庫也會擋下
        s.execute(text("SELECT id FROM users FOR UPDATE"));answers.read_only(s)
        s.execute(text("DELETE FROM shopping_items"))

def test_input_limits(site):
    site.ask("甲","字"*300);site.ask("甲","字"*301,400);site.ask("甲","  ",400);site.ask("甲","好",400,history=["一"]*6);site.ask("甲","好",400,history=[""])
