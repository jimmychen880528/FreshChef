"""W2 confirmed weeks; legacy snapshots remain readable."""
from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = depends_on = None


def upgrade():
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
