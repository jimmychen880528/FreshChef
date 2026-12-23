from unittest.mock import Mock

import pytest

from backend.weekly import arrange, LLMError


def meals():
    return [dict(title=str(i), ingredients=[{"name": "地瓜" if i == 3 else "雞蛋"}])
            for i in range(7)]


def test_expiry_precedes_llm_order():
    client = Mock()
    client.chat_json.return_value = {"order": list(reversed(range(7)))}
    days, mode = arrange(meals(), ["地瓜"], None, client)
    assert mode == "AI 排程"
    assert [d["title"] for d in days] == list("3654210")
    assert days[0]["missing_groups"] == ["蔬菜", "蛋白質"]


@pytest.mark.parametrize("reply", [{}, {"order": [0]*7}, {"order": [True,0,2,3,4,5,6]}, LLMError("timeout")])
def test_invalid_ai_falls_back(reply):
    client = Mock()
    client.chat_json.side_effect = [reply]
    days, mode = arrange(meals(), ["地瓜"], None, client)
    assert mode == "規則排程"
    assert [d["title"] for d in days] == list("3012456")


def test_weekly_market_packs_and_false_matches():
    from backend.weekly_prices import package
    assert package("高麗菜", "冷凍高麗菜水餃 910g") is None
    assert package("地瓜", "有機地瓜葉 250g") is None
    assert package("鹽", "無鹽奶油 100g") is None
    assert package("雞蛋", "洗選蛋 600g±15g(10入)") == (10,"顆")
    assert package("白米", "有機白米(1.5kg/包)") == (1500,"克")
    assert package("沙拉油", "大豆沙拉油760ml") == (760,"毫升")


def test_weekly_units():
    from backend.weekly_catalog import measure
    def convert(name, unit):
        return measure(dict(name=name, quantity=2, unit=unit), {})[:3]
    assert convert("胡蘿蔔","公克") == ("紅蘿蔔",2,"克")
    assert convert("醬油","湯匙") == ("醬油",30,"毫升")
    assert convert("鹽","茶匙") == ("鹽",10,"克")
    assert convert("香油","cc") == ("香油",2,"毫升")
    assert convert("香菇","盒") == ("香菇",2,"盒")


def test_weekly_batches_by_meal_date():
    from backend.weekly_stock import allocate
    stock = {("豆腐","克"): [(1,200), (5,100)]}
    meals = [[("豆腐",150,"克")], [("豆腐",180,"克")], [("豆腐",100,"盒")]]
    assert allocate(meals, stock) == {("豆腐","克"):250}
    assert allocate(meals, stock) == {("豆腐","克"):250}
    assert not allocate([[]]*5+meals, stock)


def test_amis_report_and_net_cost():
    from datetime import date
    from backend.weekly_amis import parse_report
    from backend.meal_plan_rules import build_plan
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
    from backend.meal_plan_rules import NoFeasiblePlan
    with pytest.raises(NoFeasiblePlan):
        plan(499)


def test_reprice_after_ai_moves_dinner_past_expiry():
    from backend.meal_plan_rules import reprice
    meal = dict(ingredients=[dict(name="絲瓜",quantity=200,unit="克")])
    blank = dict(ingredients=[])
    stock = {("絲瓜","克"):[(1,200)]}
    assert reprice([meal,blank],[],stock,100) == (0,[])
    assert reprice([blank,meal],[],stock,100) is None
    quote = dict(product_name="絲瓜",unit="克",price=45,package_quantity=1000,
                 currency="TWD",availability="unknown",source_type="wholesale")
    assert reprice([blank,meal],[quote],stock,100)[0] == 9


def test_m5_rating_changes_weekly_selection_within_budget():
    from backend.preferences import PreferenceProfile, catalog_key
    from backend.meal_plan_rules import build_plan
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
    from backend.weekly_catalog import catalog_options, measure
    quotes = {("辣椒","克"), ("薑","克")}
    assert measure(dict(name="老薑", quantity=2, unit="片"), quotes) == ("薑",6,"克",True)
    assert measure(dict(name="辣椒", quantity=1, unit="根"), quotes) == ("辣椒",10,"克",True)
    assert measure(dict(name="青菜", quantity=0.5, unit="台斤"), quotes)[1] == 300
    row = dict(title="炒菜",tools=[],servings=1,steps=["炒熟"],tags=["份量待確認"],
               ingredients=[dict(name="辣椒", quantity=1, unit="根")])
    assert not list(catalog_options([row], set(), [], quotes, 1))
