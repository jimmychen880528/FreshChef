"""M5 舊匯入命令相容入口：使用 main 修正後的官方目錄，包含所有主檔內外食材；不刪除資料。"""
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
    args = ap.parse_args()
    rows = read_catalog()
    print(f"來源資料驗證完成：{len(rows)} 道，識別碼唯一")
    if not args.apply:
        print("尚未寫入；加 --apply 匯入")
        return
    # 與 main 使用同一份修正後來源、正規化及過敏標記規則，避免舊匯入器覆蓋新資料。
    from scripts.import_official_recipes import load, validate, write
    converted = load()
    errors = validate(converted)
    if errors:
        raise SystemExit("\n".join(errors))
    print(write(converted))


if __name__ == "__main__":
    main()
