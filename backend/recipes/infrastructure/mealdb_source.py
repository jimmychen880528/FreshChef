"""外部食譜來源（RecipeSource）：TheMealDB。

- 服務層只依賴 RecipeSource 介面；MealDbRecipeSource 由 get_recipe_source() 依 .env 建立，用 Depends 注入。
- 回傳的每一筆都轉成和 recipe_catalog 相同的格式，之後走同一套驗證（忌口、廚具、排序）。
- 任何錯誤（逾時、連不上、格式不對）都回空清單：推薦只用資料庫的結果，使用者照樣能用。
- TheMealDB 的食材是英文，用 EN_TO_ZH 翻成固定清單的寫法；對不到的保留英文，會被算成「缺料」。
- 免費金鑰 1 只限開發與學習用途；正式上線要換成付費金鑰（放 .env 的 MEALDB_API_KEY）。
"""

import json, logging, os, re
from concurrent.futures import ThreadPoolExecutor, wait
from fractions import Fraction
from typing import Protocol
from urllib.parse import quote
from urllib.request import Request, build_opener, ProxyHandler
from ...integrations.http import NoRedirect
from ...food_knowledge.api import KITCHENWARE
from ...food_knowledge.api import canonical, norm

log = logging.getLogger("backend.recipes.infrastructure.mealdb_source")  # name kept from before the module moved

SOURCE = "themealdb"
MAX_RESPONSE = 2 * 1024 * 1024  # 單次回應上限；lookup 一筆約數 KB
NOTE = "此食譜來自 TheMealDB（英文食譜，經翻譯），份量與步驟請自行確認。"


class RecipeSource(Protocol):
    def search(self, ingredient_names: list[str]) -> list[dict]:
        """依庫存食材名稱（依效期排序）找外部食譜；回傳 recipe_catalog 格式的清單，失敗回 []。"""
        ...

    def search_names(self, words: list[str]) -> list[dict]:
        """依英文菜名（最多 3 個）找外部食譜；格式同 search，失敗回 []。"""
        ...


# 庫存名稱（中文）→ TheMealDB 搜尋用的英文食材。只放查過 TheMealDB 有結果的寫法。
# 小白菜在 TheMealDB 沒有對應（Bok Choi 是青江菜），所以不放。
ZH_TO_MEALDB = {
    "高麗菜": ("cabbage",),
    "菠菜": ("spinach",),
    "青江菜": ("bok_choi",),
    "紅蘿蔔": ("carrots",),
    "牛番茄": ("tomatoes",),
    "雞蛋": ("eggs",),
    "雞胸肉": ("chicken_breast", "chicken_breasts"),
    "雞肉": ("chicken",),
    "豬肉片": ("pork",),
    "豬肉": ("pork",),
    "豬絞肉": ("minced_pork",),
    "板豆腐": ("tofu",),
    "豆腐": ("tofu",),
    "牛肉": ("beef",),
    "洋蔥": ("onion",),
    "馬鈴薯": ("potatoes",),
    "青花菜": ("broccoli",),
    "蝦": ("prawns",),
    "鮭魚": ("salmon",),
    "蘑菇": ("mushrooms",),
    "小黃瓜": ("cucumber",),
}

# TheMealDB 食材（小寫）→ 中文。主要食材用固定清單 v2 的寫法；常備調味料用 recipe_rules.STAPLES 的寫法。
# fmt: off
EN_TO_ZH = {
    "cabbage": "高麗菜", "white cabbage": "高麗菜", "savoy cabbage": "高麗菜", "chinese cabbage": "大白菜",
    "napa cabbage": "大白菜", "spinach": "菠菜", "bok choi": "青江菜", "bok choy": "青江菜", "carrot": "紅蘿蔔",
    "carrots": "紅蘿蔔", "tomato": "牛番茄", "tomatoes": "牛番茄", "plum tomatoes": "牛番茄",
    "cherry tomatoes": "小番茄", "egg": "雞蛋", "eggs": "雞蛋", "free-range eggs": "雞蛋", "free-range egg": "雞蛋",
    "egg yolks": "蛋黃", "egg white": "蛋白", "chicken breast": "雞胸肉", "chicken breasts": "雞胸肉",
    "chicken": "雞肉", "chicken thighs": "雞腿肉", "pork": "豬肉", "minced pork": "豬絞肉", "ground pork": "豬絞肉",
    "pork belly": "豬五花", "pork belly slices": "豬五花", "tofu": "豆腐", "silken tofu": "豆腐",
    "firm tofu": "板豆腐", "beef": "牛肉", "minced beef": "牛絞肉", "ground beef": "牛絞肉", "onion": "洋蔥",
    "onions": "洋蔥", "red onions": "紫洋蔥", "spring onions": "青蔥", "scallions": "青蔥", "garlic": "大蒜",
    "garlic clove": "大蒜", "minced garlic": "大蒜", "ginger": "薑", "potatoes": "馬鈴薯", "potato": "馬鈴薯",
    "broccoli": "青花菜", "mushrooms": "蘑菇", "shiitake mushrooms": "香菇", "cucumber": "小黃瓜", "rice": "白米",
    "prawns": "蝦", "king prawns": "蝦", "shrimp": "蝦", "salmon": "鮭魚", "milk": "牛奶", "butter": "奶油",
    "flour": "麵粉", "plain flour": "麵粉", "cornstarch": "太白粉", "honey": "蜂蜜", "lemon": "檸檬",
    # 常備調味料（不算缺料）
    "water": "水", "salt": "鹽", "soy sauce": "醬油", "sugar": "砂糖", "caster sugar": "砂糖",
    "vegetable oil": "食用油", "olive oil": "橄欖油", "sesame oil": "香油", "black pepper": "黑胡椒",
    "pepper": "胡椒粉", "rice vinegar": "醋", "vinegar": "醋", "rice wine": "米酒", "oil": "食用油",
    "sesame seed oil": "香油", "unsalted butter": "奶油", "lemon juice": "檸檬汁", "cheese": "起司",
    "chicken stock": "雞高湯",
    # 主管 2026-12-16：補常見食材，讓忌口／少油少鹽比對得到（油脂類會被 health_rules 算進油量）
    "bacon": "培根", "streaky bacon": "培根", "smoked bacon": "培根", "beef brisket": "牛腩", "fish sauce": "魚露",
    "sunflower oil": "葵花油", "lard": "豬油", "lamb": "羊肉", "prawn": "蝦", "coriander": "香菜",
    "fresh coriander": "香菜", "cilantro": "香菜", "cream": "鮮奶油", "double cream": "鮮奶油",
    "heavy cream": "鮮奶油", "single cream": "鮮奶油", "mushroom": "蘑菇", "peanut": "花生", "peanuts": "花生",
    "chorizo": "西班牙臘腸", "pancetta": "義式培根", "prosciutto": "生火腿", "ham": "火腿", "sausage": "香腸",
    "sausages": "香腸", "anchovy fillet": "鯷魚", "anchovy fillets": "鯷魚", "lamb mince": "羊絞肉",
    "pork chop": "豬排", "pork chops": "豬排", "salted butter": "奶油", "sea salt": "鹽", "dark soy sauce": "老抽",
    "light soy sauce": "生抽", "oyster sauce": "蠔油", "spring onion": "青蔥",
}
# fmt: on

# 英文關鍵字 → 過敏原（固定清單 11 類 + 常見品項）。翻不到中文的食材也要能擋過敏，所以另外用英文掃一次。
ALLERGEN_KEYWORDS = {
    ("shrimp", "prawn", "crab", "lobster", "crayfish"): ("甲殼類", "蝦", "蟹"),
    ("mango",): ("芒果",),
    ("peanut",): ("花生",),
    ("milk", "cheese", "butter", "cream", "yogurt", "yoghurt", "parmesan", "mozzarella", "cheddar", "ghee"): (
        "牛奶羊奶",
        "牛奶",
    ),
    ("egg",): ("蛋", "雞蛋"),
    ("almond", "walnut", "cashew", "pistachio", "hazelnut", "pecan", "macadamia"): ("堅果類",),
    ("sesame", "tahini"): ("芝麻",),
    ("flour", "bread", "pasta", "spaghetti", "noodle", "wheat", "breadcrumb", "soy sauce", "couscous"): (
        "含麩質穀物",
        "麵粉",
    ),
    ("soy", "tofu", "edamame", "miso"): ("大豆", "黃豆"),
    ("fish", "salmon", "tuna", "cod", "anchov", "sardine", "haddock", "mackerel"): ("魚類",),
    ("wine", "raisin", "sulphite", "sulfite"): ("亞硫酸鹽類",),
}
# 椰奶、杏仁奶等不是牛奶；為了保守，仍會因為 almond 被標成堅果類。
NOT_DAIRY = ("coconut milk", "almond milk", "soya milk", "oat milk", "peanut butter", "coconut cream")

# fmt: off
UNITS = {
    "cup": "杯", "cups": "杯", "tbsp": "大匙", "tbs": "大匙", "tablespoon": "大匙", "tablespoons": "大匙",
    "tsp": "小匙", "teaspoon": "小匙", "teaspoons": "小匙", "g": "公克", "kg": "公斤", "ml": "毫升", "l": "公升",
    "clove": "瓣", "cloves": "瓣", "lb": "磅", "lbs": "磅", "oz": "盎司", "pinch": "少許", "slice": "片",
    "slices": "片",
}
# fmt: on
FRACTIONS = {"½": "1/2", "¼": "1/4", "¾": "3/4", "⅓": "1/3", "⅔": "2/3"}
NUMBER = re.compile(r"^\s*(\d+\s+\d+/\d+|\d+/\d+|\d+(?:\.\d+)?)\s*(.*)$")

# 由步驟文字推測廚具（只會產生固定 8 項）。順序有意義：先比對較明確的字。
# 用整個字比對（\b），避免 potato 被當成 pot。
TOOL_KEYWORDS = (
    (r"air[ -]?fryer", "氣炸鍋"),
    (r"microwave", "微波爐"),
    (r"oven|bake[sd]?|baking|roast\w*", "烤箱"),
    (r"steam\w*", "蒸籠"),
    (r"wok|stir[ -]?fr\w*", "炒鍋"),
    (r"frying pan|skillet|pan", "平底鍋"),
    (r"saucepan|pot|boil\w*", "湯鍋"),
)
# 英文的油炸作法（不含 stir fry）；命中時加上 health_rules 的「料理方式:炸」標籤，少油少鹽才不會放行。
FRIED = re.compile(r"\b(?:deep|shallow)[- ]?fr(?:y|ied|ying)\b|\bfor (?:deep )?frying\b", re.I)
AREAS = {
    "Japanese": "日式",
    "Italian": "義式",
    "Chinese": "台式",
    "Korean": "韓式",
    "Thai": "東南亞",
    "Vietnamese": "東南亞",
    "Malaysian": "東南亞",
    "Filipino": "東南亞",
    "Indonesian": "東南亞",
}


def parse_measure(text):
    """'1 1/2 cups' → (1.5,'杯')；沒有數字 → (1,'適量')；有數字但單位不認得 → (數字,'份')。"""
    text = (text or "").strip()
    for k, v in FRACTIONS.items():
        text = text.replace(k, v)
    m = NUMBER.match(text)
    if not m:
        return 1, "適量"
    try:
        qty = float(sum(Fraction(p) for p in m.group(1).split()))
    except (ValueError, ZeroDivisionError):
        return 1, "適量"
    if qty <= 0:
        return 1, "適量"
    word = (m.group(2).split() or [""])[0].strip(".,()").lower()
    return round(qty, 3), UNITS.get(word, "份")


def zh_name(en):
    return EN_TO_ZH.get(en.strip().lower(), en.strip()[:80])


def allergens(en_names):
    found = []
    for n in en_names:
        low = n.lower()
        for keys, tags in ALLERGEN_KEYWORDS.items():
            if any(k in low for k in keys):
                if tags[0] == "牛奶羊奶" and any(x in low for x in NOT_DAIRY):
                    continue
                found += [t for t in tags if t not in found]
    return found


def guess_tools(instructions):
    low = instructions.lower()
    out = []
    for pattern, tool in TOOL_KEYWORDS:
        if re.search(r"\b(?:" + pattern + r")\b", low) and tool not in out and tool in KITCHENWARE:
            out.append(tool)
    return out


def split_steps(instructions):
    """依換行切步驟，去掉 'STEP 1' 這類標題；最多 50 步、每步 2000 字（與 Candidate 限制相同）。"""
    steps = []
    for line in re.split(r"[\r\n]+", instructions or ""):
        line = re.sub(r"^\s*(step\s*\d+[:.]?|\d+[.)])\s*", "", line, flags=re.I).strip()
        if line and not re.fullmatch(r"step\s*\d*", line, flags=re.I):
            steps.append(line[:2000])
    return steps[:50]


def meal_to_row(meal):
    """TheMealDB 一筆 meal → recipe_catalog 格式。資料不足時回 None。"""
    en = []
    ingredients = []
    for n in range(1, 21):
        name = (meal.get(f"strIngredient{n}") or "").strip()
        if not name:
            continue
        qty, unit = parse_measure(meal.get(f"strMeasure{n}"))
        en.append(name)
        ingredients.append({"name": zh_name(name), "quantity": qty, "unit": unit})
    steps = split_steps(meal.get("strInstructions"))
    fried = any(
        FRIED.search(t)
        for t in [meal.get("strInstructions") or "", *(meal.get(f"strMeasure{n}") or "" for n in range(1, 21))]
    )
    title = (meal.get("strMeal") or "").strip()[:200]
    if not ingredients or not steps or not title or not meal.get("idMeal"):
        return None
    # TheMealDB 沒有難度與時間：難度用步驟數粗估，時間不編造（None）。
    difficulty = "easy" if len(steps) <= 4 else "medium" if len(steps) <= 8 else "hard"
    return {
        "title": title,
        "difficulty": difficulty,
        "minutes": None,
        "servings": 2,
        "ingredients": ingredients,
        "steps": steps,
        "required_kitchenware": guess_tools(meal.get("strInstructions") or ""),
        "tags": ["過敏原:" + a for a in allergens(en + [title])] + (["料理方式:炸"] if fried else []),
        "cuisine_tag": AREAS.get(meal.get("strArea") or "", "西式"),
        "source": SOURCE,
        "source_url": f"https://www.themealdb.com/meal/{meal['idMeal']}",
        "note": NOTE,
        "needs_translation": True,
    }


class MealDbRecipeSource:
    def __init__(self, api_key="1", timeout=4.0, max_ingredients=3, max_meals=6, fetch_json=None):
        self.base = f"https://www.themealdb.com/api/json/v1/{quote(api_key, safe='')}"
        self.timeout = timeout
        self.max_ingredients = max_ingredients
        self.max_meals = max_meals
        self.fetch_json = fetch_json or self._fetch

    def _fetch(self, path):
        req = Request(self.base + path, headers={"Accept": "application/json", "User-Agent": "FreshChef/1.0"})
        # 與 llm_client 相同：不走環境代理、不跟隨轉址；超過上限直接丟錯（search 會回空清單）。
        with build_opener(ProxyHandler({}), NoRedirect()).open(req, timeout=self.timeout) as r:
            raw = r.read(MAX_RESPONSE + 1)
        if len(raw) > MAX_RESPONSE:
            raise ValueError("TheMealDB 回應過大")
        return json.loads(raw)

    def _meals(self, path):
        data = self.fetch_json(path)
        meals = data.get("meals") if isinstance(data, dict) else None
        return meals if isinstance(meals, list) else []  # 沒結果時 TheMealDB 回 null 或字串

    def search(self, ingredient_names):
        try:
            return self._search(ingredient_names)
        except Exception as e:  # 外部服務出任何錯都不影響推薦
            log.warning("TheMealDB 查詢失敗：%s", type(e).__name__)
            return []

    def search_names(self, words):
        """POST /recipes/chat 用：search.php?s=菜名（網址編碼），回傳的已是完整食譜，不必再 lookup。"""
        try:
            rows = []
            for w in words[:3]:
                for meal in self._meals("/search.php?s=" + quote(w, safe=""))[: self.max_meals]:
                    row = meal_to_row(meal) if isinstance(meal, dict) else None
                    if row and row["source_url"] not in {r["source_url"] for r in rows}:
                        rows.append(row)
                if len(rows) >= self.max_meals:
                    break
            return rows[: self.max_meals]
        except Exception as e:  # 外部服務出任何錯都不影響推薦
            log.warning("TheMealDB 查詢失敗：%s", type(e).__name__)
            return []

    def _search(self, ingredient_names):
        terms = []
        for name in ingredient_names:  # 已依效期排序：快到期的先查
            for key in (name, canonical(name)):
                for t in ZH_TO_MEALDB.get(key, ()) or ZH_TO_MEALDB.get(norm(key), ()):
                    if t not in terms:
                        terms.append(t)
            if len(terms) >= self.max_ingredients:
                break
        terms = terms[: self.max_ingredients]
        if not terms:
            return []
        ids = []
        pool = ThreadPoolExecutor(max_workers=6)
        try:
            # 每個食材平均分配名額，避免第一個食材把名額用完。
            per = max(1, self.max_meals // len(terms))
            for meals in pool.map(lambda t: self._meals("/filter.php?i=" + quote(t)), terms, timeout=self.timeout * 2):
                for m in meals[:per]:
                    if isinstance(m, dict) and m.get("idMeal") and m["idMeal"] not in ids:
                        ids.append(m["idMeal"])
            ids = ids[: self.max_meals]
            futures = [pool.submit(self._meals, "/lookup.php?i=" + quote(str(i))) for i in ids]
            done, _ = wait(futures, timeout=self.timeout * 2)
        finally:
            pool.shutdown(wait=False, cancel_futures=True)  # 不等逾時的請求，直接回傳已完成的部分
        rows = []
        for f in futures:
            if f in done and f.exception() is None:
                for meal in f.result()[:1]:
                    row = meal_to_row(meal) if isinstance(meal, dict) else None
                    if row:
                        rows.append(row)
        return rows


def get_recipe_source() -> RecipeSource | None:
    """依 .env 建立外部食譜來源；MEALDB_ENABLED 不是 1 時回 None（只用資料庫）。"""
    if os.getenv("MEALDB_ENABLED") != "1":
        return None
    key = os.getenv("MEALDB_API_KEY", "1").strip() or "1"
    try:
        timeout = float(os.getenv("MEALDB_TIMEOUT_SECONDS", "4"))
    except ValueError:
        timeout = 4.0
    return MealDbRecipeSource(api_key=key, timeout=min(max(timeout, 1.0), 15.0))
