"""Identity context persistence: members, administrators, sessions, password resets, admin audit log."""
from datetime import datetime
from sqlalchemy import (BigInteger, DateTime, ForeignKey,
    Identity, String, Text, func)
from sqlalchemy.dialects.postgresql import CITEXT
from sqlalchemy.orm import Mapped, mapped_column
from ..kernel.db import Base


class User(Base):
    __tablename__="users"
    id: Mapped[int]=mapped_column(BigInteger,Identity(),primary_key=True)
    email: Mapped[str]=mapped_column(CITEXT,unique=True)
    password_hash: Mapped[str]=mapped_column(String(255))
    display_name: Mapped[str]=mapped_column(String(100))
    avatar_url: Mapped[str|None]=mapped_column(String(1000))
    last_login: Mapped[datetime|None]=mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime]=mapped_column(DateTime(timezone=True),server_default=func.now())
    updated_at: Mapped[datetime]=mapped_column(DateTime(timezone=True),server_default=func.now())

class Admin(Base):
    __tablename__="admins"
    id: Mapped[int]=mapped_column(BigInteger,Identity(),primary_key=True)
    username: Mapped[str]=mapped_column(CITEXT,unique=True)
    password_hash: Mapped[str]=mapped_column(String(255))
    created_at: Mapped[datetime]=mapped_column(DateTime(timezone=True),server_default=func.now())

class SessionFields:
    id: Mapped[int]=mapped_column(BigInteger,Identity(),primary_key=True)
    token_hash: Mapped[str]=mapped_column(String(64),unique=True)
    expires_at: Mapped[datetime]=mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime|None]=mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime]=mapped_column(DateTime(timezone=True),server_default=func.now())

class UserSession(SessionFields, Base):
    __tablename__="user_sessions"
    user_id: Mapped[int]=mapped_column(ForeignKey("users.id",ondelete="RESTRICT"))

class AdminSession(SessionFields, Base):
    __tablename__="admin_sessions"
    admin_id: Mapped[int]=mapped_column(ForeignKey("admins.id",ondelete="RESTRICT"))

class PasswordReset(SessionFields, Base):
    __tablename__="password_resets"
    user_id: Mapped[int]=mapped_column(ForeignKey("users.id",ondelete="RESTRICT"))

class AdminLog(Base):
    __tablename__="admin_logs"
    id: Mapped[int]=mapped_column(BigInteger,Identity(),primary_key=True)
    admin_id: Mapped[int|None]=mapped_column(ForeignKey("admins.id",ondelete="RESTRICT"))
    actor: Mapped[str]=mapped_column(String(254))
    action: Mapped[str]=mapped_column(String(100))
    result: Mapped[str]=mapped_column(String(30))
    detail: Mapped[str|None]=mapped_column(Text)
    created_at: Mapped[datetime]=mapped_column(DateTime(timezone=True),server_default=func.now())
