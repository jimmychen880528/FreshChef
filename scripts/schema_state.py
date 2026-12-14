"""資料庫結構期望值：Alembic head 與 0001 基線表；供 check_db 與 backup_restore 共用。

表清單以實際資料庫為準（migration 後續新增的表自動納入），
再以 revision 必須等於 head、且基線表一個都不能少作為防呆。不連 DB、不讀 .env。
"""
from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MIGRATION_TABLE = "alembic_version"
# 只允許一般小寫識別字；這些名稱會被組進 count(*) SQL。
IDENTIFIER = re.compile(r"[a-z_][a-z0-9_]{0,62}\Z")
BASELINE_TABLES = frozenset(re.findall(r"^CREATE TABLE ([a-z_]+) \(", (ROOT/"database/001_schema.sql").read_text(encoding="utf-8"), re.M))
assert len(BASELINE_TABLES) == 29


@lru_cache(maxsize=1)
def alembic_head() -> str:
    """與 alembic upgrade head 相同來源：alembic/versions 的唯一 head。"""
    from alembic.config import Config
    from alembic.script import ScriptDirectory
    heads = ScriptDirectory.from_config(Config(str(ROOT/"alembic.ini"))).get_heads()
    if len(heads) != 1:
        raise RuntimeError(f"Alembic 必須只有一個 head，目前為 {sorted(heads)}")
    return heads[0]


@lru_cache(maxsize=None)
def known_revision(revision: str) -> bool:
    """備份 manifest 的 revision 必須是本 repo migration 鏈上的版本。"""
    from alembic.config import Config
    from alembic.script import ScriptDirectory
    from alembic.util import CommandError
    if not isinstance(revision, str) or not re.fullmatch(r"[0-9A-Za-z_]{1,32}", revision):
        return False
    try:
        return ScriptDirectory.from_config(Config(str(ROOT/"alembic.ini"))).get_revision(revision) is not None
    except CommandError:
        return False


def table_problem(names) -> str:
    """回傳表清單的問題描述；合格則回傳空字串。names 須含 alembic_version 與全部基線表。"""
    if not isinstance(names, (list, tuple, set, frozenset)) or not all(isinstance(n, str) for n in names):
        return "資料表清單格式錯誤"
    if len(set(names)) != len(names):
        return "資料表名稱重複"
    bad = sorted(n for n in names if not IDENTIFIER.fullmatch(n))
    if bad:
        return f"資料表名稱不合法：{bad}"
    missing = sorted((BASELINE_TABLES | {MIGRATION_TABLE}) - set(names))
    if missing:
        return f"缺少基線表：{missing}"
    return ""


def added_tables(names) -> list[str]:
    """0001 之後由 migration 新增的業務表。"""
    return sorted(set(names) - BASELINE_TABLES - {MIGRATION_TABLE})
