"""保存公開來源的原始食譜文字，避免格式解析遺漏內容。"""
from alembic import op
revision="0003"
down_revision="0002"
branch_labels=None
depends_on=None
def upgrade():
    op.execute("ALTER TABLE recipe_catalog ADD COLUMN source_text TEXT")
def downgrade():
    op.execute("ALTER TABLE recipe_catalog DROP COLUMN source_text")
