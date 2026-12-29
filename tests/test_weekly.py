from unittest.mock import Mock

import pytest

from backend.meal_planning.interface.draft_router import arrange, LLMError


def meals():
    return [dict(title=str(i), ingredients=[{"name": "地瓜" if i == 3 else "雞蛋"}])
            for i in range(7)]


def test_egg_restriction_only_ignores_appended_notice():
    from backend.meal_planning.application.planner import COOKING_NOTICE, saved_day_conflicts

    restrictions = [{"kind": "allergen", "name": "雞蛋"}]
    day = dict(title="白飯", steps=["煮熟。", COOKING_NOTICE], ingredients=[{"name": "白米"}])
    assert not saved_day_conflicts(day, restrictions)
    assert saved_day_conflicts(dict(day, title="雞蛋炒飯"), restrictions)
    assert saved_day_conflicts(dict(day, ingredients=[{"name": "雞蛋"}]), restrictions)
    assert saved_day_conflicts(dict(day, steps=["拌入雞蛋。", COOKING_NOTICE]), restrictions)
    assert saved_day_conflicts(dict(day, recipe_id=1), restrictions)


def test_expiry_precedes_llm_order():
    client = Mock()
    client.chat_json.return_value = {"order": list(reversed(range(7)))}
    days, mode = arrange(meals(), ["地瓜"], None, client)
    assert mode == "AI 排程"
    assert [d["title"] for d in days] == list("3654210")
    assert days[0]["missing_groups"] == ["蔬菜", "蛋白質"]


@pytest.mark.parametrize("reply", [None, [], "invalid", {}, {"order": [0]*7}, {"order": [True,0,2,3,4,5,6]}, LLMError("timeout")])
def test_invalid_ai_falls_back(reply):
    client = Mock()
    client.chat_json.side_effect = [reply]
    days, mode = arrange(meals(), ["地瓜"], None, client)
    assert mode == "規則排程"
    assert [d["title"] for d in days] == list("3012456")


def test_weekly_market_packs_and_false_matches():
    from backend.pricing.infrastructure.price_cache import package
    assert package("高麗菜", "冷凍高麗菜水餃 910g") is None
    assert package("地瓜", "有機地瓜葉 250g") is None
    assert package("鹽", "無鹽奶油 100g") is None
    assert package("雞蛋", "洗選蛋 600g±15g(10入)") == (10,"顆")
    assert package("白米", "有機白米(1.5kg/包)") == (1500,"克")
    assert package("沙拉油", "大豆沙拉油760ml") == (760,"毫升")


def test_weekly_units():
    from backend.meal_planning.domain.measures import measure
    def convert(name, unit):
        return measure(dict(name=name, quantity=2, unit=unit), {})[:3]
    assert convert("胡蘿蔔","公克") == ("紅蘿蔔",2,"克")
    assert convert("醬油","湯匙") == ("醬油",30,"毫升")
    assert convert("鹽","茶匙") == ("鹽",10,"克")
    assert convert("香油","cc") == ("香油",2,"毫升")
    assert convert("香菇","盒") == ("香菇",2,"盒")


def test_weekly_batches_by_meal_date():
    from backend.meal_planning.domain.allocation import allocate
    stock = {("豆腐","克"): [(1,200), (5,100)]}
    meals = [[("豆腐",150,"克")], [("豆腐",180,"克")], [("豆腐",100,"盒")]]
    assert allocate(meals, stock) == {("豆腐","克"):250}
    assert allocate(meals, stock) == {("豆腐","克"):250}
    assert not allocate([[]]*5+meals, stock)


def test_amis_report_and_net_cost():
    from datetime import date
    from backend.pricing.infrastructure.amis import parse_report
    from backend.meal_planning.application.planner import build_plan
    from decimal import Decimal
    cells = ["104 台北二","FF1 絲瓜","50","40","20","30.8","+ 2","500","- 2"]
    page = '<span id="x_lblTransDate">115/12/22</span><tr>'+''.join(
        '<td><span>'+c+'</span></td>' for c in cells)+'</tr>'
    assert not parse_report(page,date(2026,12,26))
    assert not parse_report(page.replace("台北二","台北一"),date(2026,12,22))
    offers = parse_report(page,date(2026,12,22))
    row = dict(tools=[],servings=1,steps=["煮"],title="絲瓜湯",tags=[],id=1,url="",license="",
               ingredients=[dict(name="絲瓜",unit="克",quantity=500)])
    def plan(q):
        return build_plan(Decimal(100),1,set(),[],offers,catalog=[row],count=1,
                          stock={("絲瓜","克"):[(1,q)]})
    total,days,items = plan(200)
    assert total == 10 and items[0]["quantity"] == 300
    assert days[0]["ingredients"][0]["quantity"] == 500
    assert plan(500)[2] == []
    offers[0].update(source_type="live",package_quantity=250,price=35)
    assert plan(200)[0] == 70
    assert plan(250)[0] == 35
    offers.clear()
    assert plan(500)[0] == 0
    from backend.meal_planning.application.planner import NoFeasiblePlan
    with pytest.raises(NoFeasiblePlan):
        plan(499)


def test_reprice_after_ai_moves_dinner_past_expiry():
    from backend.meal_planning.application.planner import reprice
    meal = dict(ingredients=[dict(name="絲瓜",quantity=200,unit="克")])
    blank = dict(ingredients=[])
    stock = {("絲瓜","克"):[(1,200)]}
    assert reprice([meal,blank],[],stock,100) == (0,[])
    assert reprice([blank,meal],[],stock,100) is None
    quote = dict(product_name="絲瓜",unit="克",price=45,package_quantity=1000,
                 currency="TWD",availability="unknown",source_type="wholesale")
    assert reprice([blank,meal],[quote],stock,100)[0] == 9


def test_m5_rating_changes_weekly_selection_within_budget():
    from backend.recipes.domain.taste import PreferenceProfile, catalog_key
    from backend.meal_planning.application.planner import build_plan
    from decimal import Decimal
    rows = [dict(source="test", external_id=str(i), title=f"菜{i}", tools=[], servings=1,
                 ingredients=[dict(name="絲瓜", unit="克", quantity=100)], steps=["煮熟"],
                 tags=[], id=i, url="", license="") for i in range(20)]
    offer = dict(product_name="絲瓜", unit="克", price=30, package_quantity=500,
                 currency="TWD", availability="unknown", store="測試")
    key = catalog_key(rows[-1])
    def choose(stars):
        profile = PreferenceProfile([(key, stars, [])])
        total, days, _ = build_plan(Decimal(60), 1, set(), [], [offer], catalog=rows, profile=profile)
        assert total == 60 and len(days) == 7
        return {d["preference_key"] for d in days}
    assert key in choose(5)
    assert key not in choose(1)


def test_main_catalog_units_and_unverified_amounts():
    from backend.meal_planning.application.catalog import catalog_options
    from backend.meal_planning.domain.measures import measure
    quotes = {("辣椒","克"), ("薑","克")}
    assert measure(dict(name="老薑", quantity=2, unit="片"), quotes) == ("薑",6,"克",True)
    assert measure(dict(name="辣椒", quantity=1, unit="根"), quotes) == ("辣椒",10,"克",True)
    assert measure(dict(name="青菜", quantity=0.5, unit="台斤"), quotes)[1] == 300
    row = dict(title="炒菜",tools=[],servings=1,steps=["炒熟"],tags=["份量待確認"],
               ingredients=[dict(name="辣椒", quantity=1, unit="根")])
    assert not list(catalog_options([row], set(), [], quotes, 1))


def test_seasonings_are_not_flavoured_products():
    from backend.pricing.infrastructure.price_cache import package
    from backend.meal_planning.domain.measures import measure
    assert package("米酒", "台酒米酒麻油雞麵 200g") is None
    assert package("味醂", "萬家香味醂 450ml") == (450,"毫升")
    assert package("沙茶醬", "牛頭牌沙茶醬 250g") == (250,"克")
    assert package("魚露", "鰹魚露 450ml") is None
    assert measure(dict(name="白芝麻",quantity=2,unit="小匙"),set())[:3] == ("白芝麻",6,"克")


def test_full_pool_budget_and_variety():
    from backend.meal_planning.application.planner import build_plan
    from decimal import Decimal
    names = ["雞胸肉","雞腿肉"]*12 + ["豆腐","牛肉片","蝦仁","菠菜","高麗菜","南瓜","洋蔥"]
    rows = [dict(title="料理"+str(i), tools=[], steps=["煮"], servings=1, tags=[], id=i,
                 ingredients=[dict(name=n,unit="克",quantity=100)], url="",license="")
            for i,n in enumerate(names)]
    offers = [dict(store="測試",product_name=n,unit="克",package_quantity=100,price=100 if "雞" in n else 10,
                   currency="TWD",availability="unknown") for n in set(names)]
    def plan(budget, **kwargs):
        return build_plan(Decimal(budget),1,set(),[],offers,catalog=rows,**kwargs)
    t,days,_ = plan(70)
    assert t == 70 and all(d["recipe_id"] >= 24 for d in days)
    t,days,_ = plan(2000,urgent=["雞胸肉"])
    assert len({d["main_group"] for d in days}) == 7
    assert any(d["main_group"] == "雞肉" for d in days)
    old = next(d for d in days if d["main_group"] != "雞肉")
    fixed = [d["title"] for d in days if d != old]
    _,replacement,_ = plan(2000,fixed=fixed,skip=old["title"],swap_day=old["day"])
    assert replacement[0]["main_group"] != "雞肉"
    assert replacement[0]["title"] not in fixed+[old["title"]]


def test_ai_avoids_adjacent_chicken_when_possible():
    days = meals()
    for day,group in zip(days,["雞肉","雞肉","豆製品","魚類","豬肉","雞蛋","菇類"]):
        day["main_group"] = group
    result,_ = arrange(days, [], None, None)
    assert all(a["main_group"] != b["main_group"] for a,b in zip(result,result[1:]))


def test_substantial_mushrooms_count_even_under_different_main_groups():
    from backend.meal_planning.domain.search import components, overlap
    meals = [components([(n,200,"克"),(m,15,"克"),("青蔥",5,"克")])
             for n,m in zip(["雞胸肉","板豆腐","菠菜"],["蘑菇","香菇","鴻喜菇"])]
    assert len({main for main,_ in meals}) == 3
    assert overlap(parts for _,parts in meals) == 1


@pytest.mark.parametrize("enabled", [True, False])
def test_weekly_negative_ratings_are_mandatory(enabled):
    from backend.meal_planning.application.preferences import WeeklyProfile, blocked

    profile = WeeklyProfile([("a", 1, [], "A"), ("b", 2, [], "B"),
                             ("c", 5, [], "C")], enabled)
    assert blocked(profile, "a", "other")
    assert blocked(profile, None, " B ")
    assert not blocked(profile, "c", "C")
    assert (profile.score("c", []) > 0) == enabled
