"""官方食譜庫匯入：格式、去重、過敏原、份量提醒，以及調味料與切法的辨認。"""
import os
import pytest
from backend.food_knowledge.domain.reference_lists import KITCHENWARE
from backend.recipes.domain.rules import CATALOG_NOTE, CHECK_AMOUNT_NOTE, CHECK_AMOUNT_TAG, LIBRARY_NOTE, LIBRARY_SOURCE, OFFICIAL_SOURCE, catalog_note, is_pantry, is_staple
from backend.recipes.application.validation import catalog_recipes
from backend.food_knowledge.domain.synonyms import same_food
from scripts.import_official_recipes import SAME_DISH,convert,dish,existing_files,in_master_only,load,outside_master,split_duplicates,too_much,validate

RECIPES=load()
TOOLS=[{"id":i,"name":n} for i,n in enumerate(KITCHENWARE,1)]
DATA={"servings":2,"count":1,"difficulty":"all","allow_missing":True,"exclude_dislikes":True,"prioritize_expiring":True}

def recipe(**change):
    base={"title":"炒蛋","ingredients":[{"name":"雞蛋","quantity":2,"unit":"顆"}],"steps":["炒熟。"],"tags":["台式"],
          "servings":2,"source_text":"","external_id":"x"}
    return {**base,**change}

def item(name,quantity=1,unit="顆"): return {"name":name,"quantity":quantity,"unit":unit}

def test_file_is_valid_and_every_recipe_can_be_recommended():
    assert len(RECIPES)==1723 and validate(RECIPES)==[]
    out=catalog_recipes([{**r,"source":None} for r in RECIPES],DATA,[],TOOLS,[],require_stock=False)
    assert len(out)==len(RECIPES)

def test_duplicates_with_existing_recipes_are_skipped():
    keep,skipped=split_duplicates(RECIPES,existing_files())
    assert len(keep)+len(skipped)==len(RECIPES) and len(skipped)==64
    assert "番茄炒蛋" in {r["title"] for r in skipped}
    known={dish(r) for r in existing_files()}
    assert not known&{dish(r) for r in keep} and len({dish(r) for r in keep})==len(keep)

def test_same_dish_under_another_name_is_skipped_but_one_is_kept():
    keep,skipped=split_duplicates(RECIPES,existing_files())
    assert set(SAME_DISH)<={r["external_id"] for r in skipped}
    assert set(SAME_DISH.values())<={r["title"] for r in [*keep,*existing_files()]}

def test_default_import_only_uses_master_ingredients():
    keep,_=split_duplicates(in_master_only(RECIPES),existing_files())
    assert len(keep)==1111 and not [n for r in keep for n in outside_master(r)]
    assert outside_master(recipe(ingredients=[item("白米"),item("蒜末"),item("植物油"),item("雞蛋")]))==[]
    assert outside_master(recipe(ingredients=[item("白米"),item("檸檬"),item("烏龍麵")]))==["檸檬","烏龍麵"]

def test_pantry_grains_bring_back_rice_and_noodle_dishes_with_gluten_labels():
    keep,_=split_duplicates(in_master_only(RECIPES),existing_files())
    titles={r["title"] for r in keep}
    assert {"蝦仁炒飯","青江菜炒飯","虱目魚粥","紅燒牛肉麵"}<=titles
    wheat=("麵條","麵線","義大利麵","蕎麥麵","天使麵","雞蛋麵","燕麥","麥片")
    rows=[r for r in keep if any(i["name"].startswith(wheat) for i in r["ingredients"])]
    assert rows and all("過敏原:含麩質穀物" in r["tags"] for r in rows)

def test_pantry_is_not_missing_but_is_mentioned_and_stays_a_main_ingredient():
    row={**next(r for r in RECIPES if r["title"]=="蝦仁炒飯"),"source":None}
    rice=next(i["name"] for i in row["ingredients"] if is_pantry(i["name"]))
    r,=catalog_recipes([row],DATA,[],TOOLS,[],require_stock=False)
    missing=[i["name"] for i in r["ingredients"] if not i["available"]]
    assert "蝦仁" in missing and rice not in missing
    assert any(rice in w and "常備" in w for w in r["warnings"])
    assert is_pantry("白米（煮筍用，可省略）") and not is_staple("白米") and not is_pantry("蝦米")
    # 視為常備不代表可以略過過敏檢查。
    assert catalog_recipes([row],DATA,[],TOOLS,[{"kind":"allergen","name":rice}],require_stock=False)==[]

def test_dish_ignores_aromatics_seasonings_and_cut_names():
    a=recipe(ingredients=[item("板豆腐"),item("蒜末"),item("植物油")]);b=recipe(ingredients=[item("豆腐"),item("青蔥")])
    assert dish(a)==dish(b)
    assert dish(a)!=dish(recipe(ingredients=[item("板豆腐"),item("牛番茄")]))

def test_convert_cleans_names_units_and_recomputes_allergens():
    r=convert(recipe(title="炒蝦",ingredients=[item("辣椒（可省略）"),item("太白粉（醃肉）"),item("高湯",100,"cc"),item("醬油"),item("白蝦")],
                     steps=["煮熟。"],tags=["台式","過敏原:大豆","過敏原:含麩質穀物"]))
    assert [i["name"] for i in r["ingredients"]]==["辣椒","太白粉（醃肉）","高湯","醬油","白蝦"]
    assert r["ingredients"][2]["unit"]=="毫升" and r["tags"]==["台式","過敏原:甲殼類"]
    # 去掉說明會和另一項同名時保留原名，不然推薦時會被當成重複食材而整道不見。
    r=convert(recipe(ingredients=[item("辣椒"),item("辣椒（可省略）")]))
    assert [i["name"] for i in r["ingredients"]]==["辣椒","辣椒（可省略）"]

def test_too_much_salt_or_noted_amounts_are_flagged():
    assert too_much(recipe(ingredients=[item("鹽",2,"湯匙")])) and too_much(recipe(source_text="鹽量偏多"))
    assert not too_much(recipe(ingredients=[item("鹽",1,"茶匙")]))
    flagged=next(r for r in RECIPES if r["external_id"]=="gov-ntpclipid-145")
    assert CHECK_AMOUNT_TAG in flagged["tags"]
    assert CHECK_AMOUNT_NOTE in catalog_note(OFFICIAL_SOURCE,flagged["source_license"],flagged["tags"])

def test_notes_say_where_the_recipe_comes_from():
    assert "政府機關" in catalog_note(OFFICIAL_SOURCE,"各出版機關所有；份量與做法依原書")
    assert catalog_note(OFFICIAL_SOURCE,"原創（供課堂專題使用）")==LIBRARY_NOTE==catalog_note(LIBRARY_SOURCE,"")
    assert "TheMealDB" in catalog_note(OFFICIAL_SOURCE,"TheMealDB API 條款") and catalog_note(OFFICIAL_SOURCE,"政府資料開放授權條款 (OGDL)")==CATALOG_NOTE
    assert catalog_note("wikibooks_curated","CC BY-SA 4.0") is None

def test_shrimp_allergy_blocks_official_recipes():
    out=catalog_recipes([{**r,"source":None} for r in RECIPES],DATA,[],TOOLS,[{"name":"甲殼類","kind":"allergen"}],require_stock=False)
    assert len(out)>1000 and not [i["name"] for r in out for i in r["ingredients"] if "蝦" in i["name"] or "蟹" in i["name"]]

def test_seasonings_and_cut_names_are_recognised():
    for name in ("植物油","細砂糖","香油（麻油）","太白粉（醃肉）","高湯塊"): assert is_staple(name),name
    for name in ("起司","牛奶","腰果","白米","檸檬","蘿蔔乾"): assert not is_staple(name),name
    for a,b in (("蒜末","大蒜"),("薑片","老薑"),("蔥花","青蔥"),("紅辣椒","辣椒"),("小卷","透抽")): assert same_food(a,b)
    assert not same_food("洋蔥","青蔥") and not same_food("地瓜葉","地瓜")

@pytest.mark.skipif(os.getenv("FRESHCHEF_PG_TEST")!="1",reason="須明確啟用獨立 PostgreSQL 驗收")
def test_import_updates_and_keeps_other_sources():
    from sqlalchemy import delete,func,select
    from backend.kernel.db import database_url, transaction
    from backend.models import RecipeCatalog
    from scripts.import_official_recipes import FIELDS,write
    url=database_url()
    assert (url.host,url.port,url.database)==("127.0.0.1",5434,"freshchef_test")
    mine=RecipeCatalog.source==OFFICIAL_SOURCE;other=RecipeCatalog.source=="test_official_other"
    with transaction() as s: assert s.scalar(select(func.count()).where(mine))==0,"測試資料庫裡已有官方食譜，先清掉再測"
    try:
        # 資料庫裡別的來源已有第一道（例如之前上網找到的）：略過，不動它。
        with transaction() as s: s.add(RecipeCatalog(**{**{k:RECIPES[0][k] for k in FIELDS},"source":"test_official_other"}))
        assert "新增 2 道，更新 0 道，和現有食譜重複而略過 1 道" in write(RECIPES[:3])
        assert "新增 0 道，更新 2 道，和現有食譜重複而略過 1 道" in write(RECIPES[:3])
        with transaction() as s: assert s.scalar(select(func.count()).where(other))==1
    finally:
        with transaction() as s: s.execute(delete(RecipeCatalog).where(mine|other))
