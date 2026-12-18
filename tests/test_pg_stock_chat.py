"""POST /recipes/chat「用現有食材做菜」：每次 5 道，依食材分級排序；食譜庫不夠才上網補（假 LLM、假網路來源，不連網路）。

分級：0 全部有庫存 → 1 有庫存的至少一半 → 2 有庫存的不到一半 → 3 全部要買（只有指名菜或食材時才出現）。
庫存只放這次測試專用的食材名稱，資料庫裡其他食譜都用不到它，結果只會是測試資料。
"""
import os,secrets
from datetime import timedelta
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text,insert,delete
from backend.main import create_app
from backend.db import database_url,transaction
from backend.inventory_rules import today_tw
from backend.models import RecipeCatalog
from backend.clock import FixedClock,get_clock
from backend.llm_client import get_llm_client,LLMError
from backend.recipe_sources import get_recipe_source
from backend.web_recipes import to_row
from tests.test_pg_recipe_chat import CLEANUP,FakeQwen

pytestmark=pytest.mark.skipif(os.getenv("FRESHCHEF_PG_TEST")!="1",reason="須明確啟用獨立 PostgreSQL 驗收")

class FakeWeb:
    """假的網路食譜：記錄用哪些食材搜尋。"""
    def __init__(self,rows):self.rows=rows;self.searched=[]
    def search(self,names):self.searched.append(list(names));return self.rows
    def search_names(self,words):return []

def test_stock_chat(monkeypatch):
    url=database_url()
    assert (url.host,url.port,url.database,url.username)==("127.0.0.1",5434,"freshchef_test","freshchef_test")
    monkeypatch.setenv("JWT_SECRET_KEY",secrets.token_hex(32));monkeypatch.setenv("AI_ENABLED","0")
    tag=secrets.token_hex(8);email=f"stock-{tag}@example.invalid";pw=secrets.token_urlsafe(18)
    app=create_app();client=TestClient(app);today=today_tw();source=f"test-{tag}"
    have=f"食材{tag}";lack=[f"缺料{n}{tag}" for n in range(3)]
    llm=[None];web=[FakeWeb([])]
    app.dependency_overrides[get_clock]=lambda:FixedClock(today)
    app.dependency_overrides[get_llm_client]=lambda:llm[0]
    app.dependency_overrides[get_recipe_source]=lambda:web[0]
    def entry(n,title,names):
        return dict(source=source,external_id=str(n),source_url="https://example.org/"+tag,source_license="test",
                    title=f"{title}-{tag}",cuisine_tag="台式",tags=[],steps=["煮熟"],required_kitchenware=[],
                    ingredients=[{"name":x,"quantity":1,"unit":"份"} for x in names],servings=2,minutes=10,difficulty="easy")
    def web_row(n,title,names):
        page=f"https://recipes.example.org/{tag}/{n}"
        return to_row({"title":f"{title}-{tag}","source_url":page,"ingredients":[{"name":x,"quantity":1,"unit":"份"} for x in names],
                       "steps":["煮熟"],"kitchenware":[]},{page})
    with transaction() as s:
        s.execute(insert(RecipeCatalog),[entry(1,"齊全菜",[have,"鹽"]),       # 0 級（鹽是常備調味料，不算缺）
                                         entry(2,"一半菜",[have,lack[0]]),     # 1 級：1/2
                                         entry(3,"少數菜",[have,*lack[:2]]),   # 2 級：1/3
                                         entry(4,"全買菜",[lack[0]])])         # 3 級：只有指名時才出現
    web_rows=[web_row(1,"網路齊全菜",[have]),web_row(2,"網路少數菜",[have,*lack])]   # 0 級、2 級（1/4）
    def call(method,path,status=200,data=None,token=None):
        r=client.request(method,"/api/v1"+path,json=data,headers={"Authorization":"Bearer "+token} if token else {})
        assert r.status_code==status,(method,path,r.status_code,r.text)
        return r.json().get("data")
    def ask(message,wish,rows=(),**extra):
        llm[0]=FakeQwen(wish);web[0]=FakeWeb(list(rows))
        out=call("POST","/recipes/chat",data={"servings":2,"count":3,"message":message,**extra},token=u)
        return out,[r["title"].rsplit("-",1)[0] for r in out["recipes"]]
    try:
        call("POST","/auth/register",201,{"email":email,"password":pw,"display_name":"驗收"})
        u=call("POST","/auth/login",data={"email":email,"password":pw})["access_token"]
        call("POST","/ingredients",201,{"name":have,"storage":"refrigerated","expiry_source":"label",
             "expiry_date":(today+timedelta(days=2)).isoformat()},u)

        # 1. 實測句子；Qwen 只回「料理」（泛稱）也沒標 use_stock → 程式從訊息判斷。
        #    食譜庫裡至少一半有庫存的只有 2 道（< 5）→ 用庫存食材上網補；一律 5 道（不管 count），依分級排，同級食譜庫在前
        out,titles=ask("幫我用現有食材做成一道料理",{"keywords_zh":["料理"]},web_rows)
        assert web[0].searched==[[have]] and out["understood"]=="用現有食材"
        assert titles==["齊全菜","網路齊全菜","一半菜","少數菜","網路少數菜"]   # 全買菜不會出現
        assert out["note"]=="用現有食材：2 道不用另外買、1 道只需補買少量食材、2 道需要補買較多食材（其中 2 道從網路找到）"
        assert [r["source"] for r in out["recipes"]]==["recipe-catalog","web_search","recipe-catalog","recipe-catalog","web_search"]

        # 1b. 實測：先說「炒飯」再說「用冰箱有的食材」，Qwen 留下「飯」→ 關鍵字只影響同級排序，不能把食材齊全的菜篩掉
        out,titles=ask("那幫我用冰箱有的食材想",{"keywords_zh":["飯",f"少數菜-{tag}"],"use_stock":True},web_rows,history=["炒飯"])
        assert titles[:2]==["齊全菜","網路齊全菜"] and len(titles)==5 and out["understood"]==f"用現有食材、飯、少數菜-{tag}"
        assert titles.index("少數菜")<titles.index("網路少數菜")   # 同一級裡命中關鍵字的在前

        # 2. 不允許缺料 → 只剩全部有庫存的
        out,titles=ask("用現有食材",{"use_stock":True},web_rows,allow_missing=False)
        assert titles==["齊全菜","網路齊全菜"] and out["note"]=="用現有食材：2 道不用另外買（其中 1 道從網路找到）"

        # 3. Qwen 解析需求失敗，但訊息明說用現有食材 → 照樣走這個流程
        out,titles=ask("冰箱剩下的東西能煮什麼",LLMError("timeout"),web_rows)
        assert titles[:2]==["齊全菜","網路齊全菜"] and out["understood"]=="用現有食材"

        # 4. 有飲食限制 → 不上網，只用食譜庫，note 說明
        member=call("POST","/family/members",201,{"name":"家人","allergens":["花生"]},u)["id"]
        out,titles=ask("用現有食材",{"use_stock":True},web_rows)
        assert web[0].searched==[] and titles==["齊全菜","一半菜","少數菜"]
        assert out["note"]=="用現有食材：1 道不用另外買、1 道只需補買少量食材、1 道需要補買較多食材；家中有過敏／忌口設定，為了安全沒有搜尋外部食譜"
        call("DELETE",f"/family/members/{member}",token=u)

        # 5. 食譜庫已有 5 道至少一半有庫存的 → 不上網
        with transaction() as s:
            s.execute(insert(RecipeCatalog),[entry(5+n,f"齊全菜{n}",[have]) for n in range(3)])
        out,titles=ask("用現有食材",{"use_stock":True},web_rows)
        assert web[0].searched==[] and len(titles)==5 and "網路齊全菜" not in titles
        assert out["note"]=="用現有食材：4 道不用另外買、1 道只需補買少量食材"

        # 6. 沒勾食材（前端不送 ingredient_ids）＝全部庫存；明確送空陣列＝沒有食材
        out,_=ask("用手邊的食材煮",{"use_stock":True},ingredient_ids=[])
        assert out["recipes"]==[] and out["note"].startswith("目前沒有可用的庫存食材")

        # 7. 全部要買的菜：只說口味不會出現；指名那道菜才會出現
        out,titles=ask("想吃清淡的",{"styles":["清淡"]})
        assert "全買菜" not in titles
        out,titles=ask("想吃全買菜",{"keywords_zh":[f"全買菜-{tag}"]})
        assert titles[0]=="全買菜" and out["recipes"][0]["missing_ingredients"]==[lack[0]]
        # 指名的菜不滿 5 道 → 用現有食材能做的菜補滿，排在後面並標「額外推薦」
        assert len(titles)==5 and all(r["reason"].endswith("；額外推薦：用現有食材") for r in out["recipes"][1:])
        assert out["note"]=="從你的食譜庫找到 1 道；符合的只有 1 道，另外補 4 道用現有食材的推薦"
    finally:
        with transaction() as s:
            s.execute(delete(RecipeCatalog).where(RecipeCatalog.source==source))
            uid=s.scalar(text("SELECT id FROM users WHERE email=:e"),{"e":email})
            if uid is not None:
                for stmt in CLEANUP: s.execute(text(stmt),{"uid":uid})
