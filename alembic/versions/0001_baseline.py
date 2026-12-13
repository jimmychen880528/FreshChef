"""29 張表 PostgreSQL 基線（對應 V1.3.5 MySQL 原始 schema）。"""
from pathlib import Path
from alembic import op
revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

def upgrade():
    sql = (Path(__file__).resolve().parents[2] / "database" / "001_schema.sql").read_text(encoding="utf-8")
    for statement in sql.split("-- statement break"):
        if statement.strip() and not all(line.strip().startswith("--") for line in statement.strip().splitlines()):
            op.execute(statement.strip().rstrip(";"))

def downgrade():
    raise RuntimeError("基線含使用者資料，不允許自動刪表；請先備份並使用獨立測試資料庫。")
