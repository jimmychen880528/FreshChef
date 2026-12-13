"""開發 seed：僅主檔及合成展示報價；不可當即時報價。"""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from backend.db import engine

def main():
    source = (Path(__file__).resolve().parents[1]/'database/seed.sql').read_text(encoding='utf-8')
    statements = "\n".join(line for line in source.splitlines() if not line.strip().startswith("--")).split(";")
    with engine().begin() as conn:
        for stmt in statements:
            if stmt.strip():
                conn.exec_driver_sql(stmt.strip())
    print("Seed 完成（展示報價非真實價格）")
if __name__=="__main__":
    main()
