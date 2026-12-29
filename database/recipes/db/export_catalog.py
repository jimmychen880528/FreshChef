"""把食譜資料庫（freshchef PostgreSQL）轉成 App 的 recipe_catalog 格式。

App（組上 repo main 的 backend）推薦與「食譜資料庫」頁讀的是 recipe_catalog 這張表，
不是這個資料夾的 recipes 表。這支程式把 W2 可用的食譜（v_w2_recipes）轉成
recipe_catalog 每一欄要的樣子，寫成 JSON。匯入 App 用專案根目錄的 scripts/import_official_recipes.py。

注意：正式檔 data/recipes/official_recipes.json 有 8 道人工改過菜系（燉飯、披薩等改標義式），
這裡重新匯出的不含那些修正，不要直接覆蓋，先比對差異。

用法（需要先照 README 產生 data.sql，並匯入 schema.sql、data.sql 到本機 PostgreSQL）：
  python3 db/export_catalog.py                       # 預設讀 freshchef 資料庫
  python3 db/export_catalog.py --db freshchef_recipes --out db/export/freshchef_catalog.json

轉換規則：
- 食材名稱：標準化名稱就是主檔名稱時用主檔寫法（薑絲→薑）；其他保留原名，再套固定清單 v2 的 NAME_FIXES（番茄→牛番茄）。
  雞肉→雞胸肉、豬肉丁→豬後腿肉這種會改掉原意的對應不換，App 的同義詞表會把雞肉和雞胸肉當同一種。換名後重複的，第二個保留原名。
- 份量：「300公克」拆成數量 300、單位「公克」；「少許」「適量」或拆不出數字的，記成 1「適量」（App 只顯示「適量」）。
  括號裡的說明（例：原書寫鮮香菇）放進 source_text，不放進單位。
- 份數：notes 寫「N人份」就用 N；沒寫的，如果同一本書寫了份數的都一樣就用那個數，否則用 2（和 App 的維基教科書食譜一樣）。
- 難度：步驟 4 步以內 easy、8 步以內 medium、其他 hard（和 App 的 TheMealDB 規則一樣）；時間不編造（null）。
- 過敏原標記：依食材名稱關鍵字標 11 類，只是輔助；App 推薦時還會用食材名稱再比對一次。不是完整過敏原資料。
"""
import argparse, json, os, re, subprocess, sys
from fractions import Fraction

HERE = os.path.dirname(os.path.abspath(__file__))
SOURCE = "freshchef_db"
NAME_FIXES = {"番茄": "牛番茄", "大番茄": "牛番茄", "蕃茄": "牛番茄", "胡蘿蔔": "紅蘿蔔"}
CUISINES = ("台式", "義式", "日式", "西式", "韓式", "東南亞")
KITCHENWARE = ("炒鍋", "平底鍋", "湯鍋", "電鍋", "烤箱", "氣炸鍋", "微波爐", "蒸籠")
TO_TASTE = "適量"

# 11 類過敏原（App 的 master_lists.ALLERGEN_CATEGORIES）→ 食材名稱含這些字就標。保守寫法，寧可多標。
ALLERGEN_WORDS = {
    "甲殼類": ("蝦", "蟹", "龍蝦"),
    "芒果": ("芒果",),
    "花生": ("花生",),
    "牛奶羊奶": ("牛奶", "鮮奶", "鮮乳", "奶油", "起司", "乳酪", "奶粉", "羊奶", "優格", "優酪乳", "奶水", "煉乳"),
    "蛋": ("蛋",),
    "堅果類": ("核桃", "杏仁", "腰果", "開心果", "松子", "榛果", "胡桃", "夏威夷豆", "堅果"),
    "芝麻": ("芝麻", "麻油", "香油", "胡麻"),
    "含麩質穀物": ("麵", "餃子皮", "餛飩皮", "春捲皮", "吐司", "麵包", "饅頭", "醬油", "烏醋", "大麥", "燕麥", "麩", "油條"),
    "大豆": ("黃豆", "豆腐", "豆干", "豆皮", "豆包", "豆漿", "豆輪", "百頁", "醬油", "味噌", "豆瓣", "豆豉", "毛豆", "素肉", "素火腿", "腐竹"),
    "魚類": ("魚",),
    "亞硫酸鹽類": ("金針乾", "乾金針", "葡萄乾"),
}
# 含「魚」但不是魚的寫法，避免誤標（例：魚露還是魚，所以不放）。
NOT_FISH = ("魷魚", "章魚", "墨魚", "素魚", "魚香", "鮑魚菇", "素魷魚", "素魚翅")

CN_NUM = {"半": Fraction(1, 2), "一": 1, "兩": 2, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9, "十": 10}
UNICODE_FRAC = {"½": " 1/2", "⅓": " 1/3", "⅔": " 2/3", "¼": " 1/4", "¾": " 3/4"}
NUM = re.compile(r"^\s*(?:(\d+)\s*(?:又|\s)\s*)?(\d+)\s*/\s*(\d+)|^\s*(\d+(?:\.\d+)?)")


def psql(db, sql):
    out = subprocess.run(["sudo", "-u", "postgres", "psql", "-d", db, "-AtX", "-F", "\x1f", "-R", "\x1e", "-c", sql],
                         check=True, capture_output=True, text=True).stdout
    out = out.rstrip("\n")
    return [row.split("\x1f") for row in out.split("\x1e") if row]


def parse_amount(text):
    """回傳 (數量, 單位, 括號說明)。拆不出數字就回 (1, '適量', 原文)。"""
    raw = (text or "").strip()
    for k, v in UNICODE_FRAC.items():
        raw = raw.replace(k, v)
    notes = re.findall(r"[（(]([^）)]*)[）)]", raw)
    core = re.sub(r"[（(][^）)]*[）)]", "", raw).strip()
    core = re.split(r"[，,、；;]", core)[0].strip()
    # 範圍（2~3片）取前面的數字；說明留在原文。
    core = re.sub(r"^(\d+(?:\.\d+)?)\s*(?:[~～－-]|到|至)\s*\d+(?:\.\d+)?", r"\1", core)
    # 「1茶匙＋1/2茶匙」單位相同就相加。
    if re.search(r"[＋+]", core):
        parts = [parse_amount(x) for x in re.split(r"[＋+]", core)]
        if len({u for _, u, _ in parts}) == 1 and parts[0][1] != TO_TASTE:
            total = round(sum(float(q) for q, _, _ in parts), 3)
            return (int(total) if total == int(total) else total), parts[0][1], raw
        core = re.split(r"[＋+]", core)[0]
    m = NUM.match(core)
    qty = None
    if m:
        whole, num, den, dec = m.groups()
        qty = Fraction(dec) if dec else Fraction(int(whole or 0)) + Fraction(int(num), int(den) or 1)
        rest = core[m.end():].strip()
    elif core[:1] in CN_NUM:
        qty = Fraction(CN_NUM[core[0]]); rest = core[1:].strip()
    if qty is None or qty <= 0:
        return 1, TO_TASTE, raw
    unit = re.split(r"\s", rest)[0] if rest else ""
    unit = unit.strip("＋+~～-").strip()
    if not unit:
        unit = "份"
    if len(unit) > 30:
        return 1, TO_TASTE, raw
    q = round(float(qty), 3)
    if q <= 0:
        return 1, TO_TASTE, raw
    q = int(q) if q == int(q) else q
    extra = "；".join(n for n in notes if n)
    if rest and rest != unit:
        extra = (extra + "；" if extra else "") + raw
    return q, unit, extra


def allergens(names, title):
    found = []
    for cat, words in ALLERGEN_WORDS.items():
        for n in names:
            if cat == "魚類":
                for x in NOT_FISH:
                    n = n.replace(x, "")
            if any(w in n for w in words):
                found.append(cat); break
    return found


def stated_servings(notes):
    m = re.search(r"([0-9]+|[一二兩三四五六七八九十])\s*人份", notes or "")
    if not m:
        return None
    v = m.group(1)
    return int(v) if v.isdigit() else int(CN_NUM.get(v, 2))


def book_of(rid):
    return re.sub(r"-[0-9]+$", "", rid)


def build(db):
    recipes = psql(db, """
      SELECT r.id, r.name_zh, w.cuisine_w2, array_to_string(w.cookware, ','), coalesce(r.source_url,''),
             coalesce(s.name,''), coalesce(s.license,''), coalesce(r.notes,''), coalesce(r.description,''),
             coalesce(w.master_items,'')
      FROM v_w2_recipes v JOIN recipes r ON r.id=v.id JOIN recipe_w2 w ON w.recipe_id=r.id
      JOIN sources s ON s.source_key=r.source_key ORDER BY r.id""")
    ings = {}
    for rid, pos, raw, amount, master, std in psql(db, """
      SELECT ri.recipe_id, ri.position, coalesce(ri.raw_name, i.name), coalesce(ri.amount,''), coalesce(im.master_name,''), i.name
      FROM recipe_ingredients ri JOIN ingredients i ON i.id=ri.ingredient_id
      LEFT JOIN ingredient_master im ON im.ingredient_id=ri.ingredient_id
      JOIN recipe_w2 w ON w.recipe_id=ri.recipe_id ORDER BY ri.recipe_id, ri.position"""):
        # 只有標準化名稱就是主檔名稱時才換成主檔寫法（薑絲→薑）；雞肉→雞胸肉這種會改掉原意的對應不換。
        ings.setdefault(rid, []).append((raw, amount, master if master == std else ''))
    steps = {}
    for rid, no, text in psql(db, "SELECT recipe_id, step_no, text FROM recipe_steps ORDER BY recipe_id, step_no"):
        steps.setdefault(rid, []).append(text)

    # 同一本書（id 去掉最後的流水號）有寫份數的都一樣時，沒寫的也用那個份數；不一致或都沒寫就用 2。
    book = {}
    for r in recipes:
        n = stated_servings(r[7])
        if n: book.setdefault(book_of(r[0]), set()).add(n)
    out, skipped = [], []
    for rid, title, cuisine, cookware, url, src_name, lic, notes, desc, masters in recipes:
        if cuisine not in CUISINES:
            skipped.append((rid, "菜系不在 6 項")); continue
        tools = [t for t in cookware.split(",") if t]
        if any(t not in KITCHENWARE for t in tools):
            skipped.append((rid, "廚具不在 8 項")); continue
        st = [s.strip()[:2000] for s in steps.get(rid, []) if s.strip()][:50]
        if not st or not ings.get(rid):
            skipped.append((rid, "缺食材或步驟")); continue
        items, seen, lines = [], set(), []
        for raw, amount, master in ings[rid][:100]:
            raw, master = raw.strip(), master.strip()
            name = master or NAME_FIXES.get(raw, raw)
            if name in seen:
                name = NAME_FIXES.get(raw, raw)
            if name in seen or not name:
                continue
            seen.add(name)
            q, unit, extra = parse_amount(amount)
            items.append({"name": name[:80], "quantity": q, "unit": unit})
            lines.append(f"{raw}：{amount or '（原文沒寫量）'}" + (f"（記為 {name}）" if name != raw else ""))
        names = [i["name"] for i in items] + [raw for raw, _, _ in ings[rid]]
        allergy = allergens(names, title)
        mains = [m for m in masters.split("、") if m]
        tags = [cuisine, *("主食材:" + m for m in mains), *("過敏原:" + a for a in allergy),
                *("鍋具:" + t for t in tools), "FreshChef 食譜資料庫"]
        difficulty = "easy" if len(st) <= 4 else "medium" if len(st) <= 8 else "hard"
        source_text = "\n".join([f"來源：{src_name}" if src_name else "來源：FreshChef 食譜資料庫",
                                 "原文食材與份量：", *lines, f"備註：{notes}" if notes else ""]).strip()
        out.append({
            "source": SOURCE, "external_id": rid, "source_url": (url or f"freshchef://{rid}")[:1000],
            "source_license": (lic or "見來源")[:200], "source_text": source_text,
            "title": title[:200], "cuisine_tag": cuisine, "tags": tags, "ingredients": items, "steps": st,
            "required_kitchenware": tools, "servings": stated_servings(notes) or (min(book[book_of(rid)]) if len(book.get(book_of(rid), ())) == 1 else 2), "minutes": None, "difficulty": difficulty,
        })
    return out, skipped


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default="freshchef")
    ap.add_argument("--out", default=os.path.join(HERE, "export", "freshchef_catalog.json"))
    a = ap.parse_args()
    rows, skipped = build(a.db)
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    with open(a.out, "w", encoding="utf-8") as f:
        json.dump({"source": SOURCE, "kitchenware_vocabulary": list(KITCHENWARE), "recipes": rows}, f, ensure_ascii=False, indent=1)
    print(f"寫出 {len(rows)} 道到 {os.path.relpath(a.out)}；略過 {len(skipped)} 道")
    for rid, why in skipped[:20]:
        print("  略過", rid, why)


if __name__ == "__main__":
    main()
