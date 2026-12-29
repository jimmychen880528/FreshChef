"""僅獨立 freshchef_test PG 驗收。驗證實際 DB/role/版本，再執行 migration/seed。"""
from __future__ import annotations
import os
import subprocess
import sys
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from scripts.release_acceptance import TEST_TARGET


def guard_config(url, identity=None):
    if (url.host,url.port,url.database,url.username)!=TEST_TARGET:
        raise RuntimeError("非獨立 PG 測試目標")
    if identity is not None and tuple(identity)!=(TEST_TARGET[2],TEST_TARGET[3],16):
        raise RuntimeError("實際 DB、role 或 major 不符")


def main():
    expected=(os.getenv("POSTGRES_HOST"),os.getenv("POSTGRES_PORT"),os.getenv("POSTGRES_DB"),os.getenv("POSTGRES_USER"))
    if (expected!=(TEST_TARGET[0],str(TEST_TARGET[1]),TEST_TARGET[2],TEST_TARGET[3])
            or os.getenv("FRESHCHEF_PG_TEST")!="1"
            or os.getenv("PYTHON_DOTENV_DISABLED")!="1"
            or not os.getenv("POSTGRES_PASSWORD") or os.getenv("POSTGRES_PASSWORD")=="replace_me"):
        raise RuntimeError("拒絕非獨立測試設定")
    for key in list(os.environ):
        if key.startswith("PG"): os.environ.pop(key)
    from backend.kernel.db import database_url, engine
    from sqlalchemy import text
    guard_config(database_url())
    try:
        with engine().connect() as conn:
            guard_config(engine().url,conn.execute(text(
                "SELECT current_database(), current_user, current_setting('server_version_num')::int / 10000")).one())
    finally:
        engine().dispose()
    for cmd in (["-m","alembic","upgrade","head"],["scripts/seed.py"],["scripts/check_db.py"]):
        subprocess.run([sys.executable,*cmd],cwd=ROOT,check=True)
    print("PASS isolated test migration, seed, schema")


if __name__=="__main__":
    try:
        main()
    except Exception as exc:
        print("FAIL PG preflight："+type(exc).__name__,file=sys.stderr)
        sys.exit(1)
