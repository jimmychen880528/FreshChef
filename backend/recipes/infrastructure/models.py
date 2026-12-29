"""Recipes persistence: recommendations, saved recipes, ratings, the shared catalog and cooking history."""

from datetime import datetime
from decimal import Decimal
from sqlalchemy import (
    BigInteger,
    Boolean,
    CHAR,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Identity,
    Index,
    Integer,
    Numeric,
    SmallInteger,
    String,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column
from ...kernel.db import Base


class Recommendation(Base):
    __tablename__ = "recipe_recommendations"
    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    request_json: Mapped[dict] = mapped_column(JSONB)
    model: Mapped[str | None] = mapped_column(String(100))
    prompt_version: Mapped[str | None] = mapped_column(String(50))
    status: Mapped[str] = mapped_column(String(30))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Recipe(Base):
    __tablename__ = "recipes"
    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    recommendation_id: Mapped[int | None] = mapped_column(ForeignKey("recipe_recommendations.id"))
    title: Mapped[str] = mapped_column(String(200))
    image_url: Mapped[str | None] = mapped_column(String(1000))
    servings: Mapped[int] = mapped_column(Integer)
    # migration 0007：食譜資料庫的原始份量；外部食譜、AI 生成為 NULL（不換算）。
    base_servings: Mapped[int | None] = mapped_column(Integer)
    preference_key: Mapped[str | None] = mapped_column(String(64))
    preference_features: Mapped[list | None] = mapped_column(JSONB)
    minutes: Mapped[int | None] = mapped_column(Integer)
    difficulty: Mapped[str] = mapped_column(String(32))
    warnings: Mapped[list | None] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class RecipeRating(Base):
    """一位會員對同一穩定食譜識別碼僅有一筆最新星等。"""

    __tablename__ = "recipe_ratings"
    __table_args__ = (
        ForeignKeyConstraint(["user_id", "recipe_id"], ["recipes.user_id", "recipes.id"]),
        CheckConstraint("stars BETWEEN 1 AND 5"),
    )
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), primary_key=True)
    preference_key: Mapped[str] = mapped_column(String(64), primary_key=True)
    recipe_id: Mapped[int] = mapped_column(BigInteger)
    stars: Mapped[int] = mapped_column(SmallInteger)
    features: Mapped[list] = mapped_column(JSONB)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class RecipeCatalog(Base):
    """共用食譜資料；不綁定會員，匯入資料會保留來源與授權資訊。"""

    __tablename__ = "recipe_catalog"
    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    source: Mapped[str] = mapped_column(String(50))
    external_id: Mapped[str] = mapped_column(String(200))
    source_url: Mapped[str] = mapped_column(String(1000))
    source_license: Mapped[str] = mapped_column(String(200))
    source_text: Mapped[str | None] = mapped_column(Text)
    title: Mapped[str] = mapped_column(String(200))
    cuisine_tag: Mapped[str] = mapped_column(String(50))
    tags: Mapped[list] = mapped_column(JSONB)
    ingredients: Mapped[list] = mapped_column(JSONB)
    steps: Mapped[list] = mapped_column(JSONB)
    required_kitchenware: Mapped[list] = mapped_column(JSONB)
    servings: Mapped[int] = mapped_column(Integer, server_default="2")
    minutes: Mapped[int | None] = mapped_column(Integer)
    difficulty: Mapped[str] = mapped_column(String(32), server_default="medium")
    imported_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


Index("uq_recipe_catalog_source_external", RecipeCatalog.source, RecipeCatalog.external_id, unique=True)


class RecipeIngredient(Base):
    __tablename__ = "recipe_ingredients"
    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    recipe_id: Mapped[int] = mapped_column(ForeignKey("recipes.id"))
    ingredient_id: Mapped[int | None] = mapped_column(ForeignKey("ingredients.id"))
    name: Mapped[str] = mapped_column(String(80))
    quantity: Mapped[Decimal] = mapped_column(Numeric(12, 3))
    unit: Mapped[str] = mapped_column(String(30))
    available: Mapped[bool] = mapped_column(Boolean)


class RecipeStep(Base):
    __tablename__ = "recipe_steps"
    recipe_id: Mapped[int] = mapped_column(ForeignKey("recipes.id"), primary_key=True)
    step_no: Mapped[int] = mapped_column(Integer, primary_key=True)
    instruction: Mapped[str] = mapped_column(Text)


class RecipeKitchenware(Base):
    __tablename__ = "recipe_kitchenware"
    recipe_id: Mapped[int] = mapped_column(ForeignKey("recipes.id"), primary_key=True)
    kitchenware_id: Mapped[int] = mapped_column(ForeignKey("kitchenware_catalog.id"), primary_key=True)


class CookingHistory(Base):
    __tablename__ = "cooking_history"
    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    recipe_id: Mapped[int] = mapped_column(ForeignKey("recipes.id"))
    request_id: Mapped[str] = mapped_column(CHAR(36))
    request_hash: Mapped[str] = mapped_column(CHAR(64))
    result_json: Mapped[dict] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
