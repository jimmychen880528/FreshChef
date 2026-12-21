"""匯入 W2 擴充食譜庫（data/recipes/recipe_library_w2.json，B-M4-1）。

食譜是 AI 依食材主檔 200 樣撰寫，尚未試做；畫面上會照實標示（recipe_rules.LIBRARY_NOTE）。
預設只檢查不寫入；確認後加 --apply 才會寫進 recipe_catalog。
  uv run python scripts/import_recipe_library.py            # 檢查檔案、列出每樣食材的道數
  uv run python scripts/import_recipe_library.py --apply    # 寫入（重跑只更新，不會重複）
  uv run python scripts/import_recipe_library.py --apply --replace
      # 另外把資料庫裡不符合 200 樣主檔或重複的舊食譜備份到 data/recipes/backup/ 後刪除
"""
from __future__ import annotations
import argparse, json, sys
from collections import Counter
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backend.ingredient_master import names as master_names
from backend.master_lists import recipe_problems
from backend.recipe_rules import LIBRARY_SOURCE, is_staple

DEFAULT = ROOT / "data" / "recipes" / "recipe_library_w2.json"
FIELDS = ("source", "external_id", "source_url", "source_license", "source_text", "title", "cuisine_tag", "tags",
          "ingredients", "steps", "required_kitchenware", "servings", "minutes", "difficulty")
MIN_DISHES = 800        # 驗收 W2-DB-02：至少 800 道不重複
MIN_PER_INGREDIENT = 10  # 每樣食材的目標道數


def main_ingredients(recipe) -> frozenset:
    """主要食材＝在 200 樣主檔裡的食材；調味料與蛋不算。"""
    return frozenset(i["name"] for i in recipe["ingredients"]) & frozenset(master_names())


def outside_master(recipe) -> list[str]:
    """不在主檔、也不是調味料或蛋的食材；空的才符合 B-M4-1。"""
    master = frozenset(master_names())
    return [i["name"] for i in recipe["ingredients"] if i["name"] not in master and not is_staple(i["name"])]


def dish(recipe):
    """同名而且主要食材相同＝同一道。"""
    return recipe["title"], main_ingredients(recipe)


def coverage(recipes) -> dict[str, int]:
    """主檔每樣食材出現在幾道菜裡（0 道也列出）。"""
    count = Counter(n for r in recipes for n in main_ingredients(r))
    return {n: count[n] for n in master_names()}


def load(path: Path = DEFAULT) -> list[dict]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if data["source"] != LIBRARY_SOURCE: raise ValueError(f"來源應為 {LIBRARY_SOURCE}")
    return [{**r, "source": data["source"], "source_url": "", "source_license": data["license"], "source_text": None}
            for r in data["recipes"]]


def validate(recipes) -> list[str]:
    errors = []
    for label, count in (("編號", Counter(r["external_id"] for r in recipes)), ("菜", Counter(dish(r) for r in recipes))):
        errors.extend(f"重複的{label}：{k if label == '編號' else k[0]}" for k, c in count.items() if c > 1)
    for r in recipes:
        title = r["title"]
        names = [i["name"] for i in r["ingredients"]]
        if outside_master(r): errors.append(f"{title}：不在 200 樣主檔 {outside_master(r)}")
        if len(names) != len(set(names)): errors.append(f"{title}：食材重複")
        if any(i["quantity"] <= 0 or not i["unit"] for i in r["ingredients"]): errors.append(f"{title}：份量不正確")
        if not names or not r["steps"]: errors.append(f"{title}：缺少食材或步驟")
        errors.extend(recipe_problems(r))   # 菜系 6 項、廚具 8 項、過敏原 11 類、固定寫法
    if len(recipes) < MIN_DISHES: errors.append(f"只有 {len(recipes)} 道，少於 {MIN_DISHES} 道")
    return errors


def write(recipes, replace: bool) -> str:
    from sqlalchemy import select
    from backend.db import transaction
    from backend.models import RecipeCatalog
    with transaction() as s:
        rows = list(s.scalars(select(RecipeCatalog).order_by(RecipeCatalog.id)))
        ids = {r["external_id"] for r in recipes}
        existing = {r.external_id: r for r in rows if r.source == LIBRARY_SOURCE}
        others = [r for r in rows if r.source != LIBRARY_SOURCE]
        removed = [r for r in existing.values() if r.external_id not in ids]   # 食譜庫新版拿掉的
        if replace:
            seen = {dish(r) for r in recipes}
            for r in others:
                data = {"title": r.title, "ingredients": r.ingredients}
                if outside_master(data) or dish(data) in seen: removed.append(r)
                else: seen.add(dish(data))
        if removed:
            print(f"已備份 {len(removed)} 筆到 {backup(removed)}")
            for r in removed: s.delete(r)
        for r in recipes:
            values = {k: r[k] for k in FIELDS}
            old = existing.get(r["external_id"])
            if old is None: s.add(RecipeCatalog(**values)); continue
            for k, v in values.items(): setattr(old, k, v)
        updated = len(ids & existing.keys())
        total = len(rows) - len(removed) + len(recipes) - updated
    return f"匯入完成：新增 {len(recipes) - updated} 筆，更新 {updated} 筆，刪除 {len(removed)} 筆；資料庫現在共 {total} 道"


def backup(rows) -> Path:
    from datetime import datetime, timezone
    folder = ROOT / "data" / "recipes" / "backup"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"recipe_catalog_{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}.json"
    cols = ("id",) + FIELDS + ("imported_at",)
    path.write_text(json.dumps([{c: getattr(r, c) for c in cols} for r in rows], ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    return path


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--file", type=Path, default=DEFAULT)
    ap.add_argument("--apply", action="store_true", help="實際寫入資料庫")
    ap.add_argument("--replace", action="store_true", help="備份並刪除不符合 200 樣主檔或重複的舊食譜")
    args = ap.parse_args()
    if args.replace and not args.apply: ap.error("--replace 要和 --apply 一起用")
    recipes = load(args.file)
    errors = validate(recipes)
    if errors:
        print("\n".join(errors)); sys.exit(1)
    count = coverage(recipes)
    low = {n: c for n, c in count.items() if c < MIN_PER_INGREDIENT}
    print(f"共 {len(recipes)} 道不重複；菜系：{dict(Counter(r['cuisine_tag'] for r in recipes))}")
    print(f"主檔 {len(count)} 樣食材，最少的一樣有 {min(count.values())} 道；不到 {MIN_PER_INGREDIENT} 道的：{low or '沒有'}")
    print(write(recipes, args.replace) if args.apply else "檢查通過（未寫入）。加 --apply 匯入。")


if __name__ == "__main__":
    main()
