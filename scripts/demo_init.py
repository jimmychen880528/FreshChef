"""僅容器內期末展示 DB migration、主檔及展示報價 seed；拒絕其他 DB。"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
TARGET=("postgres", 5432, "freshchef_demo", "freshchef_demo")


def guard_env():
    actual=(os.getenv("POSTGRES_HOST"), os.getenv("POSTGRES_PORT"),
            os.getenv("POSTGRES_DB"), os.getenv("POSTGRES_USER"))
    if (os.getenv("FRESHCHEF_DEMO_MODE")!="1" or
            os.getenv("PYTHON_DOTENV_DISABLED")!="1" or
            actual != (TARGET[0],str(TARGET[1]),TARGET[2],TARGET[3]) or
            not os.getenv("POSTGRES_PASSWORD") or
            os.getenv("POSTGRES_PASSWORD")=="replace_me"):
        raise RuntimeError("拒絕：只供獨立 demo container")
    # 不使用 PGHOSTADDR、PGSERVICE 等 libpq 隱含設定。
    for key in list(os.environ):
        if key.startswith("PG"):
            os.environ.pop(key)


def assert_target(url, identity=None):
    if (url.host,url.port,url.database,url.username)!=TARGET:
        raise RuntimeError("拒絕非 demo DB")
    if identity is not None and tuple(identity)!=(TARGET[2],TARGET[3],16):
        raise RuntimeError("DB 實際名稱、角色或 major 不符")


def main():
    guard_env()
    sys.path.insert(0,str(ROOT))
    from backend.kernel.db import database_url, engine
    from sqlalchemy import text
    assert_target(database_url())
    try:
        with engine().connect() as conn:
            assert_target(engine().url, conn.execute(text(
                "SELECT current_database(), current_user, current_setting('server_version_num')::int / 10000")).one())
    finally:
        engine().dispose()
    for args in (["-m","alembic","upgrade","head"],["scripts/seed.py"],["scripts/check_db.py"]):
        # 不讓 SQL 例外或環境內容直接進入展示初始化日誌。
        result=subprocess.run([sys.executable,*args], cwd=ROOT, stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL, check=False)
        if result.returncode:
            raise RuntimeError("demo 初始化步驟失敗，請核對獨立容器")
    print("PASS demo 專用資料庫 migration、seed、結構檢查")


if __name__=="__main__":
    try:
        main()
    except Exception as exc:
        print("FAIL demo 初始化："+type(exc).__name__,file=sys.stderr)
        sys.exit(1)
