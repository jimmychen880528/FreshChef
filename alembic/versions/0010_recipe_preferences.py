"""會員食譜星等及穩定偏好識別碼。保留既有料理紀錄。"""
from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("ALTER TABLE recipes ADD COLUMN preference_key VARCHAR(64), ADD COLUMN preference_features JSONB")
    op.execute("""
        CREATE TABLE recipe_ratings (
            user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
            preference_key VARCHAR(64) NOT NULL,
            recipe_id BIGINT NOT NULL,
            stars SMALLINT NOT NULL CHECK (stars BETWEEN 1 AND 5),
            features JSONB NOT NULL,
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            PRIMARY KEY (user_id, preference_key),
            FOREIGN KEY (user_id, recipe_id) REFERENCES recipes(user_id,id) ON DELETE RESTRICT
        )
    """)
    op.execute("CREATE INDEX ix_recipe_ratings_user_updated ON recipe_ratings(user_id,updated_at DESC)")


def downgrade():
    # 星等為使用者資料，不允許無聲刪除。
    raise RuntimeError("降版會刪除會員評價；請先備份並在獨立資料庫處理。")
