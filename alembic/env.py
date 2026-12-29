from alembic import context
from sqlalchemy import create_engine, pool
from backend.kernel.db import database_url
# 採明確手寫 migration；目前 ORM 只覆蓋已移轉模組，勿 autogenerate 刪除其他表。
def run():
    if context.is_offline_mode():
        context.configure(url=database_url(), literal_binds=True, dialect_opts={"paramstyle":"named"})
        with context.begin_transaction():
            context.run_migrations()
    else:
        eng = create_engine(database_url(), poolclass=pool.NullPool)
        with eng.connect() as conn:
            context.configure(connection=conn)
            with context.begin_transaction():
                context.run_migrations()
        eng.dispose()
run()
