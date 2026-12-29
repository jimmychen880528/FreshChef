"""匯入人工挑選並標記的維基教科書食譜（data/recipes/wikibooks_curated.json）。

匯入前會依團隊固定清單 v2（backend/food_knowledge/domain/reference_lists.py）檢查菜系、廚具、過敏原類別與食材寫法，不符合就不匯入。
每筆都來自真實頁面，source_url 指向抓取當下的固定版本（oldid），授權 CC BY-SA 4.0。
預設只檢查不寫入；確認後加 --apply 才會寫進 recipe_catalog。
  uv run python scripts/import_curated_recipes.py            # 檢查
  uv run python scripts/import_curated_recipes.py --apply    # 寫入
  uv run python scripts/import_curated_recipes.py --apply --replace
      # 先把 recipe_catalog 現有資料備份到 data/recipes/backup/，再刪掉其他來源，只留這批
"""
from __future__ import annotations
import argparse, json, sys
from collections import Counter
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

DEFAULT = ROOT / "data" / "recipes" / "wikibooks_curated.json"
FIELDS = ("source", "external_id", "source_url", "source_license", "source_text", "title", "cuisine_tag", "tags",
          "ingredients", "steps", "required_kitchenware", "servings", "minutes", "difficulty")


def validate(data):
    from backend.food_knowledge.domain.reference_lists import KITCHENWARE, recipe_problems
    vocab = set(data["kitchenware_vocabulary"])
    errors = []
    if not vocab <= set(KITCHENWARE): errors.append(f"kitchenware_vocabulary 有固定 8 項以外的廚具：{sorted(vocab - set(KITCHENWARE))}")
    seen = set()
    for r in data["recipes"]:
        key = (r["source"], r["external_id"])
        if key in seen: errors.append(f"重複：{key}")
        seen.add(key)
        if not r["source_url"].startswith("https://zh.wikibooks.org/"): errors.append(f"{r['title']}：來源網址不正確")
        bad = [k for k in r["required_kitchenware"] if k not in vocab]
        if bad: errors.append(f"{r['title']}：未知鍋具 {bad}")
        if not r["ingredients"] or not r["steps"]: errors.append(f"{r['title']}：缺少食材或步驟")
        names = [i["name"] for i in r["ingredients"]]
        if len(names) != len(set(names)): errors.append(f"{r['title']}：食材名稱重複")
        if any(i["quantity"] <= 0 for i in r["ingredients"]): errors.append(f"{r['title']}：數量需為正數")
        # 固定清單 v2：菜系 6 項、廚具 8 項、過敏原 11 類、W1 品項統一寫法。
        errors.extend(recipe_problems(r))
    return errors


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--file", type=Path, default=DEFAULT)
    ap.add_argument("--apply", action="store_true", help="實際寫入資料庫")
    ap.add_argument("--replace", action="store_true", help="備份後刪除 recipe_catalog 其他來源的資料")
    args = ap.parse_args()
    data = json.loads(args.file.read_text(encoding="utf-8"))
    rows = data["recipes"]
    errors = validate(data)
    if errors:
        print("\n".join(errors)); sys.exit(1)
    print(f"共 {len(rows)} 道；料理類別：{dict(Counter(r['cuisine_tag'] for r in rows))}")
    common = Counter(i["name"] for r in rows for i in r["ingredients"]).most_common(15)
    print("最常重複的食材：" + "、".join(f"{n}×{c}" for n, c in common))
    if not args.apply:
        print("檢查通過（未寫入）。加 --apply 匯入。"); return

    from sqlalchemy import select
    from backend.kernel.db import transaction
    from backend.models import RecipeCatalog
    with transaction() as s:
        if args.replace:
            from datetime import datetime, timezone
            from sqlalchemy import delete
            old = list(s.scalars(select(RecipeCatalog).order_by(RecipeCatalog.id)))
            backup_dir = ROOT / "data" / "recipes" / "backup"
            backup_dir.mkdir(parents=True, exist_ok=True)
            stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
            path = backup_dir / f"recipe_catalog_{stamp}.json"
            cols = ("id",) + FIELDS + ("imported_at",)
            path.write_text(json.dumps([{c: getattr(r, c) for c in cols} for r in old], ensure_ascii=False, indent=1, default=str), encoding="utf-8")
            print(f"已備份 {len(old)} 筆到 {path}")
            removed = s.execute(delete(RecipeCatalog).where(RecipeCatalog.source != "wikibooks_curated")).rowcount
            print(f"已刪除其他來源 {removed} 筆")
        existing = {r.external_id: r for r in s.scalars(select(RecipeCatalog).where(RecipeCatalog.source == "wikibooks_curated"))}
        added = updated = 0
        for r in rows:
            values = {k: r[k] for k in FIELDS}
            old = existing.get(values["external_id"])
            if old:
                for k, v in values.items(): setattr(old, k, v)
                updated += 1
            else:
                s.add(RecipeCatalog(**values)); added += 1
    print(f"匯入完成：新增 {added} 筆，更新 {updated} 筆（source=wikibooks_curated）")


if __name__ == "__main__":
    main()
