"""W2 confirmed weeks; legacy snapshots remain readable."""
from alembic import context, op
from sqlalchemy import inspect

revision = "0009"
down_revision = "0008"
branch_labels = depends_on = None


def upgrade():
    if not context.is_offline_mode() and not inspect(op.get_bind()).has_table("recipe_ratings"):
        raise RuntimeError("偵測到舊版 M6 遷移歷史，請先用舊版 M6 升至 0010 再切換。")
    op.execute("ALTER TABLE weekly_meal_plans ADD COLUMN week_start DATE")
    op.execute("CREATE INDEX weekly_lookup ON weekly_meal_plans(user_id, week_start, id DESC)")
    op.execute("""CREATE TABLE weekly_meal_plan_days (
        plan_id BIGINT REFERENCES weekly_meal_plans(id) ON DELETE CASCADE,
        day SMALLINT CHECK (day BETWEEN 1 AND 7),
        meal JSONB NOT NULL,
        PRIMARY KEY(plan_id, day))""")


def downgrade():
    op.execute("DROP TABLE weekly_meal_plan_days")
    op.execute("ALTER TABLE weekly_meal_plans DROP COLUMN week_start")
