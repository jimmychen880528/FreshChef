"""W2 confirmed weeks; legacy snapshots remain readable."""
from alembic import context, op
from sqlalchemy import inspect

revision = "0011"
down_revision = "0010"
branch_labels = depends_on = None


def upgrade():
    if not context.is_offline_mode() and not inspect(op.get_bind()).has_table("recipe_ratings"):
        raise RuntimeError("偵測到舊版 M6 遷移歷史，請先用舊版 M6 升至 0010 再切換。")
    # Pre-merge M6 databases used 0009/0010 for weekly plans instead of M2.
    if not context.is_offline_mode() and inspect(op.get_bind()).has_table("weekly_meal_plan_days"):
        op.execute("INSERT INTO food_categories (name) VALUES ('海鮮') ON CONFLICT (name) DO NOTHING")
        op.execute("ALTER TABLE ingredients ADD COLUMN IF NOT EXISTS review_pending BOOLEAN NOT NULL DEFAULT FALSE")
        op.execute("ALTER TABLE ingredients ADD COLUMN IF NOT EXISTS shelf_life VARCHAR(40)")
        return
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
