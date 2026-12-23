"""開發 seed：僅主檔及合成展示報價；不可當即時報價。"""
import csv
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from sqlalchemy import text
from backend.db import engine

def main():
    root=Path(__file__).resolve().parents[1]
    source = (root/'database/seed.sql').read_text(encoding='utf-8')
    statements = "\n".join(line for line in source.splitlines() if not line.strip().startswith("--")).split(";")
    with engine().begin() as conn:
        for stmt in statements:
            if stmt.strip():
                conn.exec_driver_sql(stmt.strip())
        # M3-W2's 200-name master lives in a data file, not in Python or the
        # storage-rules JSON. Upsert its catalog/category links idempotently.
        conn.execute(text("INSERT INTO food_categories (name) VALUES ('海鮮'),('肉類') ON CONFLICT DO NOTHING"))
        category_ids={name:ident for ident,name in conn.execute(text(
            "SELECT id,name FROM food_categories WHERE name IN ('蔬菜','肉類','海鮮','豆') AND active=TRUE"))}
        required={'蔬菜','肉類','海鮮','豆'}
        if set(category_ids)!=required:
            raise RuntimeError(f"缺少食材主檔分類：{sorted(required-set(category_ids))}")
        with (root/'backend/data/ingredients-200.csv').open(encoding='utf-8-sig',newline='') as stream:
            items=list(csv.DictReader(stream))
        counts={name:0 for name in required}
        names=set()
        for item in items:
            name=item['name'].strip(); category=item['category'].strip()
            if name in names:
                raise RuntimeError(f"食材主檔名稱重複：{name}")
            names.add(name)
            if category not in counts:
                raise RuntimeError(f"未知食材分類：{category}")
            counts[category]+=1
        if len(items)!=200 or counts!={'蔬菜':100,'肉類':45,'海鮮':40,'豆':15}:
            raise RuntimeError(f"食材主檔筆數或分類數不符：{len(items)} 筆，{counts}")
        for item in items:
            name=item['name'].strip(); category=item['category'].strip()
            ident=conn.execute(text(
                "SELECT id FROM food_catalog WHERE lower(name)=lower(:name) ORDER BY id LIMIT 1"),
                {'name':name}).scalar_one_or_none()
            if ident is None:
                ident=conn.execute(text(
                    "INSERT INTO food_catalog (name) VALUES (:name) RETURNING id"),
                    {'name':name}).scalar_one()
            conn.execute(text(
                "INSERT INTO food_catalog_categories (catalog_id,category_id) VALUES (:catalog_id,:category_id) ON CONFLICT DO NOTHING"),
                {'catalog_id':ident,'category_id':category_ids[category]})
    print("Seed 完成（展示報價非真實價格）")
if __name__=="__main__":
    main()
