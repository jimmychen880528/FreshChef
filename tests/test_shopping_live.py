import pytest
from pydantic import ValidationError
from backend import shopping_live as live
from backend.shopping_schemas import RestockInput


def test_online_cards():
    reader=live.Cards()
    reader.feed("""<div class="shopcart" data-name="雞蛋" data-price="75.0"
        data-ifavailable="true" data-variant="320g克 x 1"></div>
        <script type="application/ld+json">{"@type":"Product","name":"雞蛋10顆",
        "offers":{"price":59,"priceCurrency":"TWD","availability":"https://schema.org/InStock"}}</script>""")
    reader.feed('<div class="shopcart" data-name="土雞蛋 400g" data-variant="400g克"></div>')
    assert reader.cards[-1][0] == "土雞蛋 400g"
    assert live.parse("雞蛋",reader.cards[0])["per_100g"]==23.4375
    assert live.parse("雞蛋",reader.cards[1])["price"]==59
    assert live.parse("雞蛋",("雞蛋糕","25",True)) is None


def test_live_isolates_errors(monkeypatch):
    def fetch(store,name):
        if store=="全聯福利中心":
            raise TimeoutError
        if store in ("愛買","萬家福"):
            return [live.parse(name,("雞蛋"+("600g" if store=="愛買" else "1kg"),
                        "60" if store=="愛買" else "89",True))]
        return []
    monkeypatch.setattr(live,"fetch",fetch)
    result=live.compare("雞蛋")
    assert result["selected"]=="萬家福" and result["basis"]=="每 100g"
    assert len(result["rows"])==5 and not result["rows"][0]["offer"]
    assert len({r["website"] for r in result["rows"]})==5


def test_restock_schema():
    card=dict(item_id=1,name="雞蛋",storage="refrigerated",purchase_date="2026-12-15")
    assert RestockInput(items=[card]).remove_pending==[]
    with pytest.raises(ValidationError):
        RestockInput(items=[card],remove_pending=[1])
    with pytest.raises(ValidationError):
        RestockInput(items=[dict(card,expiry_date="2026-12-14",expiry_source="label")])


@pytest.mark.parametrize("destination, expected", [
    ("/eggs", 2), ("https://example.org/", 1), ("http://online.uni-prosperity.com.tw/", 1),
])
def test_redirects(monkeypatch, destination, expected):
    calls = []

    def page(target, name):
        calls.append(target)
        return (302, destination) if len(calls) == 1 else (200, [])

    monkeypatch.setattr(live, "request_page", page)
    assert live.fetch("萬家福", "雞蛋") == []
    assert len(calls) == expected


def test_store_products(monkeypatch):
    def fetch(store, name):
        if store == "聖德科斯":
            return [live.parse(name, (name + "10入", price, True)) for price in ("", "80", "90", "80")]
        return []

    monkeypatch.setattr(live, "fetch", fetch)
    rows = live.compare("雞蛋")["rows"]
    assert [r["store"] for r in rows] == ["全聯福利中心","聖德科斯","萬家福","好市多","愛買"]
    assert [p["price"] for p in rows[1]["products"]] == [80, 90, None]
    assert len(rows[3]["products"]) == 5 and rows[3]["offer"] is None
    assert all(p["url"].startswith(live.WAREHOUSE) for p in rows[3]["products"])
    assert rows[4]["website"] == "https://ai4.ysdt.com.tw/BW067863"
    assert not live.compare("牛奶")["rows"][3]["products"]


def test_shop_formats():
    html = 'window.c12t = {"impressions":[{"name":"土雞蛋","price":"139.0"}]}'
    card, = live.embedded_cards("shop.santacruz.com.tw", html)
    assert live.parse("雞蛋", card)["price"] == 139
    unavailable = live.parse("雞蛋", ("洗選蛋", "70", False))
    assert unavailable["price"] is None and unavailable["listed_price"] == 70
    assert live.parse("雞蛋", ("雞蛋", "", True))["price"] is None


def test_amart_empty_and_unpriced(monkeypatch):
    def page(target, name):
        assert target.geturl() == "https://ai4.ysdt.com.tw/BW067863"
        return 200, []
    monkeypatch.setattr(live, "request_page", page)
    assert live.fetch("愛買", "雞蛋") == []
    reader = live.Cards()
    reader.feed('<script type="application/ld+json">{"@type":"Product","name":"雞蛋10顆"}</script>')
    item = live.parse("雞蛋", reader.cards[0])
    assert item["product_title"] == "雞蛋10顆" and item["price"] is None
