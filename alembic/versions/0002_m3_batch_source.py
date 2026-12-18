"""Add M3 inventory batch provenance without backfilling existing rows."""
from alembic import op
import sqlalchemy as sa

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "ingredients",
        sa.Column("batch_source", sa.String(length=32), nullable=True),
    )
    op.create_check_constraint(
        "ck_ingredients_batch_source",
        "ingredients",
        "batch_source IS NULL OR batch_source IN ('confirmed_intake','shopping_restock')",
    )


def downgrade():
    op.drop_constraint("ck_ingredients_batch_source", "ingredients", type_="check")
    op.drop_column("ingredients", "batch_source")
