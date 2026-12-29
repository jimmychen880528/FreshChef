# -*- coding: utf-8 -*-
"""FreshChef：從食譜 JSON 產生 PostgreSQL 匯入檔 data.sql（可重跑）

用法：  python build_sql.py
會讀取：
  ../opendata/freshchef_recipes_100.json （客委會 32 道 + TheMealDB 68 道）
  ../original/<食材>/freshchef_tw_*.json  （原創台式食譜，每種食材一個子資料夾）
  ../gov/<來源>/freshchef_gov_*.json      （政府機關教材，每個來源一個子資料夾）
輸出：  ./data.sql （約 8 MB，不進 git；不會改動來源 JSON）
之後：  psql -d freshchef -f schema.sql && psql -d freshchef -f data.sql
"""
import glob, json, os, re, sqlite3, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import w2_rules

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

# ---------- 來源（依編號前綴判斷）----------
SOURCES = {
    "hakka": dict(name="客家委員會客家創意菜色及經典菜餚食譜", license="政府資料開放授權條款 (OGDL)",
                  license_url="https://data.gov.tw/license", url="https://data.gov.tw/dataset/147690",
                  attribution="客家委員會 2022 客家委員會客家創意菜色及經典菜餚食譜。此開放資料依政府資料開放授權條款 (Open Government Data License) 進行公眾釋出，使用者於遵守本條款各項規定之前提下，得利用之。政府資料開放授權條款：https://data.gov.tw/license"),
    "mealdb": dict(name="TheMealDB", license="TheMealDB API 條款（免費方案限開發與個人專案）",
                   license_url="https://www.themealdb.com/api.php", url="https://www.themealdb.com",
                   attribution="食譜資料來源：TheMealDB（https://www.themealdb.com），中文為 Claude 翻譯，未經人工校對。"),
    "gov": dict(name="政府機關出版的食譜教材（單一官方來源）", license="各出版機關所有；份量與做法依原書，文字由 Claude 改寫", license_url="", url="",
                attribution="食材份量依政府機關（農業部所屬改良場、衛福部等）和公立醫院營養部門出版的食譜教材，步驟文字由 Claude 改寫，未經實際試做。出處見 reference_pages。"),
    "tw": dict(name="Claude 原創撰寫", license="原創（供課堂專題使用）", license_url="", url="",
               attribution="食譜文字由 Claude 參考台灣家常做法原創撰寫，未經實際試做。圖片各自授權，見 images 表。"),
}

def source_key(rid):
    return "hakka" if rid.startswith("hakka") else "mealdb" if rid.startswith("mealdb") else "gov" if rid.startswith("gov-") else "tw"

# ---------- 食材正規化 ----------
# 標準名稱: (英文名, 是否調味料/常備品, [別名...])
CANON = {
    "竹筍": ("bamboo shoot", 0, ["綠竹筍", "帶殼綠竹筍", "熟綠竹筍", "桂竹筍", "熟桂竹筍", "麻竹筍", "筍片", "筍子"]),
    "筍乾": ("dried bamboo shoot", 0, ["筍干", "筍絲乾"]),
    "美乃滋": ("mayonnaise", 1, ["沙拉醬"]),
    "毛豆": ("edamame", 0, ["帶殼毛豆", "毛豆仁", "冷凍毛豆", "冷凍毛豆仁"]),
    "八角": ("star anise", 1, []),
    "高麗菜": ("cabbage", 0, ["高麗菜葉", "甘藍", "捲心菜", "高麗菜乾"]),
    "空心菜": ("water spinach", 0, ["空菜", "蕹菜", "空心菜梗"]),
    "地瓜葉": ("sweet potato leaves", 0, ["番薯葉"]),
    "青江菜": ("bok choy", 0, ["湯匙菜"]),
    "小白菜": ("pak choi", 0, []),
    "大白菜": ("napa cabbage", 0, ["白菜", "荷葉白菜"]),
    "菠菜": ("spinach", 0, ["菠薐菜"]),
    "絲瓜": ("luffa", 0, []),
    "茄子": ("eggplant", 0, []),
    "番茄": ("tomato", 0, ["牛番茄", "牛蕃茄", "蕃茄", "小番茄", "羅馬番茄", "聖女番茄"]),
    "雞蛋": ("egg", 0, ["蛋", "全蛋", "蛋白", "蛋黃"]),
    "豆腐": ("tofu", 0, ["嫩豆腐", "板豆腐", "雞蛋豆腐", "傳統豆腐"]),
    "豬肉": ("pork", 0, ["豬肉絲", "肉絲", "豬肉片", "肉片", "豬梅花肉排", "豬腰內肉", "豬肉絲或五花肉絲", "梅花肉", "豬里肌", "梅花肉片"]),
    "豬絞肉": ("ground pork", 0, ["絞肉", "五花肉或豬絞肉"]),
    "五花肉": ("pork belly", 0, ["三層肉", "五花", "豬五花", "帶皮五花肉"]),
    "排骨": ("pork ribs", 0, ["豬排骨", "豬排"]),
    "雞肉": ("chicken", 0, ["雞胸肉", "雞腿肉", "仿土雞腿", "土雞塊", "雞腿"]),
    "牛肉": ("beef", 0, ["牛肉片", "沙朗牛排", "牛絞肉", "火鍋牛肉片", "牛肉絲"]),
    "蝦仁": ("shrimp", 0, ["蝦子", "草蝦", "生草蝦", "生大蝦", "蝦"]),
    "蛤蜊": ("clam", 0, ["蛤蠣"]),
    "紅蘿蔔": ("carrot", 0, ["紅蘿蔔絲", "紅蘿蔔片", "胡蘿蔔"]),
    "白蘿蔔": ("daikon", 0, ["菜頭"]),
    "洋蔥": ("onion", 0, ["紫洋蔥", "紅洋蔥"]),
    "馬鈴薯": ("potato", 0, ["洋芋"]),
    "地瓜": ("sweet potato", 0, ["番薯"]),
    "南瓜": ("pumpkin", 0, ["南瓜片", "奶油南瓜"]),
    "小黃瓜": ("cucumber", 0, ["胡瓜"]),
    "青花菜": ("broccoli", 0, ["青花椰菜", "綠花椰", "花椰菜"]),
    "香菇": ("shiitake", 0, ["乾香菇", "鮮香菇", "香菇絲", "鮮香菇絲"]),
    "豆芽菜": ("bean sprouts", 0, ["綠豆芽"]),
    "四季豆": ("green beans", 0, ["菜豆"]),
    "韭菜": ("chinese chives", 0, []),
    "芹菜": ("celery", 0, ["西洋芹", "芹菜末"]),
    "九層塔": ("thai basil", 1, []),
    "蔥": ("scallion", 1, ["青蔥", "蔥花", "蔥段", "細香蔥"]),
    "薑": ("ginger", 1, ["老薑", "嫩薑", "薑片", "薑絲", "薑末", "薑汁"]),
    "蒜頭": ("garlic", 1, ["大蒜", "蒜末", "蒜片", "蒜蓉", "蒜泥", "蒜頭末", "蒜"]),
    "辣椒": ("chili", 1, ["紅辣椒", "辣椒絲", "辣椒末", "辣椒碎", "朝天椒", "青辣椒"]),
    "紅蔥頭": ("shallot", 1, ["紅蔥頭片"]),
    "香菜": ("coriander", 1, ["香菜葉"]),
    "蝦米": ("dried shrimp", 1, []),
    "鹽": ("salt", 1, ["鹽巴", "粗鹽"]),
    "糖": ("sugar", 1, ["砂糖", "細砂糖", "二砂", "二砂糖", "冰糖", "黑糖", "金黃細砂糖"]),
    "醬油": ("soy sauce", 1, ["老抽"]),
    "醬油膏": ("thick soy sauce", 1, []),
    "蠔油": ("oyster sauce", 1, ["素蠔油"]),
    "米酒": ("rice wine", 1, ["料理米酒", "酒"]),
    "香油": ("sesame oil", 1, []),
    "黑麻油": ("black sesame oil", 1, ["麻油"]),
    "食用油": ("cooking oil", 1, ["沙拉油", "植物油", "花生油", "葵花油", "油", "芥花油", "耐高溫食用油", "橄欖油", "豬油", "豬油或沙拉油"]),
    "胡椒粉": ("pepper", 1, ["白胡椒粉", "白胡椒", "胡椒"]),
    "黑胡椒": ("black pepper", 1, ["黑胡椒粉"]),
    "太白粉": ("potato starch", 1, ["太白粉水"]),
    "醋": ("vinegar", 1, ["白醋", "米醋", "工研醋", "糯米醋"]),
    "烏醋": ("black vinegar", 1, []),
    "水": ("water", 1, ["清水", "冷開水", "溫水", "溫開水", "滾水", "冰開水"]),
    "高湯": ("stock", 1, ["雞高湯", "水或高湯", "水或雞高湯", "蔬菜高湯", "牛高湯", "無鹽牛高湯"]),
    "沙茶醬": ("sacha sauce", 1, []),
    "魚露": ("fish sauce", 1, ["泰式魚露"]),
    "麵粉": ("flour", 1, ["中筋麵粉", "低筋麵粉"]),
    "地瓜粉": ("sweet potato starch", 1, []),
    "味醂": ("mirin", 1, []),
    "雞粉": ("chicken powder", 1, ["高鮮", "味精", "雞湯塊"]),
    "番茄醬": ("ketchup", 1, []),
    "豆瓣醬": ("doubanjiang", 1, ["辣豆瓣醬"]),
    "五香粉": ("five-spice powder", 1, []),
    "芝麻": ("sesame seeds", 1, ["白芝麻", "白芝麻或黑芝麻"]),
    "油蔥酥": ("fried shallots", 1, ["紅蔥酥"]),
    "辣椒醬": ("chili sauce", 1, ["辣醬"]),
    "咖哩粉": ("curry powder", 1, []),
    "豆腐乳": ("fermented tofu", 1, ["腐乳", "豆腐乳湯汁"]),
    "豆豉": ("fermented black beans", 1, ["乾豆豉"]),
    "蝦醬": ("shrimp paste", 1, []),
    "芝麻醬": ("sesame paste", 1, []),
    "破布子": ("cordia seeds (pickled)", 1, ["破布子醬汁"]),
    "小魚乾": ("dried anchovies", 1, ["丁香魚乾"]),
    "豆干": ("dried tofu", 0, ["豆乾"]),
    "皮蛋": ("century egg", 0, []),
    "鹹鴨蛋": ("salted duck egg", 0, ["鹹蛋"]),
    "白飯": ("cooked rice", 0, []),
    "白米": ("rice", 0, ["茉莉香米", "壽司米", "糙米"]),
}
ALIAS = {}
for canon, (_, _, aliases) in CANON.items():
    ALIAS[canon] = canon
    for a in aliases:
        ALIAS[a] = canon

def canonical(raw):
    base = re.sub(r"（.*?）|\(.*?\)", "", raw).strip()
    return ALIAS.get(base, base)


def q(v):
    if v is None:
        return "NULL"
    if isinstance(v, bool):
        return "TRUE" if v else "FALSE"
    if isinstance(v, int):
        return str(v)
    return "'" + str(v).replace("'", "''") + "'"

def ins(table, cols, vals):
    return f"INSERT INTO {table} ({', '.join(cols)}) VALUES ({', '.join(q(v) for v in vals)});"

def rel_path(path):
    """相對路徑一律用 /，Windows 和 macOS 產生的 data.sql 才會相同。"""
    return os.path.relpath(path, ROOT).replace(os.sep, "/")

def load_files():
    files = [os.path.join(ROOT, "opendata", "freshchef_recipes_100.json")]
    files += sorted(glob.glob(os.path.join(ROOT, "original", "*", "freshchef_tw_*.json")), key=rel_path)
    files += sorted(glob.glob(os.path.join(ROOT, "gov", "*", "freshchef_gov_*.json")), key=rel_path)
    return files

def main():
    out = ["-- 由 build_sql.py 產生，請勿手動修改；先跑 schema.sql 再跑這個檔", "BEGIN;"]
    for k, s in SOURCES.items():
        out.append(ins("sources", ["source_key", "name", "license", "license_url", "url", "attribution"],
                       [k, s["name"], s["license"], s["license_url"], s["url"], s["attribution"]]))
    ing_id, rows = {}, []
    def get_ing(name, en=None, pantry=False):
        if name not in ing_id:
            ing_id[name] = len(ing_id) + 1
            rows.append((ing_id[name], name, en, pantry))
        return ing_id[name]
    for c, (en, pantry, _) in CANON.items():
        get_ing(c, en, bool(pantry))

    recipe_sql, seen, count, files, w2rec = [], set(), 0, [], []
    for path in load_files():
        rel = rel_path(path)
        n_file = 0
        for r in json.load(open(path, encoding="utf-8")):
            if r["id"] in seen:
                print("重複編號，略過：", r["id"], rel); continue
            seen.add(r["id"]); n_file += 1
            sk = source_key(r["id"])
            main_ing = r.get("main_ingredient") or (canonical(r["ingredients"][0]["name"]) if sk == "tw" else None)
            recipe_sql.append(ins("recipes",
                ["id", "name_zh", "name_original", "cuisine", "category", "description", "main_ingredient", "source_key",
                 "source_text", "source_url", "original_source_url", "is_original", "translated", "steps_from_summary",
                 "test_cooked", "notes", "data_file"],
                [r["id"], r["name_zh"], r["name_original"], r["cuisine"], r["category"], r["description"], main_ing, sk,
                 r["source"], r["source_url"], r["original_source_url"], sk == "tw", bool(r["translated"]),
                 bool(r["steps_from_summary"]), bool(r.get("test_cooked", False)), r["notes"], rel]))
            for n, s in enumerate(r["steps"], 1):
                recipe_sql.append(ins("recipe_steps", ["recipe_id", "step_no", "text"], [r["id"], n, s]))
            for n, i in enumerate(r["ingredients"], 1):
                recipe_sql.append(ins("recipe_ingredients",
                    ["recipe_id", "position", "ingredient_id", "raw_name", "amount", "raw_name_original", "amount_original"],
                    [r["id"], n, get_ing(canonical(i["name"])), i["name"], i["amount"], i.get("name_original"), i.get("amount_original")]))
            if r.get("image_url"):
                if sk == "mealdb":
                    img = [r["image_url"], "TheMealDB", "TheMealDB API 條款", "https://www.themealdb.com/api.php", None, "TheMealDB"]
                else:
                    img = [r["image_url"], r.get("image_author"), r.get("image_license"), r.get("image_license_url"),
                           r.get("image_file_page"), r.get("image_match")]
                recipe_sql.append(ins("images", ["recipe_id", "url", "author", "license", "license_url", "file_page", "match_level"], [r["id"]] + img))
            for p in r.get("reference_pages", []):
                recipe_sql.append(ins("reference_pages", ["recipe_id", "title", "url"], [r["id"], p["title"], p["url"]]))
            w2rec.append((r, [(canonical(i["name"]), bool(CANON.get(canonical(i["name"]), (None, False))[1]), re.sub(r"（.*?）|\(.*?\)", "", i["name"]).strip()) for i in r["ingredients"]]))
            count += 1
        files.append(f"{rel}: {n_file}")

    for i, name, en, pantry in rows:
        out.append(ins("ingredients", ["id", "name", "name_en", "is_pantry"], [i, name, en, pantry]))
    for a, c in ALIAS.items():
        out.append(ins("ingredient_aliases", ["alias", "ingredient_id"], [a, ing_id[c]]))
    out += recipe_sql
    # ---------- W2：200 樣主檔、菜系、廚具、重複 ----------
    for n in w2_rules.LIST200:
        out.append(ins("master_ingredients", ["name", "category"], [n, w2_rules.CAT[n]]))
    for name, (_, pantry, _) in CANON.items():
        m = name if name in w2_rules.LIST200 else w2_rules.MAP.get(name)
        if m and not pantry and name not in w2_rules.EXCL:
            out.append(ins("ingredient_master", ["ingredient_id", "master_name"], [ing_id[name], m]))
    for name in list(ing_id):
        if name in CANON: continue
        m = name if name in w2_rules.LIST200 else w2_rules.MAP.get(name)
        if m and name not in w2_rules.EXCL:
            out.append(ins("ingredient_master", ["ingredient_id", "master_name"], [ing_id[name], m]))
    PRI = {"tw": 0, "hakka": 1, "gov": 2, "mealdb": 3}  # 兩個來源核對過、有圖的 tw 優先
    keyed = {}
    w2rows = []
    for r, np in w2rec:
        r["_np"] = np
        st, inn, vague, staple, outl = w2_rules.classify(np)
        cw = r.get("cookware") or w2_rules.infer_cookware(r["steps"])
        cu = r.get("cuisine_w2") or w2_rules.CUISINE.get(r["cuisine"])
        w2rows.append([r, st, inn, vague, staple, outl, cw, cu])
        if st in ("符合", "改名後符合"):
            keyed.setdefault((r["name_zh"], tuple(inn + vague)), []).append(r["id"])
    dup = {}
    for k, ids in keyed.items():
        if len(ids) > 1:
            keep = sorted(ids, key=lambda i: PRI[source_key(i)])[0]
            for i in ids:
                if i != keep: dup[i] = keep
    for r, st, inn, vague, staple, outl, cw, cu in w2rows:
        note = []
        if r["cuisine"] == "中式" and not r.get("cuisine_w2"): note.append("原標中式，W2 沒有中式，暫歸台式")
        if not r.get("cookware"): note.append("廚具依步驟文字判斷")
        if staple: note.append("用到主食（" + "、".join(staple) + "），主檔沒有主食類")
        for m in inn:
            out.append(ins("recipe_master_items", ["recipe_id", "master_name", "role"], [r["id"], m, "主要"]))
        for m in w2_rules.aromatics(r["_np"], inn):
            out.append(ins("recipe_master_items", ["recipe_id", "master_name", "role"], [r["id"], m, "辛香料"]))
        out.append(ins("recipe_w2", ["recipe_id", "cuisine_w2", "cookware", "w2_status", "master_items", "rename_items", "not_in_master", "duplicate_of", "note"],
                       [r["id"], cu, "{" + ",".join(cw) + "}", st, "、".join(inn), "、".join(vague), "、".join(outl), dup.get(r["id"]), "；".join(note)]))
    out.append("SELECT setval('ingredients_id_seq', (SELECT MAX(id) FROM ingredients));")
    out.append("COMMIT;")
    open(os.path.join(HERE, "data.sql"), "w", encoding="utf-8", newline="\n").write("\n".join(out) + "\n")
    print(f"完成：{count} 道食譜、{len(rows)} 種食材 → data.sql")
    for f in files:
        print("  ", f)

if __name__ == "__main__":
    main()
