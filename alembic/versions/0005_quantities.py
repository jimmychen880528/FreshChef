"""食材可記錄數量與單位（只記錄，不自動扣庫存）；食譜保存資料庫原始份量，供依人數換算份量。全部可為 NULL。"""
from alembic import op
revision="0005"
down_revision="0004"
branch_labels=None
depends_on=None

def upgrade():
    op.execute("ALTER TABLE ingredients ADD COLUMN quantity NUMERIC(10,2) NULL, ADD COLUMN unit VARCHAR(16) NULL")
    op.execute("""ALTER TABLE ingredients ADD CONSTRAINT ck_ingredients_quantity
      CHECK ((quantity IS NULL AND unit IS NULL) OR (quantity > 0 AND quantity <= 100000 AND btrim(unit) <> ''))""")
    op.execute("ALTER TABLE recipes ADD COLUMN base_servings INTEGER NULL CHECK (base_servings > 0)")

def downgrade():
    op.execute("ALTER TABLE recipes DROP COLUMN base_servings")
    op.execute("ALTER TABLE ingredients DROP CONSTRAINT ck_ingredients_quantity")
    op.execute("ALTER TABLE ingredients DROP COLUMN unit, DROP COLUMN quantity")
