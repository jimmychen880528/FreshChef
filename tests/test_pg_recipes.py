"""隔離 PostgreSQL + FastAPI 真實資料流；AI provider 由測試替身取代（不外送、不收費）。"""
import copy,io,os,secrets,uuid
from datetime import timedelta
import pytest
from PIL import Image
from fastapi.testclient import TestClient
from sqlalchemy import text
from backend.main import create_app
from backend.db import database_url,transaction
from backend.inventory_rules import today_tw

pytestmark=pytest.mark.skipif(os.getenv("FRESHCHEF_PG_TEST")!="1",reason="須明確啟用獨立 PostgreSQL 驗收")

def test_recipe_workflow(monkeypatch):
    url=database_url()
    assert (url.host,url.port,url.database,url.username)==("127.0.0.1",5434,"freshchef_test","freshchef_test")
    monkeypatch.setenv("JWT_SECRET_KEY",secrets.token_hex(32));monkeypatch.setenv("AI_ENABLED","0")
    tag=secrets.token_hex(8);pw=secrets.token_urlsafe(18)
    emails=[f"recipe-{i}-{tag}@example.invalid" for i in range(2)]
    client=TestClient(create_app());today=today_tw()
    monkeypatch.setattr("backend.recipes.today_tw",lambda:today)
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
        base={"title":"番茄炒蛋","difficulty":"easy","minutes":10,"ingredients":[{"name":"雞蛋","quantity":2,"unit":"顆"},{"name":"番茄","quantity":1,"unit":"顆"}],"steps":["加熱並煮熟"],"kitchenware_ids":[tool],"warnings":[]}
        bad=copy.deepcopy(base);bad["ingredients"].append({"name":"奶油","quantity":1,"unit":"匙"})
        wrong_tool=copy.deepcopy(base);wrong_tool["kitchenware_ids"]=[2**62]
        wrong_difficulty=copy.deepcopy(base);wrong_difficulty["difficulty"]="hard"
        seen=[]
        def mock_generate(system,context,image=None):
            seen.append(context)
            if image is not None:
                assert image[0]=="image/jpeg"
                return {"items":[{"name":"雞蛋","confidence":0.5,"alternatives":["鴨蛋"],"expiry_date":None}]},"test-double"
            assert "TEST_PRIVATE_NAME" not in str(context) and "TEST_PRIVATE_NOTE" not in str(context)
            assert "member_ids" not in context and "ingredient_ids" not in context
            return {"recipes":[bad,wrong_tool,wrong_difficulty,base]},"test-double"
        monkeypatch.setattr("backend.ai_provider.generate",mock_generate)
        monkeypatch.setattr("backend.ai_provider.configured",lambda vision=False:True)  # 以測試替身模擬「AI 已設定」
        before=call("GET","/ingredients",token=u)
        assert call("POST","/ingredients/recognize?mode=receipt",token=u,files={"file":("test.png",raw,"image/png")})["items"][0]["alternatives"]==["鴨蛋"]
        recipes=call("POST","/recipes/recommendations",data=data,token=u)
        assert len(recipes)==1 and recipes[0]["title"]=="番茄炒蛋"
        rid=recipes[0]["id"];assert call("GET",f"/recipes/{rid}",token=u)==recipes[0]
        assert call("GET","/ingredients",token=u)==before
        call("GET",f"/recipes/{rid}",404,token=v)
        assert call("GET","/recipes/history",token=u)==[]
        assert call("GET","/recipes/history",token=v)==[]
        assert call("POST","/recipes/recommendations",data={**data,"difficulty":"medium"},token=u)==[]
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
        assert call("GET","/recipes/history",token=u)==recipes
        assert call("GET","/recipes/history",token=v)==[]
        with transaction() as s:
            assert s.scalar(text("SELECT count(*) FROM ingredient_usage_logs WHERE cooking_id=:i"),{"i":result["cooking_id"]})==2
            assert s.scalar(text("SELECT count(*) FROM ocr_records WHERE user_id=(SELECT id FROM users WHERE email=:e)"),{"e":emails[0]})==1
    finally:
        with transaction() as s:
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
