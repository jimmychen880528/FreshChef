"""驗證 PostgreSQL 連線、Alembic 已升級到 head、0001 基線 29 張業務表齊全，並列出後續 migration 新增的表。"""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from sqlalchemy import inspect,text
from backend.kernel.db import engine
from scripts.schema_state import BASELINE_TABLES,MIGRATION_TABLE,added_tables,alembic_head,table_problem

def main():
    head=alembic_head()
    with engine().connect() as conn:
        actual=sorted(inspect(conn).get_table_names(schema="public"))
        problem=table_problem(actual)
        assert not problem,f"資料表異常：{problem}"
        versions=list(conn.scalars(text(f"SELECT version_num FROM {MIGRATION_TABLE}")))
        assert versions==[head],f"Alembic revision {versions} 不是 head {head}；請執行 alembic upgrade head"
        print(conn.scalar(text("SELECT version()")))
        added=added_tables(actual)
        print(f"連線成功：Alembic {head}（head），{len(BASELINE_TABLES)} 張基線業務表齊全，後續 migration 新增 {len(added)} 張{('：'+'、'.join(added)) if added else ''}，另有 Alembic 版本表")
if __name__=="__main__":
    main()
