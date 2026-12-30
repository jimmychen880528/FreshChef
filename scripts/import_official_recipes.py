"""匯入官方食譜庫（data/recipes/official_recipes.json，共 1,723 道，預設只匯入食材都在主檔 200 樣內的）。

資料檔由 database/recipes/db/export_catalog.py 匯出，之後有 8 道人工改標義式；要更新時換掉那個檔（保留這些修正）、重跑即可。
大多照政府機關（農業部、衛福部、新北市衛生局等）的教材整理，另有客委會開放資料、TheMealDB 與 AI 撰寫的，畫面會依來源標示。
預設只檢查不寫入；確認後加 --apply 才會寫進 recipe_catalog。不會刪除或修改其他來源的食譜。
  uv run python scripts/import_official_recipes.py            # 檢查，列出和現有食譜重複的菜
  uv run python scripts/import_official_recipes.py --apply    # 寫入（重跑只更新，不會重複）
  加上 --all：連用到主檔以外食材（檸檬、起司、吐司…）的也匯入，那些食材會列在「還缺」

匯入時做的轉換（原文的食材與份量都保留在 source_text）：
- 食材名稱去掉「（可省略）」這類說明；切法與別名（蒜末、薑片）由 backend/synonyms.py 認得，不改名。
- 過敏原標記改用團隊規則重算（固定清單 v2 §3.2：醬油等調味料不標）。
- 份量明顯偏多的（原書註記，或每人份鹽超過 3 克）加上「份量待確認」標記，推薦時會提醒先少放。
- 和現有食譜同名、主要食材也相同的不匯入（蔥薑蒜等提味食材不列入比較）；人工認定同一道的（SAME_DISH）也不匯入。
"""

from __future__ import annotations
import argparse, json, re, sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backend.food_knowledge.domain.allergens import allergen_tags
from backend.food_knowledge.domain.food_names import names as master_names
from backend.food_knowledge.domain.reference_lists import ALLERGEN_TAG_PREFIX, recipe_problems
from backend.recipes.domain.rules import AROMATIC_KEYS, CHECK_AMOUNT_TAG, OFFICIAL_SOURCE, is_pantry, is_staple
from backend.food_knowledge.domain.synonyms import canonical, norm

FOLDER = ROOT / "data" / "recipes"
DEFAULT = FOLDER / "official_recipes.json"
EXISTING = (FOLDER / "recipe_library_w2.json", FOLDER / "wikibooks_curated.json")
# fmt: off
FIELDS = (
    "source", "external_id", "source_url", "source_license", "source_text", "title", "cuisine_tag", "tags",
    "ingredients", "steps", "required_kitchenware", "servings", "minutes", "difficulty",
)
# fmt: on
# fmt: off
UNITS = {
    "cc": "毫升", "c.c.": "毫升", "到1小匙": "小匙",
}
# fmt: on
SALT_NAMES = ("鹽", "食鹽", "海鹽", "粗鹽")
SALT_GRAMS = {"公克": 1, "克": 1, "g": 1, "茶匙": 5, "小匙": 5, "湯匙": 15, "大匙": 15}
MAX_SALT_PER_PERSON = 3
TOO_MUCH = re.compile("偏多|誤植|印錯")
# 菜名或食材寫法不同，程式比不出來，人工看過做法後認定是同一道的（2026-12-24）：編號 → 保留的那道。
SAME_DISH = {
    "gov-ntpchealth-013": "涼拌四季豆",  # 蒜鹽四季豆
    "gov-ntpccal-003": "燙綠花椰菜",  # 燙花椰菜
    "gov-ntpcfiber-172": "什錦時蔬燒豆腐",  # 時蔬燒豆腐
    "gov-ntpcbp-003": "香菇燴絲瓜",  # 香菇絲瓜
    "tw-bamboo-shoot-04": "桂竹筍炒肉絲",  # 同名；這筆食材寫「竹筍」，食譜庫那道寫「桂竹筍」
}
MASTER_KEYS = frozenset(canonical(n) for n in master_names())


def base_name(name: str) -> str:
    return re.split(r"[（(]", name)[0].strip()


def in_master(name: str) -> bool:
    """主檔 200 樣裡有這種食材（含同義詞）。"""
    return canonical(name) in MASTER_KEYS


def outside_master(recipe) -> list[str]:
    """不在主檔、也不是調味料、蛋或常備主食（米、乾麵）：使用者的庫存通常沒有，會一直列在「還缺」，所以預設不匯入。"""
    return [
        i["name"]
        for i in recipe["ingredients"]
        if not is_staple(i["name"]) and not is_pantry(i["name"]) and not in_master(i["name"])
    ]


def in_master_only(recipes) -> list[dict]:
    return [r for r in recipes if not outside_master(r)]


def dish(recipe):
    """同名而且主要食材相同＝同一道；同義詞視為相同，調味料、蛋與提味的蔥薑蒜不比。"""
    return norm(recipe["title"]), frozenset(
        canonical(base_name(i["name"]))
        for i in recipe["ingredients"]
        if not is_staple(i["name"]) and norm(base_name(i["name"])) not in AROMATIC_KEYS
    )


def too_much(recipe) -> bool:
    salt = sum(
        i["quantity"] * SALT_GRAMS.get(i["unit"], 0)
        for i in recipe["ingredients"]
        if base_name(i["name"]) in SALT_NAMES
    )
    return bool(TOO_MUCH.search(recipe["source_text"] or "")) or salt / recipe["servings"] > MAX_SALT_PER_PERSON


def convert(recipe) -> dict:
    """資料檔的一道 → recipe_catalog 欄位。"""
    used = {norm(i["name"]) for i in recipe["ingredients"]}
    ingredients = []
    for i in recipe["ingredients"]:
        name, short = i["name"], base_name(i["name"])
        if short != name and not is_staple(name) and in_master(short) and norm(short) not in used:
            name = short
            used.add(norm(short))
        ingredients.append({**i, "name": name, "unit": UNITS.get(i["unit"], i["unit"])})
    # 用原本的食材名稱算過敏原，去掉括號說明也不會漏標。
    texts = [recipe["title"], *(i["name"] for i in recipe["ingredients"]), *recipe["steps"]]
    tags = [t for t in recipe["tags"] if not t.startswith(ALLERGEN_TAG_PREFIX)] + allergen_tags(texts)
    if too_much(recipe):
        tags.append(CHECK_AMOUNT_TAG)
    return {**recipe, "ingredients": ingredients, "tags": tags}


def load(path: Path = DEFAULT) -> list[dict]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if data["source"] != OFFICIAL_SOURCE:
        raise ValueError(f"來源應為 {OFFICIAL_SOURCE}")
    return [convert(r) for r in data["recipes"]]


def existing_files() -> list[dict]:
    return [r for path in EXISTING for r in json.loads(path.read_text(encoding="utf-8"))["recipes"]]


def split_duplicates(recipes, existing):
    """（要匯入的, 和現有食譜或彼此重複而略過的）。"""
    seen = {dish(r) for r in existing}
    keep, skipped = [], []
    for r in recipes:
        key = dish(r)
        (skipped if key in seen or r.get("external_id") in SAME_DISH else keep).append(r)
        seen.add(key)
    return keep, skipped


def validate(recipes) -> list[str]:
    errors = [f"重複的編號：{k}" for k, c in Counter(r["external_id"] for r in recipes).items() if c > 1]
    for r in recipes:
        names = [norm(i["name"]) for i in r["ingredients"]]
        if not names or not r["steps"]:
            errors.append(f"{r['title']}：缺少食材或步驟")
        if len(names) != len(set(names)):
            errors.append(f"{r['title']}：食材重複")
        if any(i["quantity"] <= 0 or not i["unit"] for i in r["ingredients"]):
            errors.append(f"{r['title']}：份量不正確")
        if r["servings"] < 1:
            errors.append(f"{r['title']}：人份不正確")
        errors.extend(recipe_problems(r))  # 菜系 6 項、廚具 8 項、過敏原 11 類、固定寫法
    return errors


def write(recipes) -> str:
    """和資料庫裡其他來源的食譜比對後寫入；包含上網找到、自動存進來的食譜。"""
    from sqlalchemy import select
    from backend.kernel.db import transaction
    from backend.models import RecipeCatalog

    with transaction() as s:
        rows = list(s.scalars(select(RecipeCatalog).order_by(RecipeCatalog.id)))
        mine = {r.external_id: r for r in rows if r.source == OFFICIAL_SOURCE}
        keep, skipped = split_duplicates(
            recipes, [{"title": r.title, "ingredients": r.ingredients} for r in rows if r.source != OFFICIAL_SOURCE]
        )
        added = 0
        for r in keep:
            values = {k: r[k] for k in FIELDS}
            old = mine.get(r["external_id"])
            if old is None:
                s.add(RecipeCatalog(**values))
                added += 1
                continue
            for k, v in values.items():
                setattr(old, k, v)
    return (
        f"匯入完成：新增 {added} 道，更新 {len(keep) - added} 道，和現有食譜重複而略過 {len(skipped)} 道；"
        f"資料庫現在共 {len(rows) + added} 道"
    )


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--file", type=Path, default=DEFAULT)
    ap.add_argument("--apply", action="store_true", help="實際寫入資料庫")
    ap.add_argument("--all", action="store_true", help="連用到主檔 200 樣以外食材的食譜也匯入")
    args = ap.parse_args()
    everything = load(args.file)
    recipes = everything if args.all else in_master_only(everything)
    errors = validate(recipes)
    if errors:
        print("\n".join(errors))
        sys.exit(1)
    if args.apply:
        print(write(recipes))
        return
    keep, skipped = split_duplicates(recipes, existing_files())
    titles = {norm(r["title"]) for r in existing_files()}
    print(
        f"共 {len(everything)} 道，其中 {len(everything) - len(recipes)} 道用到主檔 200 樣以外的食材，不匯入（加 --all 才會）"
    )
    print(f"可匯入 {len(keep)} 道；菜系：{dict(Counter(r['cuisine_tag'] for r in keep))}")
    print(f"和現有食譜重複、不匯入 {len(skipped)} 道：{'、'.join(r['title'] for r in skipped)}")
    print(f"同名但食材不同、照樣匯入：{sum(norm(r['title']) in titles for r in keep)} 道")
    print(f"份量待確認：{sum(CHECK_AMOUNT_TAG in r['tags'] for r in keep)} 道")
    print("檢查通過（未寫入）。加 --apply 匯入。")


if __name__ == "__main__":
    main()
