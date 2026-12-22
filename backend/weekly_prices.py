"""M6 read-only adapter for M7. A separate disk cache keeps crawling off the request path."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import json
import logging
import os
from pathlib import Path
import re
from threading import Lock, Thread
import time
import unicodedata

from . import shopping_live
from .weekly_amis import refresh_report

PRODUCTS = "雞蛋 白米 沙拉油 鹽 醬油 糖 香油 板豆腐 雞胸肉 高麗菜 紅蘿蔔 洋蔥 青花菜 地瓜 牛番茄 香菇 蒜頭 薑 青蔥 太白粉 黑胡椒 小黃瓜 馬鈴薯 豬絞肉 白蘿蔔 杏鮑菇 橄欖油 豆腐 菠菜 小白菜 絲瓜 四季豆 白花椰菜 黑木耳 莧菜 白醋 豬肉絲 地瓜葉 蘑菇 青江菜 芹菜 玉米筍 金針菇 辣椒 雞腿肉 青椒 甜椒 茄子 鮮奶 米酒 蝦米 白胡椒粉 竹筍 蘆筍 豆干 大白菜 胡椒粉 茭白筍 大黃瓜 枸杞 紅辣椒 芋頭 南瓜 蝦仁 蠔油 豬肉片 綠豆芽 豬里肌 山藥 豆皮 苦瓜 豆包 紅甜椒 鴻喜菇 香菜 吻仔魚 芥菜 九層塔 醬油膏 排骨 雞腿 韭黃 空心菜 蝦皮 豬後腿肉 豆芽菜 韭菜 櫻花蝦 代糖 素火腿 A菜 豆豉 糙米 百頁豆腐 韭菜花 蒜苗 荷蘭豆 玉米 玉米粒 嫩豆腐 豌豆 蓮藕 冬瓜 豌豆苗 茼蒿 高筋麵粉 紅棗 鮭魚 鯛魚片 松阪豬 豬五花 牛肉片".split()
LIQUIDS = {"蠔油", "醬油膏", "白醋", "鮮奶", "沙拉油", "醬油", "香油", "米酒", "橄欖油"}
SPECIAL = {
    "雞蛋": r"雞蛋|殼蛋|洗選蛋|放牧蛋|好蛋|動福蛋|平飼蛋|伊利蛋",
    "鹽": r"碘鹽|海鹽|精鹽|食鹽",
    "糖": r"細砂糖?|砂糖|特砂|蔗糖",
}
EXCLUDE = re.compile(
    r"可樂果|蒜香九層塔|椒鹽|古早味排骨|鐵路排骨|藥燉|豉汁蒸|脆片|肉紙|肉干|卡滋DIY|燒辣|精燉|羊羹|缺貨中|黑糖|冰糖|鹽烤|鹹香|金湯|蔭冬瓜|脆紅棗|素蠔油|芳香|香水|滷|沙茶|豆苗盤|照燒|茶包|糕|麻糬|麥片|瓜子|飯糰|肉乾|零嘴|蜜餞|蒸地瓜|烤地瓜|冰烤|舒迷輕食|肉燥|香辣|泰式|雞塊|蒜香黑胡椒|豆乾|糖醋|味醂|漬|熟好味|濃湯|濃縮|拌飯|調理|醬料|雞蛋豆腐|芙蓉豆腐|凍豆腐|油豆腐|乾香菇|香菇素|香菇丸|口味|風味|調味|水餃|鍋貼|醃|餅|粉包|麵(?!粉)|醬包|泡菜|香草|煙燻|香燻|舒肥|迷迭香|"
    r"洗碗|清潔|驅蟲|種子|保養|面膜|沐浴|洗手|瓶塞|噴霧|素肉|糖果|飲料|辣味|即食|拌醬|零食|鹽酥|"
    r"[xX×*]\s*(?:[2-9]|\d{2,})(?!\d)|(?:[2-9]|\d{2,})\s*(包|盒|瓶|袋|片)(?:組|[(])")
SIZE = re.compile(r"(\d+(?:\.\d+)?)(?:\s*[-~至]\s*\d+(?:\.\d+)?)?\s*(公斤|kg|公克|克|g|ml|毫升|cc|公升|l)", re.I)
_guard = Lock()
_next_refresh = 0.0
_log = logging.getLogger(__name__)


def package(name, title):
    title = unicodedata.normalize("NFKC", title)
    if EXCLUDE.search(title):
        return None
    if name in ("雞腿", "排骨", "豆干", "蝦米", "芋頭", "冬瓜", "玉米", "南瓜", "九層塔") and re.search("湯|茶|粉|酥|糖|豆干絲|烤|炸|乾拌|籽|脆|粥|煎|香腸|調理|罐頭", title):
        return None
    if name == "地瓜" and "地瓜葉" in title:
        return None
    if name == "豬肉絲" and not re.search("國產|冷藏|生鮮|冷凍", title):
        return None
    if name == "辣椒" and not re.search("履歷|有機|生鮮", title):
        return None
    match = re.search(SPECIAL.get(name, re.escape(name)), title)
    if not match:
        return None
    tail = title[match.end():].strip()
    if name == "雞蛋":
        count = re.search(r"(\d+)\s*(?:顆|粒|入)", tail)
        if count and 1 <= int(count[1]) <= 60:
            return int(count[1]), "顆"
        return None
    if re.match(r"[\u4e00-\u9fff]", tail) and not tail.startswith(("約", "每", "真空", "產銷")):
        return None
    size = SIZE.search(tail)
    if not size:
        return None
    unit = size[2].lower()
    liquid = unit in ("ml", "毫升", "cc", "公升", "l")
    if liquid != (name in LIQUIDS):
        return None
    quantity = float(size[1]) * (1000 if unit in ("公斤", "kg", "公升", "l") else 1)
    if not 1 <= quantity <= 999999:
        return None
    return round(quantity, 3), "毫升" if liquid else "克"


def normalized(name, data):
    for row in data["rows"]:
        for product in row["products"]:
            price = product["price"]
            if not price or price <= 0 or product.get("in_stock") is False or product.get("warehouse"):
                continue
            pack = package(name, product["product_title"])
            if not pack:
                continue
            yield dict(product_name="食用油" if name == "沙拉油" else name,
                       unit=pack[1], package_quantity=pack[0], price=price, currency="TWD",
                       store=row["store"], product_title=product["product_title"],
                       source_url=product["url"], observed_at=data["observed_at"],
                       source_type="live", availability="in_stock" if product.get("in_stock") else "unknown")


def read_cache(folder):
    offers = []
    stale = []
    for name in PRODUCTS:
        try:
            data = json.loads((folder / (name+".json")).read_text(encoding="utf8"))
            age = datetime.now(timezone.utc) - datetime.fromisoformat(data["observed_at"])
            if timedelta() <= age <= timedelta(hours=24):
                offers.extend(normalized(name, data))
                if age < timedelta(hours=1):
                    continue
        except (OSError, KeyError, ValueError, TypeError):
            pass
        stale.append(name)
    try:
        data = json.loads((folder / "amis.json").read_text(encoding="utf8"))
        now = datetime.now(timezone.utc)
        age = now - datetime.fromisoformat(data["observed_at"])
        if timedelta() <= age <= timedelta(hours=24):
            retail = {(x["product_name"], x["unit"]) for x in offers}
            today = now.astimezone(timezone(timedelta(hours=8))).date()
            offers.extend(x for x in data["quotes"]
                          if (x["product_name"], x["unit"]) not in retail
                          and 0 <= (today-datetime.fromisoformat(x["observed_at"]).date()).days <= 3)
        if timedelta() <= age < timedelta(hours=1):
            return offers, stale
    except (OSError, KeyError, ValueError, TypeError):
        pass
    return offers, ["amis", *stale]


def refresh(folder, names):
    def update(name):
        try:
            if name == "amis":
                return refresh_report(folder)
            data = shopping_live.compare(name)
            if not list(normalized(name, data)):
                return
            target = folder / (name+".json")
            tmp = target.with_suffix(".tmp")
            tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf8")
            tmp.replace(target)
        except Exception:
            _log.exception("M6 refresh failed for %s", name)
    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(update, names))


def live_prices():
    global _next_refresh
    folder = Path(os.environ["M6_MARKET_CACHE"])
    folder.mkdir(parents=True, exist_ok=True)
    offers, stale = read_cache(folder)
    with _guard:
        if stale and time.monotonic() >= _next_refresh:
            _next_refresh = time.monotonic() + 600
            Thread(target=refresh, args=(folder, stale), daemon=True).start()
    return offers
