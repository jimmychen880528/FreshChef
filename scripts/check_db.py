"""驗證 PostgreSQL 連線與 29 張業務資料表，排除 Alembic 版本表。"""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import inspect,text
from backend.db import engine
from scripts.check_structure import tables,source

def main():
    root=Path(__file__).resolve().parents[1]
    head=ScriptDirectory.from_config(Config(str(root/"alembic.ini"))).get_current_head()
    with engine().connect() as conn:
        actual=set(inspect(conn).get_table_names(schema="public"))
        expected=set(tables(source("database/001_schema.sql")))
        assert actual==expected|{"alembic_version"},f"資料表差異：缺少 {expected-actual}，額外 {actual-expected-{'alembic_version'}}"
        assert conn.scalar(text("SELECT version_num FROM alembic_version"))==head,f"Alembic 版本不是目前 head：{head}"
        print(conn.scalar(text("SELECT version()")))
        print("連線成功，29 張業務表及 Alembic 版本表存在")
if __name__=="__main__":
    main()
