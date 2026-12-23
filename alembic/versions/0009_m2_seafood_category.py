"""加入辨識入庫使用的海鮮標籤，既有分類及關聯保留。"""
from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("INSERT INTO food_categories (name) VALUES ('海鮮') ON CONFLICT (name) DO NOTHING")


def downgrade():
    # 上線後可能已被引用，回退服務仍可讀取此平面標籤。
    pass
