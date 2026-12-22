"""Make retries of one confirmed draft idempotent."""
from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = depends_on = None


def upgrade():
    op.execute("ALTER TABLE weekly_meal_plans ADD COLUMN draft_signature VARCHAR(64) UNIQUE")


def downgrade():
    op.execute("ALTER TABLE weekly_meal_plans DROP COLUMN draft_signature")
