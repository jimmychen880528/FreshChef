"""開發 seed：僅主檔及合成展示報價；不可當即時報價。"""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from backend.db import engine
from backend.master_lists import KITCHENWARE

def main():
    source = (Path(__file__).resolve().parents[1]/'database/seed.sql').read_text(encoding='utf-8')
    statements = "\n".join(line for line in source.splitlines() if not line.strip().startswith("--")).split(";")
    with engine().begin() as conn:
        for stmt in statements:
            if stmt.strip():
                conn.exec_driver_sql(stmt.strip())
        # seed.sql 由結構檢查鎖定，少了「蒸籠」；依固定清單 8 項補齊，已有的不動。
        for name in KITCHENWARE:
            conn.exec_driver_sql("INSERT INTO kitchenware_catalog (name) VALUES (%s) ON CONFLICT DO NOTHING",(name,))
    print("Seed 完成（展示報價非真實價格）")
if __name__=="__main__":
    main()
