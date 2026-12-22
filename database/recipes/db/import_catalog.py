"""把 export_catalog.py 產生的 catalog/freshchef_catalog.json 匯入 App 的 recipe_catalog 表。

要在 App 的 repo 根目錄（有 backend/ 的那層，組上 repo main 的版本）執行，資料庫連線設定和 App 一樣（.env 的 DATABASE_URL）：
  uv run python database/recipes/db/import_catalog.py            # 只檢查，不寫入
  uv run python database/recipes/db/import_catalog.py --apply    # 寫入（source=freshchef_db，已有的同 id 會更新）

檢查用的是 App 自己的規則：固定清單 v2（backend/master_lists.recipe_problems）和推薦時的食譜格式驗證
（backend/recipe_rules.catalog_candidate + validate_candidate），通不過的那道不匯入，會列出來。
不會刪除其他來源（例如 wikibooks_curated）的食譜。
"""
from __future__ import annotations
import argparse, json, os, sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEFAULT = HERE.parent / "catalog" / "freshchef_catalog.json"
SOURCE = "freshchef_db"
FIELDS = ("source", "external_id", "source_url", "source_license", "source_text", "title", "cuisine_tag", "tags",
          "ingredients", "steps", "required_kitchenware", "servings", "minutes", "difficulty")


def check(rows):
    from backend.master_lists import KITCHENWARE, recipe_problems
    from backend.recipe_rules import catalog_candidate, validate_candidate
    tools = [{"id": i + 1, "name": n} for i, n in enumerate(KITCHENWARE)]
    data = {"difficulty": "all", "allow_missing": True, "exclude_dislikes": False, "servings": 2}
    good, bad, seen = [], [], set()
    for r in rows:
        why = list(recipe_problems(r))
        if r.get("source") != SOURCE: why.append("source 不是 freshchef_db")
        if r["external_id"] in seen: why.append("external_id 重複")
        seen.add(r["external_id"])
        try:
            if validate_candidate(catalog_candidate(r, tools), data, [], tools, []) is None: why.append("App 驗證沒通過")
        except Exception as e:  # noqa: BLE001 — 只回報，不中斷
            why.append(f"App 驗證沒通過：{type(e).__name__}")
        (bad if why else good).append((r, why))
    return [r for r, _ in good], bad


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--file", type=Path, default=DEFAULT)
    ap.add_argument("--app-root", type=Path, default=Path.cwd(), help="App repo 根目錄（有 backend/ 的那層）")
    ap.add_argument("--apply", action="store_true")
    a = ap.parse_args()
    sys.path.insert(0, str(a.app_root.resolve()))
    rows = json.loads(a.file.read_text(encoding="utf-8"))["recipes"]
    good, bad = check(rows)
    print(f"共 {len(rows)} 道，可匯入 {len(good)} 道，不能匯入 {len(bad)} 道；菜系：{dict(Counter(r['cuisine_tag'] for r in good))}")
    for r, why in bad[:30]:
        print("  不能匯入", r["external_id"], r["title"], "；".join(why))
    if not a.apply:
        print("只檢查，沒有寫入。加 --apply 匯入。"); return
    from sqlalchemy import select
    from backend.db import transaction
    from backend.models import RecipeCatalog
    with transaction() as s:
        existing = {r.external_id: r for r in s.scalars(select(RecipeCatalog).where(RecipeCatalog.source == SOURCE))}
        added = updated = 0
        for r in good:
            values = {k: r[k] for k in FIELDS}
            old = existing.get(values["external_id"])
            if old:
                for k, v in values.items(): setattr(old, k, v)
                updated += 1
            else:
                s.add(RecipeCatalog(**values)); added += 1
    print(f"匯入完成：新增 {added} 道，更新 {updated} 道（source={SOURCE}）")


if __name__ == "__main__":
    main()
