"""Five-store online results are transient and never mixed with demo/verified rows."""
import json
import re
from concurrent.futures import ThreadPoolExecutor, wait
from datetime import datetime, timezone
from html.parser import HTMLParser
from http.client import HTTPSConnection
from urllib.parse import quote, urljoin, urlsplit

SITES = {
    "全聯福利中心": "https://shop.pxgo.com.tw/hourArrive/category/86945-243",
    "聖德科斯": "https://shop.santacruz.com.tw/search?q={}",
    "萬家福": "https://online.uni-prosperity.com.tw/zh/search/?q={}",
    "好市多": "https://www.costco.com.tw/search?text={}",
    "愛買": "https://ai4.ysdt.com.tw/BW067863",
}

# Verified warehouse-only listings, not live prices or proof of inventory.
WAREHOUSE = "https://www.costco.com.tw/Warehouse-Only/Food-Beverages/"
EGGS = {
    "全佑牧場 冷藏平飼雞蛋 M規格 30顆入": "Fresh/Quan-You-Farm-Chilled-Cage-Free-Eggs-M-30-Count/p/132033",
    "台美牧場 冷藏平飼雞蛋 M規格 30顆入": "Fresh/Tai-Mei-Farm-Chilled-Cage-Free-Eggs-M-30-Count/p/135781",
    "台美牧場 冷藏平飼雞蛋 LL 規格 30顆入": "Fresh/Tai-Mei-Farm-Chilled-Cage-Free-Eggs-LL-30-Count/p/136452",
    "綠璽牧場 冷藏平飼紅殼雞蛋 M規格 15顆 X 2盒": "Fresh/Grass-Farm-Chilled-Cage-Free-Eggs-M-15-Count-X-2-Case/p/145959",
    "綠璽牧場 冷藏平飼紅殼雞蛋 L規格 15顆入": "Chilled/Grass-Farm-Chilled-Cage-Free-Eggs-L-15-Count/p/161307",
}


def parse(name, card):
    title, price, stock, *links = card
    if name == "雞蛋":
        if not re.search("雞蛋|殼蛋|洗選蛋|動福蛋|走地蛋|好蛋|伊利蛋|放牧蛋|平飼蛋", title):
            return None
        if re.search("麵|沙琪瑪|餅|粉|保鮮盒|鐵蛋|收納|調理|蛋液|蒸蛋|雞蛋豆|熟蛋|雞蛋包|蛋黃酥|皮蛋|鴨蛋|蛋捲|蛋糕|布丁|雞蛋花|雞蛋仔|蛋盒|蛋架|水餃|茶葉蛋|醬油|零食|玩具", title):
            return None
    elif name not in title:
        return None
    money = re.fullmatch(r"\s*(?:NT\$?|TWD|\$)?\s*([\d,]+)(?:\.00?)?\s*元?\s*", price, re.I)
    listed = (int(money[1].replace(",", "")) or None) if money else None
    amount = listed if stock is not False else None
    size = re.search(r"(\d+(?:\.\d+)?)\s*(kg|公斤|公克|克|g)(?:\s*[xX×*]\s*(\d+))?", title, re.I) or re.search(r"(\d+(?:\.\d+)?)\s*(kg|公斤|公克|克|g|顆|粒|入)(?:\s*[xX×*]\s*(\d+))?", title, re.I)
    grams = None
    if size and size[2] not in ("顆", "粒", "入"):
        grams = float(size[1]) * int(size[3] or 1) * (1000 if size[2].lower() in ("kg","公斤") else 1)
    return dict(product_title=title, price=amount, listed_price=listed, in_stock=stock, url=links[0] if links else "",
                unit=size[0] if size else "包裝", per_100g=round(amount*100/grams, 4) if grams and amount else None)



class Cards(HTMLParser):
    def __init__(self):
        super().__init__()
        self.cards = []
        self.json_ld = False

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "script":
            self.json_ld = a.get("type") == "application/ld+json"
        if "shopcart" in (a.get("class") or "").split():
            title = (a.get("data-name") or "")+" "+re.sub(r"g克.*$", "g", a.get("data-variant") or "")
            title = re.sub(r"(\d+(?:\.\d+)?g)\s+\1$", r"\1", title.strip(), flags=re.I)
            if title:
                self.cards.append((title.strip(),a.get("data-price") or "",a.get("data-ifavailable")!="false", "/zh/"+a["data-pid"]+".html" if (a.get("data-pid") or "").isdigit() else ""))

    def handle_endtag(self, tag):
        if tag == "script":
            self.json_ld = False

    def handle_data(self, data):
        if not self.json_ld:
            return
        try:
            stack = [json.loads(data)]
        except ValueError:
            return
        while stack:
            node = stack.pop()
            if isinstance(node,list):
                stack.extend(node)
            elif isinstance(node,dict):
                stack.extend(node.values())
                if node.get("@type")!="Product" or not isinstance(node.get("name"),str):
                    continue
                offers = node.get("offers") or [{}]
                for offer in offers if isinstance(offers, list) else [offers]:
                    if not isinstance(offer, dict):
                        offer = {}
                    price = offer.get("price") if offer.get("priceCurrency") == "TWD" else None
                    state = str(offer.get("availability")).split("/")[-1]
                    self.cards.append((node["name"], str(price or ""), state not in
                                       ("OutOfStock","Discontinued","SoldOut"), node.get("url") or ""))


def embedded_cards(host, html):
    if host != "shop.santacruz.com.tw":
        return
    for marker in re.finditer(r"window\.c12t\s*=\s*", html):
        try:
            data, _ = json.JSONDecoder().raw_decode(html, marker.end())
        except ValueError:
            continue
        for item in data.get("impressions", []):
            yield item["name"], str(item.get("price") or ""), None


def listing_url(store, name):
    return SITES[store].format(quote(name, safe=""))


def fetch(store, name):
    target=urlsplit(listing_url(store, name))
    for _ in range(3):
        status, value = request_page(target, name)
        if status == 200:
            return value
        if status not in (301, 302, 303, 307, 308) or not value:
            return []
        dest = urlsplit(urljoin(target.geturl(), value))
        if dest.scheme != "https" or dest.netloc != target.netloc:
            return []
        target = dest
    return []


def request_page(target, name):
    conn=HTTPSConnection(target.hostname,timeout=10)
    try:
        path=quote(target.path,safe="/%")+("?" + target.query if target.query else "")
        conn.request("GET",path,headers={"Accept":"text/html"})
        response=conn.getresponse()
        if response.status!=200:
            return response.status, response.getheader("Location")
        data=response.read(4_000_001)
        if len(data)>4_000_000:
            return 200, []
        reader=Cards()
        html = data.decode("utf-8","replace")
        reader.feed(html)
        reader.close()
        reader.cards.extend(embedded_cards(target.hostname, html))
        return 200, [q for card in reader.cards if (q := parse(name, card))]
    finally:
        conn.close()


_pool=ThreadPoolExecutor(max_workers=10,thread_name_prefix="m7-price")


def compare(name):
    jobs={_pool.submit(fetch,store,name):store for store in SITES}
    done,pending=wait(jobs,timeout=15)
    for job in pending:
        job.cancel()
    products={store:[] for store in SITES}
    for job in done:
        if not job.cancelled() and job.exception() is None:
            products[jobs[job]]=job.result()
    for title, path in EGGS.items():
        item = parse(name, (title, "", None, WAREHOUSE + path))
        if item:
            products["好市多"].append(dict(item, warehouse=True))

    rows = []
    for store, items in products.items():
        site = listing_url(store, name)
        unique = {}
        for item in items:
            link = urljoin(site, item["url"])
            if urlsplit(link).scheme != "https" or urlsplit(link).netloc != urlsplit(site).netloc:
                link = site
            item["url"] = link
            key = (item["product_title"], item["price"], link)
            unique[key] = item
        rows.append(dict(store=store, website=site, products=list(unique.values())))
    priced = [q for row in rows for q in row["products"] if q["price"]]
    weighted = bool(priced) and all(q["per_100g"] for q in priced)
    field = "per_100g" if weighted else "price"
    for row in rows:
        row["products"].sort(key=lambda q: (q[field] is None, q[field], q["product_title"]))
        row["offer"] = next((q for q in row["products"] if q["price"]), None)
    choice = min((r for r in rows if r["offer"]),
                 key=lambda r:(r["offer"][field],r["store"]),default=None)
    return dict(rows=rows,selected=choice["store"] if choice else None,
                basis="每 100g" if weighted else "依包裝",
                observed_at=datetime.now(timezone.utc).isoformat())
