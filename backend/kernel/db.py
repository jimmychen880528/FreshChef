"""資料庫設定；懶建立 Engine，所有請求使用獨立交易。"""
import os
from functools import lru_cache
from contextlib import contextmanager
from dotenv import load_dotenv
from sqlalchemy import create_engine, URL
from sqlalchemy.orm import Session
from .paths import REPO_ROOT

ROOT = REPO_ROOT
load_dotenv(ROOT / ".env")

def database_url() -> URL:
    password = os.environ.get("POSTGRES_PASSWORD", "")
    if not password or password == "replace_me":
        raise RuntimeError("請設定 PostgreSQL 密碼")
    return URL.create("postgresql+psycopg", username=os.getenv("POSTGRES_USER", "freshchef_app"),
                      password=password, host=os.getenv("POSTGRES_HOST", "127.0.0.1"),
                      port=int(os.getenv("POSTGRES_PORT", "5433")), database=os.getenv("POSTGRES_DB", "freshchef"),
                      query={"sslmode": os.environ["POSTGRES_SSLMODE"]} if os.getenv("POSTGRES_SSLMODE") else {})

@lru_cache(maxsize=1)
def engine():
    return create_engine(database_url(), pool_pre_ping=True, pool_timeout=5, hide_parameters=True, connect_args={"connect_timeout": 5, "options": "-c timezone=UTC"})

@contextmanager
def transaction():
    with Session(engine()) as session, session.begin():
        yield session

from datetime import datetime
from sqlalchemy import BigInteger, Boolean, DateTime, Identity, func
from sqlalchemy.dialects.postgresql import CITEXT
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class MasterFields:
    id: Mapped[int]=mapped_column(BigInteger,Identity(),primary_key=True)
    name: Mapped[str]=mapped_column(CITEXT,unique=True)
    active: Mapped[bool]=mapped_column(Boolean,server_default="true")
    created_at: Mapped[datetime]=mapped_column(DateTime(timezone=True),server_default=func.now())
    updated_at: Mapped[datetime]=mapped_column(DateTime(timezone=True),server_default=func.now())
