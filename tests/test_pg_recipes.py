"""隔離 PostgreSQL + FastAPI 真實資料流；LLM 與 AI provider 由測試替身取代（不外送、不收費）。"""
import copy,io,os,secrets,uuid
from datetime import timedelta
import pytest
from PIL import Image
from fastapi.testclient import TestClient
from sqlalchemy import text,insert,delete
from backend.main import create_app
from backend.db import database_url,transaction
from backend.inventory_rules import today_tw
from backend.models import RecipeCatalog
from backend.clock import FixedClock,get_clock
from backend.llm_client import LLMError,get_llm_client
from backend.recipe_sources import get_recipe_source

class FakeLLM:
    """假的 LLM：記錄收到的資料，依 decide(context) 回傳挑選結果或丟錯。"""
    name="fake-qwen"
    def __init__(self,decide):
        self.decide=decide;self.seen=[]
    def chat_json(self,system,user):
        self.seen.append(user)
        return self.decide(user)

pytestmark=pytest.mark.skipif(os.getenv("FRESHCHEF_PG_TEST")!="1",reason="須明確啟用獨立 PostgreSQL 驗收")

def test_recipe_workflow(monkeypatch):
    url=database_url()
    assert (url.host,url.port,url.database,url.username)==("127.0.0.1",5434,"freshchef_test","freshchef_test")
    monkeypatch.setenv("JWT_SECRET_KEY",secrets.token_hex(32));monkeypatch.setenv("AI_ENABLED","0")
    tag=secrets.token_hex(8);pw=secrets.token_urlsafe(18)
    emails=[f"recipe-{i}-{tag}@example.invalid" for i in range(2)]
    app=create_app();client=TestClient(app);today=today_tw()
    llm=[None]   # 目前注入的 LLM；None＝沒設定（規則推薦）
    app.dependency_overrides[get_clock]=lambda:FixedClock(today)
    app.dependency_overrides[get_llm_client]=lambda:llm[0]
    app.dependency_overrides[get_recipe_source]=lambda:None   # 測試不連 TheMealDB
    source=f"test-{tag}"
    def entry(n,title,names,tags=(),difficulty="easy"):
        return dict(source=source,external_id=str(n),source_url="https://example.org/"+tag,source_license="test",
                    title=title,cuisine_tag="台式",tags=list(tags),steps=["加熱並煮熟"],required_kitchenware=[],
                    ingredients=[{"name":x,"quantity":1,"unit":"顆"} for x in names],servings=2,minutes=10,difficulty=difficulty)
    dish,milk_dish,other_dish=f"番茄炒蛋-{tag}",f"奶油炒蛋-{tag}",f"番茄蛋花湯-{tag}"
    with transaction() as s:
        s.execute(insert(RecipeCatalog),[entry(1,dish,["雞蛋","番茄"]),entry(2,milk_dish,["雞蛋","奶油"]),
                                         entry(3,other_dish,["雞蛋","番茄","青蔥"])])
    def call(method,path,status=200,data=None,token=None,files=None):
        r=client.request(method,"/api/v1"+path,json=data,files=files,headers={"Authorization":"Bearer "+token} if token else {})
        assert r.status_code==status,(method,path,r.status_code,r.text)
        assert r.json()["success"]==(status<400)
        return r.json().get("data")
    try:
        tokens=[]
        for email in emails:
            call("POST","/auth/register",201,{"email":email,"password":pw,"display_name":"驗收"})
            tokens.append(call("POST","/auth/login",data={"email":email,"password":pw})["access_token"])
        u,v=tokens
        def ingredient(name,owner=u,days=2):
            data={"name":name,"storage":"refrigerated"}
            if days is not None: data.update(expiry_date=(today+timedelta(days=days)).isoformat(),expiry_source="label")
            return call("POST","/ingredients",201,data,owner)["id"]
        egg=ingredient("雞蛋");tomato=ingredient("番茄",days=5);expired=ingredient("番茄",days=-1)
        unknown=ingredient("雞蛋",days=None);other=ingredient("雞蛋",v)
        member=call("POST","/family/members",201,{"name":"TEST_PRIVATE_NAME","allergens":["牛奶"],"notes":"TEST_PRIVATE_NOTE"},u)
        tools=call("GET","/kitchenware",token=u);assert tools
        tool=tools[0]["id"];call("PUT",f"/kitchenware/{tool}/ownership",data={"owned":True},token=u)
        data={"servings":2,"ingredient_ids":[egg,tomato],"kitchenware_ids":[tool],"member_ids":[member["id"]],"difficulty":"easy"}
        # AI 停用時改由食譜資料庫推薦（內容依 DB 而定，詳見 test_pg_catalog_recommend）；不再回 503。
        assert isinstance(call("POST","/recipes/recommendations",data=data,token=u),list)
        call("POST","/recipes/recommendations",400,{**data,"ingredient_ids":[other]},u)
        call("POST","/recipes/recommendations",400,{**data,"ingredient_ids":[expired]},u)
        call("POST","/recipes/recommendations",400,{**data,"ingredient_ids":[unknown]},u)
        png=io.BytesIO();Image.new("RGB",(10,10)).save(png,"PNG");raw=png.getvalue()
        call("POST","/ingredients/recognize",503,token=u,files={"file":("test.png",raw,"image/png")})
        call("POST","/ingredients/recognize",415,token=u,files={"file":("fake.jpg",b"not image","image/jpeg")})
        def mock_generate(system,context,image=None):
            assert image is not None and image[0]=="image/jpeg"
            return {"items":[{"name":"雞蛋","confidence":0.5,"alternatives":["鴨蛋"],"expiry_date":None}]},"test-double"
        monkeypatch.setattr("backend.ai_provider.generate",mock_generate)
        monkeypatch.setattr("backend.ai_provider.configured",lambda vision=False:True)  # 以測試替身模擬「AI 已設定」
        def pick(context):
            titles=[c["title"] for c in context["candidates"]]
            # 過敏（成員對牛奶過敏，奶油是乳製品）由程式先排除，LLM 根本看不到。
            assert milk_dish not in titles and dish in titles and other_dish in titles
            assert "TEST_PRIVATE_NAME" not in str(context) and "TEST_PRIVATE_NOTE" not in str(context)
            others=[i for i,t in enumerate(titles) if t!=dish][:context["count"]-1]
            return {"picks":[{"index":titles.index(dish),"reason":"用掉明天到期的雞蛋"},
                             *({"index":i,"reason":"備選"} for i in others)]}
        before=call("GET","/ingredients",token=u)
        assert call("POST","/ingredients/recognize?mode=receipt",token=u,files={"file":("test.png",raw,"image/png")})["items"][0]["alternatives"]==["鴨蛋"]
        # LLM 挑的順序會照用，但理由一律由程式產生（LLM 寫的「明天」是錯的：雞蛋 2 天後到期）；回應多 reason／source（不存資料庫）。
        llm[0]=FakeLLM(pick)
        recipes=call("POST","/recipes/recommendations",data=data,token=u)
        assert recipes[0]["title"]==dish and recipes[0]["reason"]=="用掉 2 天後到期的雞蛋；食材齊全" and llm[0].seen
        assert all(r["reason"]!="備選" for r in recipes)
        assert {r["ranked_by"] for r in recipes}=={"ai"}   # 前端顯示「本機 AI（Qwen）排序」
        strip=lambda r:{k:v for k,v in r.items() if k not in ("reason","source","source_url","ranked_by")}
        rid=recipes[0]["id"];assert call("GET",f"/recipes/{rid}",token=u)==strip(recipes[0])
        # LLM 挑了不存在的候選、或逾時：退回程式分數排序，附規則理由。
        for decide in (lambda c:{"picks":[{"index":999,"reason":"亂編"}]},
                       lambda c:(_ for _ in ()).throw(LLMError("timeout"))):
            llm[0]=FakeLLM(decide)
            fallback=[r for r in call("POST","/recipes/recommendations",data=data,token=u) if r["title"].endswith(tag)]
            assert fallback and all(r["reason"]!="亂編" for r in fallback)
            assert all(r["ranked_by"]=="rule" for r in fallback)   # LLM 失敗：前端顯示「依規則排序」
            assert {r["title"] for r in fallback}<={dish,other_dish}
        llm[0]=None
        assert {r["ranked_by"] for r in call("POST","/recipes/recommendations",data=data,token=u)}=={"rule"}   # 沒設定 LLM
        assert call("GET","/ingredients",token=u)==before
        call("GET",f"/recipes/{rid}",404,token=v)
        assert call("GET","/recipes/history",token=u)==[]
        assert call("GET","/recipes/history",token=v)==[]
        # 資料庫可能有真實食譜：只看本測試 tag 的菜（都是 easy），選 medium 時不應出現。
        assert [r for r in call("POST","/recipes/recommendations",data={**data,"difficulty":"medium"},token=u) if r["title"].endswith(tag)]==[]
        # 完成時重新檢查全家庭過敏及所有食材，失敗不可部分更新。
        add=call("POST","/family/members",201,{"name":"驗收過敏","allergens":["蛋"]},u)
        payload={"request_id":str(uuid.uuid4()),"consumptions":[{"ingredient_id":egg,"stock_status":"depleted"},{"ingredient_id":tomato,"stock_status":"remaining"}]}
        call("POST",f"/recipes/{rid}/complete",400,payload,u)
        call("DELETE",f"/family/members/{add['id']}",token=u)
        call("POST",f"/recipes/{rid}/complete",404,payload,v)
        call("POST",f"/recipes/{rid}/complete",404,{**payload,"consumptions":[*payload["consumptions"],{"ingredient_id":other,"stock_status":"depleted"}]},u)
        call("POST",f"/recipes/{rid}/complete",400,{**payload,"consumptions":[*payload["consumptions"],{"ingredient_id":expired,"stock_status":"depleted"}]},u)
        assert call("GET","/ingredients",token=u)==before
        with transaction() as s:
            s.execute(text("UPDATE ingredients SET updated_at=now()-interval '30 days' WHERE id IN (:a,:b)"),{"a":egg,"b":tomato})
            aged=dict(s.execute(text("SELECT id,updated_at FROM ingredients WHERE id IN (:a,:b)"),{"a":egg,"b":tomato}).all())
        result=call("POST",f"/recipes/{rid}/complete",data=payload,token=u)
        with transaction() as s:  # 完成料理（用完／還有剩）都算使用者剛確認，updated_at 重新計時
            assert all(s.scalar(text("SELECT updated_at FROM ingredients WHERE id=:i"),{"i":i})>aged[i] for i in (egg,tomato))
        assert {r["id"]:r["stock_status"] for r in result["updated_ingredients"]}=={egg:"depleted",tomato:"remaining"}
        assert call("POST",f"/recipes/{rid}/complete",data={**payload,"consumptions":list(reversed(payload["consumptions"]))},token=u)==result
        call("POST",f"/recipes/{rid}/complete",409,{**payload,"consumptions":[{"ingredient_id":egg,"stock_status":"remaining"}]},u)
        assert call("GET","/recipes/history",token=u)==[strip(recipes[0])]
        assert call("GET","/recipes/history",token=v)==[]
        with transaction() as s:
            assert s.scalar(text("SELECT count(*) FROM ingredient_usage_logs WHERE cooking_id=:i"),{"i":result["cooking_id"]})==2
            assert s.scalar(text("SELECT count(*) FROM ocr_records WHERE user_id=(SELECT id FROM users WHERE email=:e)"),{"e":emails[0]})==1
    finally:
        with transaction() as s:
            s.execute(delete(RecipeCatalog).where(RecipeCatalog.source==source))
            for email in emails:
                uid=s.scalar(text("SELECT id FROM users WHERE email=:e"),{"e":email})
                if uid is None: continue
                for stmt in (
                    "DELETE FROM ingredient_usage_logs WHERE user_id=:uid",
                    "DELETE FROM cooking_history WHERE user_id=:uid",
                    "DELETE FROM recipe_kitchenware WHERE recipe_id IN (SELECT id FROM recipes WHERE user_id=:uid)",
                    "DELETE FROM recipe_steps WHERE recipe_id IN (SELECT id FROM recipes WHERE user_id=:uid)",
                    "DELETE FROM recipe_ingredients WHERE user_id=:uid",
                    "DELETE FROM recipes WHERE user_id=:uid",
                    "DELETE FROM recipe_recommendations WHERE user_id=:uid",
                    "DELETE FROM ocr_records WHERE user_id=:uid",
                    "DELETE FROM notifications WHERE user_id=:uid",
                    "DELETE FROM ingredient_categories WHERE ingredient_id IN (SELECT id FROM ingredients WHERE user_id=:uid)",
                    "DELETE FROM ingredients WHERE user_id=:uid",
                    "DELETE FROM user_kitchenware WHERE user_id=:uid",
                    "DELETE FROM member_food_restrictions WHERE member_id IN (SELECT id FROM family_members WHERE user_id=:uid)",
                    "DELETE FROM family_members WHERE user_id=:uid",
                    "DELETE FROM user_sessions WHERE user_id=:uid",
                    "DELETE FROM password_resets WHERE user_id=:uid",
                    "DELETE FROM family_settings WHERE user_id=:uid",
                    "DELETE FROM users WHERE id=:uid"):
                    s.execute(text(stmt),{"uid":uid})
