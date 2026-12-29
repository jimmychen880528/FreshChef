"""離線偏好邏輯、原始目錄相容性及週方案測試。"""
from datetime import date, timedelta
from decimal import Decimal
import pytest
from pydantic import ValidationError
from backend.recipes.domain.taste import PreferenceProfile, catalog_key, legacy_key, features, annotate
from backend.recipes.interface.schemas import RecipeRatingInput
from backend.recipes.application.validation import catalog_recipes
from backend.recipes.application.candidates import finish
from backend.recipes.application.rerank import choose
from backend.meal_planning.application.planner import build_plan, NoFeasiblePlan, POOL
from scripts.import_freshchef_catalog import read_catalog
from tests.test_meal_plan_schemas import seed_offers

def test_stars_validation():
    for n in range(1,6): assert RecipeRatingInput(stars=n).stars == n
    for n in (0,6,1.5,"5",True,None):
        with pytest.raises(ValidationError): RecipeRatingInput(stars=n)

def test_stable_identity_and_latest_profile():
    row={"source":"freshchef_db","external_id":"id-1","title":"番茄炒蛋"}
    key=catalog_key(row)
    assert key==catalog_key({**row,"title":"番茄蛋","servings":4})
    assert key!=catalog_key({**row,"external_id":"id-2"})
    fs=features([{"name":"番茄"},{"name":"鹽"}],"台式")
    assert fs==features([{"name":"牛番茄"}],"台式")
    assert "food:鹽" not in fs
    high=PreferenceProfile([(key,5,fs)])
    low=PreferenceProfile([(key,1,fs)])
    assert high.score(key,fs)==8 and low.score(key,fs)==-8
    assert high.score("another",fs)>0>low.score("another",fs)
    assert PreferenceProfile().score(key,fs)==0
    assert PreferenceProfile([(key,3,fs)]).score(key,fs)==0

def test_supplied_catalog_all_1723_compatible():
    rows=read_catalog()
    assert len(rows)==1723
    tools=[{"name":n,"id":i} for i,n in enumerate(("炒鍋","湯鍋","電鍋","平底鍋","蒸籠","烤箱","微波爐","氣炸鍋"),1)]
    raw=[{**r,"catalog_source":r["source"],"source":None} for r in rows]
    valid=catalog_recipes(raw,{"servings":2,"difficulty":"all","allow_missing":True,"exclude_dislikes":True},[],tools,[],require_stock=False)
    assert len(valid)==1723
    assert len({r["preference_key"] for r in valid})==1723
    assert all(r["preference_features"] for r in valid)

def test_today_preference_respects_group_and_ai():
    now=date(2026,12,22)
    foods=[{"id":1,"name":"番茄","expiry_date":now+timedelta(days=2)}]
    def recipe(key,available,score):
        return dict(title=key,preference_key=key,difficulty="easy",minutes=10,ingredients=[{
            "name":"番茄","ingredient_id":1 if available else None,"available":available,"quantity":1,"unit":"顆"}],
            tool_ids=[],required_kitchenware=[],warnings=[],preference_score=score)
    rows=[recipe("low",True,-8),recipe("missing",False,8),recipe("high",True,8)]
    ranked=finish(rows,{"count":3,"prioritize_expiring":True},foods,set(),now)
    assert [r["title"] for r in ranked]==["high","low","missing"]
    class MockLLM:
        name="mock"
        def chat_json(self,*args): return {"picks":[{"index":1},{"index":2}]}
    picks,_=choose(MockLLM(),ranked,foods,now,{},1)
    assert picks[0]["title"]=="high"

def test_weekly_catalog_candidate_uses_ratings_budget_and_tools():
    row=dict(title="高麗菜試作",catalog_source="freshchef_db",external_id="test",cuisine_tag="台式",
        servings=1,required_kitchenware=["炒鍋"],steps=["炒熟"],ingredients=[{"name":"高麗菜","quantity":100,"unit":"克"}],
        difficulty="easy",minutes=10,tags=[])
    key=catalog_key({"source":row["catalog_source"],"external_id":row["external_id"]})
    high=PreferenceProfile([(key,5,features(row["ingredients"],"台式"))])
    offers=seed_offers()
    total,days,purchases=build_plan(Decimal(1500),2,{"炒鍋","電鍋"},[],offers,[row],high)
    assert total<=1500 and len(days)==7 and key in {d["preference_key"] for d in days}
    assert days[0]["preference_key"]==key
    assert next(d for d in days if d["preference_key"]==key)["ingredients"][0]["quantity"]==200
    _,days,_=build_plan(Decimal(1500),2,{"炒鍋","電鍋"},[{"kind":"allergen","name":"高麗菜"}],offers,[row],high)
    assert key not in {d["preference_key"] for d in days}
    _,days,_=build_plan(Decimal(1500),2,{"電鍋"},[],offers,[row],high)
    assert key not in {d["preference_key"] for d in days}
    with pytest.raises(NoFeasiblePlan):build_plan(Decimal(1),2,{"炒鍋"},[],offers,[row],high)

def test_unpriced_preview_uses_actual_catalog_and_profile():
    from backend.meal_planning.interface.router import build_preference_preview
    rows=read_catalog()
    actual=[{**r,"catalog_source":r["source"],"source":None,"catalog_id":i}
            for i,r in enumerate(rows,1)]
    tools=[{"name":n,"id":i} for i,n in enumerate(("炒鍋","湯鍋","電鍋","平底鍋","蒸籠","烤箱","微波爐","氣炸鍋"),1)]
    wanted=actual[0]
    key=catalog_key({"source":wanted["catalog_source"],"external_id":wanted["external_id"]})
    profile=PreferenceProfile([(key,5,features(wanted["ingredients"],wanted["cuisine_tag"]))])
    today=date(2026,12,22)
    days=build_preference_preview(actual,2,[],tools,{t["id"] for t in tools},[],profile,today)
    assert len(days)==7 and len({d["catalog_id"] for d in days})==7
    assert days[0]["catalog_id"]==wanted["catalog_id"] and days[0]["rating"]==5
    restricted=build_preference_preview(actual,2,[],tools,{t["id"] for t in tools},[{"kind":"allergen","name":"蛤蜊"}],profile,today)
    assert key not in {d["preference_key"] for d in restricted}
    with pytest.raises(NoFeasiblePlan):build_preference_preview(actual,2,[],tools,set(),[],profile,today)


def test_m4_real_preference_reader_respects_switch_and_identity(monkeypatch):
    from backend.recipes.application.preferences import get_preference_reader
    from backend.recipes.application.candidates import preferences_for
    from backend.recipes.infrastructure import rating_store
    profile=PreferenceProfile([("high",5,["food:番茄","cuisine:義式"]),
                               ("low",1,["food:牛肉"])])
    calls=[]
    def load(s,uid):
        calls.append(uid)
        return profile
    monkeypatch.setattr(rating_store,"profile_for",load)
    reader=get_preference_reader()
    assert preferences_for(None,42,{"apply_preferences":False},reader) is None
    assert calls==[]
    prefs=preferences_for(None,42,{"apply_preferences":True},reader)
    assert calls==[42]
    high={"title":"同名菜","preference_key":"high","preference_features":["food:番茄"],"cuisine":"義式"}
    low={"title":"同名菜","preference_key":"low","preference_features":["food:牛肉"]}
    related={"title":"另一道菜","preference_key":"other","preference_features":["food:番茄"]}
    assert prefs.star(high)==5 and prefs.hidden(low)
    assert prefs.star(related) is None and not prefs.hidden(related)
    assert prefs.rank(high)<prefs.rank(related)
    assert prefs.decorate(related)["preference_score"]>0


def test_live_and_saved_web_recipe_share_rating_key():
    from scripts.import_official_recipes import load
    base=load()[0]
    raw={**base,"source":"web_search","source_url":"https://example.invalid/recipe"}
    # library_values 的識別欄位由 URL 與菜名生成；不須真的查網路。
    from hashlib import sha256
    external_id=sha256((raw["source_url"]+"\n"+raw["title"]).encode()).hexdigest()
    saved={**raw,"source":"web_library","catalog_source":"web_search","external_id":external_id}
    params={"servings":1,"difficulty":"all","allow_missing":True,"exclude_dislikes":False}
    results=catalog_recipes([raw,saved],params,[],[],[],require_stock=False)
    assert len(results)==2
    assert results[0]["preference_key"]==results[1]["preference_key"]
