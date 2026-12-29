"""B-M4-1 食譜庫擴充（W2-DB-02）：≥800 道不重複、只用 200 樣主檔的食材、每樣食材至少 10 道。"""
import os
from collections import Counter
import pytest
from backend.food_knowledge.domain.allergens import allergen_tags
from backend.food_knowledge.domain.food_names import names as master_names
from backend.food_knowledge.domain.reference_lists import ALLERGEN_TAG_PREFIX, CUISINES, KITCHENWARE
from backend.recipes.domain.rules import LIBRARY_SOURCE, conflict, spread
from backend.recipes.application.validation import catalog_recipes
from scripts.import_recipe_library import coverage,dish,load,outside_master,validate

LIBRARY=load()
TOOLS=[{"id":i,"name":n} for i,n in enumerate(KITCHENWARE,1)]
DATA={"servings":2,"count":1,"difficulty":"all","allow_missing":True,"exclude_dislikes":True,"prioritize_expiring":True}

def test_library_meets_acceptance():
    assert validate(LIBRARY)==[]
    assert len(LIBRARY)>=800 and len({dish(r) for r in LIBRARY})==len(LIBRARY)
    count=coverage(LIBRARY)
    assert len(count)==200 and min(count.values())>=10,{n:c for n,c in count.items() if c<10}
    assert set(Counter(r["cuisine_tag"] for r in LIBRARY))==set(CUISINES)
    assert all(set(r["required_kitchenware"])<=set(KITCHENWARE) for r in LIBRARY)

def test_validate_reports_problems():
    r=LIBRARY[0]
    assert outside_master({"ingredients":[{"name":"牛奶"},{"name":"雞蛋"},{"name":"醬油"},{"name":"高麗菜"}]})==["牛奶"]
    text="\n".join(validate([r,r,{**r,"external_id":"x","title":"怪菜","cuisine_tag":"法式","ingredients":[{"name":"松露","quantity":1,"unit":"克"}]}]))
    for part in ("重複的編號",f"重複的菜：{r['title']}","松露","法式","少於 800 道"): assert part in text

def test_every_recipe_passes_recommend_validation():
    """每一道都能通過推薦用的檢查（欄位、份量、廚具），不會匯入後永遠不出現。"""
    out=catalog_recipes([{**r,"source":None} for r in LIBRARY],DATA,[],TOOLS,[],require_stock=False)
    assert len(out)==len(LIBRARY)
    assert all(len(r["tool_ids"])==len(src["required_kitchenware"]) for r,src in zip(out,LIBRARY))

def test_allergen_tags_are_up_to_date_and_block_shrimp():
    for r in LIBRARY:
        texts=[r["title"],*(i["name"] for i in r["ingredients"]),*r["steps"]]
        assert [t for t in r["tags"] if t.startswith(ALLERGEN_TAG_PREFIX)]==allergen_tags(texts),r["title"]
    allergy=[{"name":"甲殼類","kind":"allergen"}]
    out=catalog_recipes([{**r,"source":None} for r in LIBRARY],DATA,[],TOOLS,allergy,require_stock=False)
    left=[i["name"] for r in out for i in r["ingredients"]]
    assert len(out)>=800 and not [n for n in left if "蝦" in n or "蟹" in n or "蟳" in n]
    assert conflict(["白蝦"],allergy)

def test_spread_mixes_cooking_styles_within_a_group():
    make=lambda title,group=(False,):{"title":title,"group":group}
    rows=[make("照燒雞腿"),make("照燒豆腐"),make("照燒里肌"),make("番茄炒蛋"),make("照燒牛排",(True,)),make("清蒸鱸魚",(True,))]
    assert [r["title"] for r in spread(rows)]==["照燒雞腿","照燒豆腐","番茄炒蛋","照燒里肌","照燒牛排","清蒸鱸魚"]

@pytest.mark.skipif(os.getenv("FRESHCHEF_PG_TEST")!="1",reason="須明確啟用獨立 PostgreSQL 驗收")
def test_import_twice_updates_instead_of_duplicating():
    from sqlalchemy import delete,func,select
    from backend.kernel.db import database_url, transaction
    from backend.models import RecipeCatalog
    from scripts.import_recipe_library import write
    url=database_url()
    assert (url.host,url.port,url.database)==("127.0.0.1",5434,"freshchef_test")
    mine=RecipeCatalog.source==LIBRARY_SOURCE
    with transaction() as s: assert s.scalar(select(func.count()).where(mine))==0,"測試資料庫裡已有食譜庫，先清掉再測"
    try:
        assert "新增 3 筆，更新 0 筆，刪除 0 筆" in write(LIBRARY[:3],replace=False)
        assert "新增 0 筆，更新 3 筆，刪除 0 筆" in write([{**LIBRARY[0],"minutes":99},*LIBRARY[1:3]],replace=False)
        with transaction() as s:
            rows=list(s.scalars(select(RecipeCatalog).where(mine).order_by(RecipeCatalog.external_id)))
            assert [r.minutes for r in rows][0]==99 and len(rows)==3
    finally:
        with transaction() as s: s.execute(delete(RecipeCatalog).where(mine))
