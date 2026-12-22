"""匯入 FreshChef-recipes-db 原始 1723 道食譜。預設驗證；--apply 寫入，不刪除任何資料。"""
from pathlib import Path
import argparse
import json
import sys
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
DEFAULT = ROOT / "data/recipes/freshchef_catalog.json"
FIELDS = ("source", "external_id", "source_url", "source_license", "source_text", "title", "cuisine_tag", "tags",
          "ingredients", "steps", "required_kitchenware", "servings", "minutes", "difficulty")


def read_catalog(path=DEFAULT):
    rows = json.loads(path.read_text(encoding="utf-8"))["recipes"]
    seen = set()
    for row in rows:
        if set(row) != set(FIELDS) or row["source"] != "freshchef_db":
            raise ValueError("來源或食譜欄位不合規")
        key = row["source"], row["external_id"]
        if key in seen:
            raise ValueError(f"重複識別碼：{key}")
        seen.add(key)
        if not row["ingredients"] or not row["steps"] or not 1 <= row["servings"] <= 65535:
            raise ValueError(f"食譜資料不完整：{key}")
        for i in row["ingredients"]:
            if not 0 < i["quantity"] <= 999999 or round(i["quantity"], 3) != i["quantity"]:
                raise ValueError(f"食材份量不合規：{key}")
    return rows


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--missing-only", action="store_true")
    args = ap.parse_args()
    rows = read_catalog()
    print(f"來源資料驗證完成：{len(rows)} 道，識別碼唯一")
    if not args.apply:
        print("尚未寫入；加 --apply 匯入")
        return
    from sqlalchemy.dialects.postgresql import insert
    from backend.db import transaction
    from backend.models import RecipeCatalog
    with transaction() as s:
        for row in rows:
            stmt = insert(RecipeCatalog).values(**row)
            if args.missing_only:
                s.execute(stmt.on_conflict_do_nothing(index_elements=["source", "external_id"]))
                continue
            s.execute(stmt.on_conflict_do_update(index_elements=["source", "external_id"],
                set_={k: getattr(stmt.excluded, k) for k in FIELDS if k not in ("source", "external_id")}))
    print(f"匯入完成：{len(rows)} 道（新增或更新，不刪除既有食譜及評價）")


if __name__ == "__main__":
    main()
