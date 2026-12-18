"""食譜保存資料庫原始份量，供依人數換算份量（可為 NULL：外部食譜、AI 生成不換算）。
庫存的數量與單位屬於 M3，不在這裡新增。"""
from alembic import op
revision="0007"
down_revision="0006"
branch_labels=None
depends_on=None

def upgrade():
    op.execute("ALTER TABLE recipes ADD COLUMN base_servings INTEGER NULL CHECK (base_servings > 0)")

def downgrade():
    op.execute("ALTER TABLE recipes DROP COLUMN base_servings")
