import pytest
from pydantic import ValidationError
from backend.pricing.infrastructure import live_markets as live
from backend.shopping.schemas import RestockInput


@pytest.mark.parametrize("keyword,title", [
    ("雞肉", "雞胸肉（去皮） 290g"), ("雞肉", "雞二節翅 250g"),
    ("雞肉", "雲林土雞切塊 600g"), ("雞肉", "黃金雞腿排肉切片 250g"),
    ("雞肉", "雞里肌肉 250g"), ("雞肉", "雞小腿 330g"),
    ("豬肉", "台糖梅花肉片 300g"), ("牛肉", "美國單骨牛小排 300g"),
    ("魚肉", "特選鮭魚厚切 280g"), ("番茄", "小蕃茄 300g"), ("豆腐", "嫩豆腐 300g"),
])
def test_fresh_category(keyword, title):
    assert live.matches_product(keyword, title)


@pytest.mark.parametrize("title", [
    "西莎狗食-雞肉 100gx6", "CIAO啾嚕肉泥-雞胸肉 14g*4入", "咖哩雞肉 200g",
    "雞肉鬆 200g", "雞肉德國香腸", "雞肉飯料", "鹽麴去骨雞腿排 200g",
    "醉雞腿 300g", "十三香雞胸 130g", "舒肥雞胸肉 200g", "雞蛋10顆",
])
def test_chicken_exclusions(title):
    assert not live.matches_product("雞肉", title)


def test_px_category_and_search(monkeypatch):
    paths = []
    def request(target, name):
        paths.append(target.path)
        items = [live.parse(name, ("雞小腿 330g", "70", True))]
        if target.query:
            items.append(live.parse(name, ("雞胸肉（去皮） 290g", "82", True)))
        return 200, items

    monkeypatch.setattr(live, "request_page", request)
    assert len(live.fetch("全聯福利中心", "雞肉")) == 2
    assert paths == ["/hourArrive/category/86968-270", "/hourArrive/search/result"]


def test_weekly_chicken_cut_prices():
    from backend.pricing.infrastructure.price_cache import package
    assert package("雞胸肉", "雞胸肉（去皮） 290g") == (290, "克")
    assert package("雞腿肉", "黃金雞腿排肉切片 250g") == (250, "克")
    assert package("雞胸肉", "去骨雞腿排 540g") is None
    assert package("去骨雞腿肉", "雞腿排 540g") is None
    assert package("雞腿", "去骨醉雞腿 300g") is None
    assert package("雞腿肉", "青花椒雞腿排(190g/包)") is None
    assert package("雞腿肉", "冷凍脆皮金嫩雞腿排200g") is None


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
    assert rows[4]["website"] == "https://tw.buy.yahoo.com/search/product?p=%E6%84%9B%E8%B2%B7%20%E9%9B%9E%E8%9B%8B"
    assert not live.compare("牛奶")["rows"][3]["products"]


def test_shop_formats():
    html = 'window.c12t = {"impressions":[{"name":"土雞蛋","price":"139.0"}]}'
    card, = live.embedded_cards("shop.santacruz.com.tw", html)
    assert live.parse("雞蛋", card)["price"] == 139
    unavailable = live.parse("雞蛋", ("洗選蛋", "70", False))
    assert unavailable["price"] is None and unavailable["listed_price"] == 70
    assert live.parse("雞蛋", ("雞蛋", "", True))["price"] is None


def test_amart_alternate_fish_search(monkeypatch):
    urls = []
    def page(target, name):
        urls.append(target.geturl())
        if len(urls) == 1:
            raise TimeoutError()
        return 200, [live.parse(name, ("台灣鯛魚片 300g", "129", True))]

    monkeypatch.setattr(live, "request_page", page)
    assert live.fetch("愛買", "魚肉")[0]["price"] == 129
    assert urls == [live.listing_url("愛買", q) for q in ("鮭魚", "鯛魚")]


def test_amart_seller_and_price():
    url = "https://tw.buy.yahoo.com/gdsale/gdsale.asp?gdid=p123"
    reader = live.Cards()
    reader.feed('''<script type="application/ld+json">[{"@type":"Product",
        "name":"大成冷凍台灣土雞翅小腿1.2KG/盒【愛買冷凍】",
        "offers":{"url":"https://tw.buy.yahoo.com/gdsale/gdsale.asp?gdid=p123",
        "priceCurrency":"TWD","price":"209","availability":"https://schema.org/InStock"}}]</script>''')
    reader.cards.extend([
        ("雞胸肉300g", "80", True, url),
        ("雞胸肉300g【愛買】", "80", True, "https://example.com/gdsale/1"),
        ("雞胸肉300g【愛買】", "80", False, url),
    ])
    item, unavailable = live.amart_products("雞肉", reader.cards)
    assert item["price"] == 209 and item["url"] == url
    assert item["per_100g"] == round(209/12, 4)
    assert unavailable["price"] is None


def test_meat_price_filters():
    item = live.parse("雞肉", ("大成 台灣冷凍雞清胸肉 2.5公斤 X 2入", "$1,179", True))
    assert item["per_100g"] == 23.58
    for keyword, title in [("豬肉","滿漢大餐蔥燒豬肉(袋)193g"), ("牛肉","來一客川辣牛肉67g"),
                           ("魚肉","桂冠炒飯-鮭魚275/盒"), ("豬肉","冷凍牛豬絞肉4.8公斤")]:
        assert not live.matches_product(keyword, title)


def test_amart_empty_and_unpriced(monkeypatch):
    def page(target, name):
        assert target.geturl() == live.listing_url("愛買", name)
        return 200, []
    monkeypatch.setattr(live, "request_page", page)
    assert live.fetch("愛買", "雞蛋") == []
    reader = live.Cards()
    reader.feed('<script type="application/ld+json">{"@type":"Product","name":"雞蛋10顆"}</script>')
    item = live.parse("雞蛋", reader.cards[0])
    assert item["product_title"] == "雞蛋10顆" and item["price"] is None


@pytest.mark.parametrize("title", ["高麗菜", "有機高麗菜 1 顆", "台灣高麗菜（約 1.5 公斤／顆）"])
def test_fresh_cabbage(title):
    assert live.parse("高麗菜", (title, "60", True))


@pytest.mark.parametrize("title", ["高麗菜水餃", "高麗菜 豬肉水餃 30顆", "高麗菜（鍋貼）", "水餃【高麗菜】", "高麗菜乾", "【奇美】冷凍香菇高麗菜包 390gx2包", "【益康泡菜】經典高麗菜 450/瓶"])
def test_cabbage_processed_food(title):
    assert live.parse("高麗菜", (title, "60", True)) is None


def test_explicit_product():
    assert live.parse("高麗菜水餃", ("高麗菜水餃 20顆", "80", True))
    assert live.parse("牛奶", ("牛奶糖 200g", "80", True)) is None


def test_wanjiafu_cabbage_weight_tolerance():
    reader = live.Cards()
    reader.feed("""<div class="shopcart" data-pid="2200300100101"
        data-name="高麗菜(每粒約1kg&plusmn;10%)" data-variant="1PC粒 x 1 x 1PC粒"
        data-price="49.0" data-ifavailable="true"></div>""")
    item = live.parse("高麗菜", reader.cards[0])
    assert item["url"] == "/zh/2200300100101.html"
    assert item["price"] == 49 and item["per_100g"] == 4.9
    assert item["product_title"] == "高麗菜(每粒約1kg±10%) 1粒"
    assert live.parse("高麗菜", ("高麗菜水餃(1kg±10%) 1粒", "49", True)) is None


@pytest.mark.parametrize("name,title", [
    ("牛奶", "瑞穗鮮乳-全脂1858ml"), ("雞胸肉", "舒康雞-雞胸肉(300g/包)"),
    ("紅蘿蔔", "紅蘿蔔（產銷履歷）600g"), ("蘋果", "日本陽光富士蘋果 10公斤"),
    ("蘋果", "美國華盛頓富士蘋果＃８８ 200g"), ("小黃瓜", "溫室小黃瓜（產銷履歷）300g"),
])
def test_fresh_groups(name, title):
    assert live.parse(name, (title, "$2,349", True))["price"] == 2349
    assert "86945-243" not in live.listing_url("全聯福利中心", name)


@pytest.mark.parametrize("name,title", [
    ("牛奶", "牛奶布丁"), ("雞蛋", "美心 原味雞蛋卷 448公克"),
    ("蘋果", "蘋果片 70公克"), ("蘋果", "有機蘋果醋 500ml"),
    ("雞胸肉", "迷迭香雞胸肉 90g"), ("紅蘿蔔", "紅蘿蔔汁"),
])
def test_processed(name, title):
    assert not live.parse(name, (title, "80", True))


def test_mixed_pack_labels():
    reader = live.Cards()
    reader.feed('<div class="shopcart" data-name="鮮乳1858ml※實際到貨效期約4天以上" '
                'data-price="166" data-variant="1858ml毫升 x 1 x 1Bottle瓶"></div>')
    assert live.parse("牛奶", reader.cards[0])["product_title"] == "鮮乳1858ml"
