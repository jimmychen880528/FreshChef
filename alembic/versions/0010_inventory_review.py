"""Persist photo-intake review state and printed shelf-life evidence."""
from alembic import op
import sqlalchemy as sa

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("ingredients", sa.Column("review_pending", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("ingredients", sa.Column("shelf_life", sa.String(40), nullable=True))


def downgrade():
    op.drop_column("ingredients", "shelf_life")
    op.drop_column("ingredients", "review_pending")
