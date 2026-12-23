"""Make retries of one confirmed draft idempotent."""
from alembic import context, op
from sqlalchemy import inspect

revision = "0012"
down_revision = "0011"
branch_labels = depends_on = None


def upgrade():
    if not context.is_offline_mode() and not inspect(op.get_bind()).has_table("recipe_ratings"):
        raise RuntimeError("偵測到舊版 M6 遷移歷史，請先用舊版 M6 升至 0010 再切換。")
    op.execute("ALTER TABLE weekly_meal_plans ADD COLUMN IF NOT EXISTS draft_signature VARCHAR(64) UNIQUE")


def downgrade():
    op.execute("ALTER TABLE weekly_meal_plans DROP COLUMN draft_signature")
