"""POST /recipes/chat：描述想煮什麼 → 先找食譜庫 → 不夠再找 TheMealDB（假 LLM、假外部來源，不連網路）。"""
import os,secrets
from datetime import timedelta
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text,insert,delete,select
from backend.main import create_app
from backend.kernel.db import database_url, transaction
from backend.kernel.clock import today_tw
from backend.models import RecipeCatalog,Recommendation
from backend.kernel.clock import FixedClock, get_clock
from backend.integrations.llm.client import get_llm_client, LLMError
from backend.recipes.infrastructure.mealdb_source import get_recipe_source, meal_to_row
from backend.recipes.application import chat as recipe_chat
from backend.recipes.application import translate as recipe_translate
from backend.recipes.application import rerank as llm_rerank

pytestmark=pytest.mark.skipif(os.getenv("FRESHCHEF_PG_TEST")!="1",reason="須明確啟用獨立 PostgreSQL 驗收")

CLEANUP=("DELETE FROM recipe_kitchenware WHERE recipe_id IN (SELECT id FROM recipes WHERE user_id=:uid)",
         "DELETE FROM recipe_steps WHERE recipe_id IN (SELECT id FROM recipes WHERE user_id=:uid)",
         "DELETE FROM recipe_ingredients WHERE user_id=:uid","DELETE FROM recipes WHERE user_id=:uid",
         "DELETE FROM recipe_recommendations WHERE user_id=:uid","DELETE FROM notifications WHERE user_id=:uid",
         "DELETE FROM member_food_restrictions WHERE member_id IN (SELECT id FROM family_members WHERE user_id=:uid)",
         "DELETE FROM family_members WHERE user_id=:uid",
         "DELETE FROM ingredient_categories WHERE ingredient_id IN (SELECT id FROM ingredients WHERE user_id=:uid)",
         "DELETE FROM ingredients WHERE user_id=:uid","DELETE FROM user_sessions WHERE user_id=:uid",
         "DELETE FROM family_settings WHERE user_id=:uid","DELETE FROM users WHERE id=:uid")

class FakeQwen:
    """依 system 提示詞分辨三種呼叫：解析需求、排序、翻譯。"""
    name="ollama:fake-qwen"
    def __init__(self,wish):self.wish=wish;self.parsed=[]
    def chat_json(self,system,user):
        if system==recipe_chat.SYSTEM:
            self.parsed.append(user)
            if isinstance(self.wish,Exception): raise self.wish
            return self.wish
        if system==llm_rerank.SYSTEM:
            return {"picks":[{"index":i} for i in range(min(user["count"],len(user["candidates"])))]}
        if system==recipe_translate.SYSTEM:
            return {"title":"翻譯："+user["title"],"steps":["步驟"]*len(user["steps"])}
        raise AssertionError("未知的呼叫")

class FakeMealDb:
    def __init__(self,rows):self.rows=rows;self.names=[];self.searched=0
    def search(self,names):self.searched+=1;return []
    def search_names(self,words):self.names.append(list(words));return self.rows

def test_recipe_chat(monkeypatch):
    url=database_url()
    assert (url.host,url.port,url.database,url.username)==("127.0.0.1",5434,"freshchef_test","freshchef_test")
    monkeypatch.setenv("JWT_SECRET_KEY",secrets.token_hex(32));monkeypatch.setenv("AI_ENABLED","0")
    tag=secrets.token_hex(8);email=f"chat-{tag}@example.invalid";pw=secrets.token_urlsafe(18)
    app=create_app();client=TestClient(app);today=today_tw();source=f"test-{tag}"
    llm=[None];meal=[FakeMealDb([])]
    app.dependency_overrides[get_clock]=lambda:FixedClock(today)
    app.dependency_overrides[get_llm_client]=lambda:llm[0]
    app.dependency_overrides[get_recipe_source]=lambda:meal[0]
    def entry(n,title,minutes):
        return dict(source=source,external_id=str(n),source_url="https://example.org/"+tag,source_license="test",
                    title=f"{title}-{tag}",cuisine_tag="台式",tags=[],steps=["煮熟"],required_kitchenware=[],
                    ingredients=[{"name":"雞蛋","quantity":2,"unit":"顆"}],servings=2,minutes=minutes,difficulty="easy")
    with transaction() as s:
        s.execute(insert(RecipeCatalog),[entry(1,"蛋花湯",10),entry(2,"蒸蛋",30),entry(3,"炒蛋",5),
            {**entry(4,"豆腐煲",None),"title":f"豆腐煲-{tag[::-1]}","tags":["主食材:豆腐","過敏原:大豆"],
             "ingredients":[{"name":"豆腐","quantity":1,"unit":"盒"}]}])
    def call(method,path,status=200,data=None,token=None):
        r=client.request(method,"/api/v1"+path,json=data,headers={"Authorization":"Bearer "+token} if token else {})
        assert r.status_code==status,(method,path,r.status_code,r.text)
        return r.json().get("data")
    def ask(message,wish,rows=(),**extra):
        llm[0]=FakeQwen(wish);meal[0]=FakeMealDb([meal_to_row(m) for m in rows])
        out=call("POST","/recipes/chat",data={"servings":2,"count":3,"message":message,**extra},token=u)
        return out,[r["title"].rsplit("-",1)[0] for r in out["recipes"]]
    def egg_meal(i,title):
        return {"idMeal":str(i),"strMeal":title,"strInstructions":"Boil.\nServe.","strIngredient1":"Eggs","strMeasure1":"2"}
    try:
        call("POST","/auth/register",201,{"email":email,"password":pw,"display_name":"驗收"})
        u=call("POST","/auth/login",data={"email":email,"password":pw})["access_token"]
        call("POST","/ingredients",201,{"name":"雞蛋","storage":"refrigerated","expiry_source":"label",
             "expiry_date":(today+timedelta(days=1)).isoformat()},u)

        # 1. 食譜庫命中：關鍵字＝這次測試的 tag，只會命中測試資料；只送描述與先前描述給 Qwen
        out,titles=ask("想吃蛋",{"keywords_zh":[tag]},history=["昨天吃麵"])
        assert sorted(titles)==["炒蛋","蒸蛋","蛋花湯"] and out["ranked_by"]=="ai"
        assert out["note"]=="從你的食譜庫找到 3 道；以你說的蛋為主（用冰箱的雞蛋）" and out["understood"]==tag   # 說到庫存的雞蛋：它是這次的主食材
        sent=llm[0].parsed[0]   # 只送描述、先前描述與目前勾選的設定，沒有使用者資料
        assert len(llm[0].parsed)==1 and set(sent)=={"history","message","settings"}
        assert (sent["history"],sent["message"],sent["settings"]["推薦道數"])==(["昨天吃麵"],"想吃蛋",3)
        r=out["recipes"][0]
        assert r["id"] and r["ranked_by"]=="ai" and r["source"]=="recipe-catalog"
        assert r["reason"].startswith("用掉明天到期的雞蛋；食材齊全") and r["reason"].endswith("；符合："+tag)
        assert call("GET",f"/recipes/{r['id']}",token=u)["title"]==r["title"]   # 可走既有詳細／完成流程
        with transaction() as s:   # 描述不存資料庫；有 LLM 時記 chat-v3
            uid=s.scalar(text("SELECT id FROM users WHERE email=:e"),{"e":email})
            rec=s.scalars(select(Recommendation).where(Recommendation.user_id==uid).order_by(Recommendation.id.desc())).first()
            assert "message" not in rec.request_json and "history" not in rec.request_json
            assert rec.prompt_version=="chat-v3"

        # 1b. 實測：豆腐過期（沒有庫存）時，指名的豆腐菜仍要列出並標缺料，不能因「至少一項有庫存」被濾掉
        out,titles=ask("想吃豆腐",{"keywords_zh":[f"豆腐煲-{tag[::-1]}"],"styles":["清淡"]})
        assert titles==["豆腐煲"] and out["note"]=="從你的食譜庫找到 1 道；符合的只有 1 道，少於你選的 3 道"
        assert out["recipes"][0]["reason"]==f"還缺 1 樣：豆腐；符合：豆腐煲-{tag[::-1]}"
        assert out["understood"]==f"豆腐煲-{tag[::-1]}、清淡"
        # 沒標時間算符合時間上限，note 提醒
        out,titles=ask("豆腐，15 分鐘內",{"keywords_zh":[f"豆腐煲-{tag[::-1]}"],"max_minutes":15})
        assert titles==["豆腐煲"] and out["note"]=="從你的食譜庫找到 1 道；符合的只有 1 道，少於你選的 3 道；部分食譜未標示時間"

        # 2. 時間上限：30 分鐘的蒸蛋不算；understood 由程式組成
        out,titles=ask("15 分鐘內",{"keywords_zh":[tag],"max_minutes":15})
        assert sorted(titles)==["炒蛋","蛋花湯"] and out["understood"]==f"{tag}、15 分鐘內"

        # 3. avoid 只縮小範圍
        out,titles=ask("不要湯",{"keywords_zh":[tag],"avoid":["湯"]})
        assert sorted(titles)==["炒蛋","蒸蛋"]

        # 4. 食譜庫不夠（只命中 1 道）→ 依英文菜名找 TheMealDB 補，並翻譯
        out,titles=ask("湯",{"keywords_zh":["蛋花湯-"+tag],"keywords_en":["egg soup"]},
                       rows=[egg_meal(f"9{tag[:6]}","Egg Soup"),egg_meal(f"8{tag[:6]}","Egg Drop")])
        assert meal[0].names==[["egg soup"]] and meal[0].searched==0
        assert titles[0]=="蛋花湯" and sorted(titles[1:])==["翻譯：Egg Drop","翻譯：Egg Soup"]
        assert out["note"]=="食譜庫不夠，另從外部食譜補 2 道"
        ext=[r for r in out["recipes"] if r["source"]=="themealdb"]
        assert all(r["source_url"].startswith("https://www.themealdb.com/meal/") and "符合" not in r["reason"] for r in ext)

        # 5. 有任何飲食限制（這裡是過敏）：不查外部，note 說明
        member=call("POST","/family/members",201,{"name":"家人","allergens":["花生"]},u)["id"]
        out,titles=ask("湯",{"keywords_zh":["蛋花湯-"+tag],"keywords_en":["egg soup"]},rows=[egg_meal(1,"Egg Soup")])
        assert meal[0].names==[] and titles==["蛋花湯"] and out["note"]=="家中有過敏／忌口設定，為了安全沒有搜尋外部食譜；符合的只有 1 道，少於你選的 3 道"
        out,_=ask("怪菜",{"keywords_zh":["不存在-"+tag],"keywords_en":["egg soup"]},rows=[egg_meal(1,"Egg Soup")])
        assert meal[0].names==[] and meal[0].searched==0   # 一般推薦也不查外部
        assert out["note"]==f"家中有過敏／忌口設定，為了安全沒有搜尋外部食譜；找不到符合「不存在-{tag}」的食譜，以下是一般推薦"
        call("DELETE",f"/family/members/{member}",token=u)

        # 6. 都找不到 → 一般推薦
        out,_=ask("怪菜",{"keywords_zh":["不存在-"+tag]})
        assert out["note"]==f"找不到符合「不存在-{tag}」的食譜，以下是一般推薦" and out["understood"]==f"不存在-{tag}"
        # 6b. 實測「不要牛肉，想吃麵」沒有麵時，一般推薦卻列出牛腩：說了不要的，改用一般推薦也不能出現
        out,titles=ask("怪菜，不要蛋花湯",{"keywords_zh":["不存在-"+tag],"avoid":["蛋花湯"]},count=10)
        assert "以下是一般推薦" in out["note"] and titles and not any("蛋花湯" in r["title"] for r in out["recipes"])

        # 7. Qwen 解析失敗（自由文字、逾時）→ 改用關鍵字比對，依規則排序
        for wish in ({"reply":"我推薦你煮湯！"},LLMError("timeout")):
            out,_=ask("湯",wish)
            assert out["note"].startswith("AI 暫時無法使用，改用關鍵字比對；") and out["understood"]=="湯" and out["ranked_by"]=="rule"
            assert all(r["ranked_by"]=="rule" for r in out["recipes"])

        # 7b. 「用冰箱有的食材」：勾著允許缺料也不列缺料的菜，換一批也一樣；取消勾選時一般說法也不列
        egg_only={"炒蛋","蒸蛋","蛋花湯"}
        full=lambda out:all(i["available"] for r in out["recipes"] for i in r["ingredients"])
        out,titles=ask("用我冰箱有的食材煮",{"keywords_zh":["豆腐"]},count=10,allow_missing=True)
        assert full(out) and egg_only<=set(titles) and "豆腐煲" not in titles and out["understood"]=="只用現有食材" and not llm[0].parsed
        assert out["note"].endswith("；只列食材齊全的菜")
        out,titles=ask("用我冰箱有的食材煮",{},count=10,exclude_titles=[r["title"] for r in out["recipes"]][:2])
        assert full(out) and "豆腐煲" not in titles
        out,titles=ask("用冰箱有的食材煮豆腐煲",{"keywords_zh":[f"豆腐煲-{tag[::-1]}"]})
        assert full(out) and "豆腐煲" not in titles
        out,titles=ask("想吃豆腐",{"keywords_zh":[f"豆腐煲-{tag[::-1]}"]},allow_missing=False)
        assert full(out) and "豆腐煲" not in titles


        # 7c. 實測「想喝熱湯」→「推薦10道，4人份」忘了湯：這句沒說想吃什麼時，延續上一句，只改道數與人數
        for said in ("可以推薦2道嗎，我要煮4人份","用我冰箱有的食材煮"):
            out,titles=ask(said,{"keywords_zh":["蛋花湯-"+tag]},history=["昨天吃麵","想喝熱湯","5道"])
            assert titles==["蛋花湯"] and [(p["message"],p["history"]) for p in llm[0].parsed]==[("想喝熱湯",["昨天吃麵"])]
        out,_=ask("可以推薦2道嗎，我要煮4人份",{"keywords_zh":["蛋花湯-"+tag]},history=["想喝熱湯"])
        assert out["applied"]=={"servings":4,"count":2} and out["understood"]==f"蛋花湯-{tag}、湯、4 人份、2 道"

        # 8. 長度限制：沿用既有契約 400 VALIDATION_ERROR
        base={"servings":2,"message":"湯"}
        for bad in ({"message":"湯"*201},{"message":""},{"history":["湯"]*6},{"history":["湯"*201]},{"reply":"x"}):
            call("POST","/recipes/chat",400,{**base,**bad},u)
        call("POST","/recipes/chat",401,base)
    finally:
        with transaction() as s:
            s.execute(delete(RecipeCatalog).where(RecipeCatalog.source==source))
            uid=s.scalar(text("SELECT id FROM users WHERE email=:e"),{"e":email})
            if uid is not None:
                for stmt in CLEANUP: s.execute(text(stmt),{"uid":uid})
