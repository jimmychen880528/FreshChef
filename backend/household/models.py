"""Household context persistence: family settings, members and their restrictions, kitchenware."""
from datetime import datetime
from sqlalchemy import (BigInteger, DateTime, ForeignKey,
    Identity, SmallInteger, String, Text, func)
from sqlalchemy.orm import Mapped, mapped_column
from ..kernel.db import Base, MasterFields


class FamilySettings(Base):
    __tablename__="family_settings"
    user_id: Mapped[int]=mapped_column(ForeignKey("users.id",ondelete="RESTRICT"),primary_key=True)
    servings: Mapped[int]=mapped_column(SmallInteger,server_default="2")
    updated_at: Mapped[datetime]=mapped_column(DateTime(timezone=True),server_default=func.now())

class FamilyMember(Base):
    __tablename__="family_members"
    id: Mapped[int]=mapped_column(BigInteger,Identity(),primary_key=True)
    user_id: Mapped[int]=mapped_column(ForeignKey("users.id"))
    name: Mapped[str]=mapped_column(String(100))
    notes: Mapped[str|None]=mapped_column(Text)
    created_at: Mapped[datetime]=mapped_column(DateTime(timezone=True),server_default=func.now())
    updated_at: Mapped[datetime]=mapped_column(DateTime(timezone=True),server_default=func.now())

class MemberFoodRestriction(Base):
    __tablename__="member_food_restrictions"
    id: Mapped[int]=mapped_column(BigInteger,Identity(),primary_key=True)
    member_id: Mapped[int]=mapped_column(ForeignKey("family_members.id"))
    kind: Mapped[str]=mapped_column(String(32))
    name: Mapped[str]=mapped_column(String(100))

class UserKitchenware(Base):
    __tablename__="user_kitchenware"
    user_id: Mapped[int]=mapped_column(ForeignKey("users.id"),primary_key=True)
    kitchenware_id: Mapped[int]=mapped_column(ForeignKey("kitchenware_catalog.id"),primary_key=True)
    created_at: Mapped[datetime]=mapped_column(DateTime(timezone=True),server_default=func.now())

class Kitchenware(MasterFields,Base):
    __tablename__="kitchenware_catalog"
