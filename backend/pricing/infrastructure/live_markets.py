"""Five-store online results are transient and never mixed with demo/verified rows."""
import copy
import json
import logging
import time
from threading import BoundedSemaphore, Lock
import unicodedata
import re
from concurrent.futures import ThreadPoolExecutor, wait
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
from http.client import HTTPException, HTTPSConnection
from urllib.parse import quote, urljoin, urlsplit

log = logging.getLogger("backend.pricing.infrastructure.live_markets")  # name kept from before the module moved

SITES = {
    "全聯福利中心": "https://shop.pxgo.com.tw/hourArrive/category/{}",
    "聖德科斯": "https://shop.santacruz.com.tw/search?q={}",
    "萬家福": "https://online.uni-prosperity.com.tw/zh/search/?q={}",
    "好市多": "https://www.costco.com.tw/search?text={}",
    "愛買": "https://tw.buy.yahoo.com/search/product?p=%E6%84%9B%E8%B2%B7%20{}",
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


# PXGo renders a limited product list per public category.
PX_GROUPS = (
    ("蛋$|蛋品", "86945-243"),
    ("鮮乳|牛奶|鮮奶", "87126-801001"),
    ("豆漿|米漿", "86982-283"),
    ("豆腐|豆干|豆皮", "86964-786"),
    ("雞|鴨|鵝", "86968-270"),
    ("豬", "86971-269"), ("牛", "86966-268"), ("羊", "86967-346"),
    ("魚|鮭|鱈", "86962-778"), ("蝦|蟹", "87066-779002"),
    ("菇|木耳", "87058-261001"), ("(?<!洋)蔥|薑|蒜", "87056-262001"),
    ("花椰|花菜|芽菜", "87057-260001"),
    ("西瓜|哈密瓜|木瓜|香瓜|水果|蘋果|芭樂|莓|梨|香蕉|葡萄|桃|橘|橙|柑|鳳梨|芒果|奇異果|檸檬|酪梨", "86961-263"),
    ("高麗菜|甘藍|瓜|蘿蔔|茄|地瓜$|馬鈴薯|洋蔥|玉米|椒|筍", "87055-259001"),
    ("菜|葉|萵苣", "87059-258001"),
)
MILK = ("牛奶", "鮮乳", "鮮奶")

# Only expand broad ingredient queries. A named cut must stay that cut.
FRESH_GROUPS = {
    "雞肉": r"全雞|雞(?:清?胸肉?|里肌肉?|小腿|腿排肉?|腿肉?|二節翅|三節翅|翅小腿|翅|肉|骨腿|切塊|半隻)",
    "雞胸": r"雞清?胸肉?", "雞胸肉": r"雞清?胸肉?",
    "雞里肌": r"雞里肌肉?", "雞里肌肉": r"雞里肌肉?",
    "雞腿": r"雞(?:小腿|腿排肉?|腿肉?|骨腿)",
    "雞腿肉": r"雞腿(?:排肉?|肉)", "雞腿排": r"雞腿排肉?",
    "去骨雞腿肉": r"(?:去骨|無骨)雞腿(?:排肉?|肉)",
    "雞翅": r"雞(?:二節|三節)?翅",
    "豬肉": r"豬(?:五花肉?|梅花肉?|里肌肉?|絞肉|後腿肉|小排|肉)|五花豬|梅花豬|松阪豬|(?<!牛)五花肉|梅花肉",
    "牛肉": r"牛(?:五花肉?|小排|腱肉?|絞肉|肉)|五花牛|肥牛卷",
    "魚肉": r"魚肉|(?:鯛魚|鮭魚|鱸魚|鱈魚)(?:排|腹肉|下巴|丁)?",
    "豆腐": r"(?:板|嫩|傳統)?豆腐",
    "番茄": r"(?:牛|大|小)?(?:番茄|蕃茄)",
}
NON_FRESH = re.compile(
    r"寵物|貓|狗|犬|飼料|毛孩|西莎|寶路|零食|肉鬆|肉乾|肉干|肉條|香腸|火腿|肉丸|雞塊|"
    r"調理|即食|熟食|咖哩|飯料|便當|醃|烤|炸|滷|煙燻|鹽水|麻辣|辣味|黑胡椒|蒜香|照燒|"
    r"水餃|餛飩|漢堡|披薩|罐頭|素雞|素肉|植物肉|雞蛋豆腐|油豆腐|凍豆腐|百頁豆腐|番茄醬|"
    r"肉泥|啾嚕|ciao|十三香|油雞|醉雞|高粱|鹽麴|鹽麹|卡啦|咔啦|醬燒|吮指|紅燒|麵|"
    r"鹹豬肉|芙蓉豆腐|臭豆腐|肉酥|肉罐|肉羹|肉粉|三杯|蜜汁|香煎|椒麻|羹湯|湯包|"
    r"花椒|脆皮|香辣|香蒜|BBQ|裹粉|酥皮|胡椒|和風|泰式|日式|義式|紐奧良|蒲燒|蒜味|"
    r"香檸|薄鹽|牛豬|豬牛|松露|燉|原味嫩雞胸|嫩煎|舒食|不含|預購|辣雞|熟製|香酥|"
    r"滿漢大餐|來一客|川辣|蔥燒|炒飯|燉飯|飯糰|粥品|香料|肉紙|燴飯|羹飯|調味包",
    re.I,
)


def matches_product(name: str, title: str) -> bool:
    """Allow brand/origin prefixes and pack sizes, but not another food after the keyword."""
    keyword = unicodedata.normalize("NFKC", name).strip().casefold()
    product = unicodedata.normalize("NFKC", title).casefold()
    if keyword in FRESH_GROUPS and NON_FRESH.search(product):
        return False
    if keyword in FRESH_GROUPS:
        match = re.search(FRESH_GROUPS[keyword], product)
        if not match:
            return False
        tail = product[match.end():]
        if keyword not in ("豆腐", "番茄"):
            tail = re.sub(r"去皮|帶皮|去骨|帶骨|無骨|切片|切塊|切丁|厚切|薄切|小包裝|炒肉片|棒棒腿", "", tail)
        product = product[:match.start()] + keyword + tail
    if keyword in MILK:
        product = re.sub("|".join(MILK), keyword, product)
    if not keyword or keyword not in product:
        return False
    prefix, _, suffix = product.rpartition(keyword)
    if re.search(r"水餃|鍋貼|煎餃|餡餅|包子|泡麵|餅乾|風味|口味", prefix):
        return False
    if re.search(r"泡菜|醃漬|酸菜|乾燥|罐頭|熟食|香草|調味|舒肥|煙燻|胡椒味|巧克力|草莓味|香燻|鹹水|迷迭香|舒迷輕食", prefix):
        return False
    if suffix.startswith("片") and not re.search("肉|魚|雞", keyword):
        return False
    if suffix.startswith("包") or (keyword == "高麗菜" and re.search("瓶|罐|醃|漬", suffix)):
        return False
    suffix = re.sub(r"#\s*\d+|產銷履歷|非基因改造|裸賣|貼體|真空包裝", "", suffix)
    if keyword in MILK:
        suffix = re.sub("全脂|低脂|脫脂|無乳糖", "", suffix)
    suffix = re.sub(r"±\s*\d+(?:\.\d+)?\s*%", "", suffix)
    suffix = re.sub(r"[\s·・/×*()+\-±~.,:【】\[\]約共每]+", "", suffix)
    return re.fullmatch(
        r"(?:\d|kg|mg|ml|lb|g|l|x|公斤|公克|斤|克|毫升|公升|顆|粒|個|入|包|袋|盒|罐|瓶|箱|杯|片|條|支|尾|隻|塊|串|把|束|棵|份|台斤|裝|冷藏|冷凍|常溫|台灣產|台灣|臺灣|國產|有機|大顆|小顆)*",
        suffix,
    ) is not None


def parse(name, card):
    title, price, stock, *links = card
    if name == "雞蛋":
        if not re.search("雞蛋|殼蛋|洗選蛋|動福蛋|走地蛋|好蛋|伊利蛋|放牧蛋|平飼蛋", title):
            return None
        if re.search("麵|沙琪瑪|餅|粉|保鮮盒|鐵蛋|收納|調理|蛋液|蒸蛋|雞蛋豆|熟蛋|雞蛋包|蛋黃酥|皮蛋|鴨蛋|蛋捲|蛋卷|蛋糕|布丁|雞蛋花|雞蛋仔|蛋盒|蛋架|水餃|茶葉蛋|醬油|零食|玩具", title):
            return None
    elif not matches_product(name, title):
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
            variant = re.sub(r"g克.*$", "g", a.get("data-variant") or "")
            variant = re.sub(r"(\d+)PC(粒|顆|入|棵|個)", r"\1\2", variant, flags=re.I)
            variant = re.sub(r"^1([粒顆入棵個])\s*x\s*1\s*x\s*1\1$", r"1\1", variant)
            variant = re.sub(r"(?i)(?<=\d)(?:bottle|box|pack|bag|pc|can|pkg|bt|pk)(?=[瓶盒包袋粒顆罐個入]|$)", "", variant)
            variant = re.sub(r"(?i)(ml|kg|g)(?:毫升|公斤|克)", r"\1", variant)
            variant = re.sub(r"(?i)\s*x\s*1\s*x\s*1[瓶盒包袋粒顆罐個入]?$", "", variant)
            title = re.split("※(?:因配送|實際到貨|到貨效期)", a.get("data-name") or "")[0].strip()
            if not title.casefold().endswith(variant.casefold()):
                title += " " + variant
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
                                       ("OutOfStock","Discontinued","SoldOut"), node.get("url") or offer.get("url") or ""))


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
    if store == "愛買":
        # Broad terms mostly return prepared food on the marketplace.
        term = {"牛肉": "牛小排", "魚肉": "鮭魚", "豬肉": "豬五花"}.get(name, name)
        return SITES[store].format(quote(term, safe=""))
    if store == "全聯福利中心":
        for pattern, code in PX_GROUPS:
            if re.search(pattern, name):
                return SITES[store].format(code)
        return px_search_url(name)
    return SITES[store].format(quote(name, safe=""))


def px_search_url(name):
    return "https://shop.pxgo.com.tw/hourArrive/search/result?q=" + quote(name, safe="")


_browser_slots = BoundedSemaphore(2)


def costco_cards(url, name):
    """Read rendered listings, excluding the separate per-unit price."""
    from playwright.sync_api import sync_playwright

    # Bounded wait: never park a pool thread behind other browsers for the whole request.
    if not _browser_slots.acquire(timeout=8):
        log.warning("costco browser slots busy; skipping browser listing for %r", name)
        return []
    try:
        with sync_playwright() as playwright:
            return _costco_cards(playwright, url, name)
    finally:
        _browser_slots.release()


def _costco_cards(playwright, url, name):
    # The pinned Playwright build installs Chrome for Testing. Retain support
    # for workstations that already use a system installation of Chrome.
    bundled = Path(playwright.chromium.executable_path).is_file()
    browser = playwright.chromium.launch(
        channel="chromium" if bundled else "chrome", headless=True, timeout=6000
    )
    try:
        page = browser.new_page()
        page.goto(url, wait_until="domcontentloaded", timeout=9500)
        cards = page.locator("li.product-list-item")
        cards.locator('a[href*="/p/"]').first.wait_for(state="attached", timeout=9500)
        rows = cards.evaluate_all("""items => items.map(el => {
            const link = [...el.querySelectorAll('a[href*="/p/"]')]
                .find(a => a.innerText.trim());
            const price = [...el.querySelectorAll('span.notranslate')]
                .find(s => s.innerText.trim().startsWith('$'));
            return [link?.innerText.trim() || '', price?.innerText.trim() || '',
                    !el.innerText.includes('缺貨'), link?.href || ''];
        })""")
        return [q for row in rows if (q := parse(name, row))]
    finally:
        browser.close()


def fetch(store, name):
    target=urlsplit(listing_url(store, name))
    if store == "愛買" and name in AMART_FALLBACK:
        try:
            items = fetch_listing(target, name)
        except (OSError, HTTPException):
            items = []
        if items:
            return items
        alternate = listing_url(store, AMART_FALLBACK[name])
        return fetch_listing(urlsplit(alternate), name)
    if store == "好市多":
        try:
            return costco_cards(target.geturl(), name)
        except ImportError:
            pass
    if store == "全聯福利中心" and name in FRESH_GROUPS:
        products = {}
        for url in dict.fromkeys((target.geturl(), px_search_url(name))):
            try:
                items = fetch_listing(urlsplit(url), name)
            except (OSError, HTTPException):
                continue
            for item in items:
                key = ("".join(item["product_title"].split()), item["price"])
                if not item["url"]:
                    item["url"] = url
                products.setdefault(key, item)
        return list(products.values())
    return fetch_listing(target, name)


def fetch_listing(target, name):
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
        if target.hostname == "tw.buy.yahoo.com":
            return 200, amart_products(name, reader.cards)
        return 200, [q for card in reader.cards if (q := parse(name, card))]
    finally:
        conn.close()


AMART_FALLBACK = {"雞肉": "雞腿", "豬肉": "豬里肌", "牛肉": "牛腱", "魚肉": "鯛魚"}


def amart_products(name, cards):
    """Only accept explicitly labelled Amart listings from Yahoo Shopping."""
    products = []
    for title, price, stock, *links in cards:
        marker = re.search(r"【愛買(?:冷凍|冷藏|常溫)?】\s*$", title)
        if not marker or not links or not isinstance(links[0], str):
            continue
        try:
            link = urlsplit(links[0])
        except ValueError:
            continue
        if link.scheme != "https" or link.netloc != "tw.buy.yahoo.com" or not link.path.startswith("/gdsale/"):
            continue
        item = parse(name, (title[:marker.start()].strip(), price, stock, links[0]))
        if item:
            item["product_title"] = title
            products.append(item)
    return products


_pool=ThreadPoolExecutor(max_workers=10,thread_name_prefix="m7-price")


def compare(name, *, render_costco=True):
    jobs={_pool.submit(fetch,store,name):store for store in SITES
          if render_costco or store != "好市多"}
    done,pending=wait(jobs,timeout=20)
    for job in pending:
        job.cancel()
    products={store:[] for store in SITES}
    for job in done:
        if not job.cancelled() and job.exception() is None:
            products[jobs[job]]=job.result()
    live_titles = {"".join(q["product_title"].split()) for q in products["好市多"]}
    for title, path in EGGS.items():
        if "".join(title.split()) in live_titles:
            continue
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


_CACHE_TTL = 900
_CACHE_MAX = 200
_cache = {}
_cache_lock = Lock()


def compare_cached(name, *, before_fetch=None):
    """compare() with a 15-minute in-process cache for member-facing live lookups.

    before_fetch runs only on a miss (the expensive path that scrapes five sites and may
    start Chromium), so callers can rate-limit real fetches without penalising repeats.
    """
    key = "".join(unicodedata.normalize("NFKC", name).casefold().split())
    now = time.monotonic()
    with _cache_lock:
        hit = _cache.get(key)
        if hit and now - hit[0] < _CACHE_TTL:
            return copy.deepcopy(hit[1])
    if before_fetch:
        before_fetch()
    result = compare(name)
    with _cache_lock:
        _cache[key] = (time.monotonic(), result)
        if len(_cache) > _CACHE_MAX:
            for stale in sorted(_cache, key=lambda k: _cache[k][0])[:len(_cache) - _CACHE_MAX]:
                del _cache[stale]
    return copy.deepcopy(result)
