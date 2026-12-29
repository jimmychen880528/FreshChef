"""Daily Gemini vision call counters (per member) for the M2 cost guard."""
from alembic import op

revision = "0013"
down_revision = "0012"
branch_labels = depends_on = None


def upgrade():
    op.execute("""CREATE TABLE gemini_usage (
        user_id BIGINT REFERENCES users(id) ON DELETE CASCADE,
        usage_date DATE NOT NULL,
        calls INTEGER NOT NULL CHECK (calls >= 0),
        PRIMARY KEY(user_id, usage_date))""")
    op.execute("CREATE INDEX gemini_usage_date ON gemini_usage(usage_date)")


def downgrade():
    op.execute("DROP TABLE gemini_usage")
