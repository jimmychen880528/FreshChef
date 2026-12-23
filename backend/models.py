"""身分驗證相關 ORM；完整 29 表結構由 Alembic baseline 管理。"""
from datetime import datetime
from sqlalchemy import BigInteger, String, Text, DateTime, ForeignKey, SmallInteger, Identity, func
from sqlalchemy.dialects.postgresql import CITEXT
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

class Base(DeclarativeBase):
    pass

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

class FamilySettings(Base):
    __tablename__="family_settings"
    user_id: Mapped[int]=mapped_column(ForeignKey("users.id",ondelete="RESTRICT"),primary_key=True)
    servings: Mapped[int]=mapped_column(SmallInteger,server_default="2")
    updated_at: Mapped[datetime]=mapped_column(DateTime(timezone=True),server_default=func.now())

class AdminLog(Base):
    __tablename__="admin_logs"
    id: Mapped[int]=mapped_column(BigInteger,Identity(),primary_key=True)
    admin_id: Mapped[int|None]=mapped_column(ForeignKey("admins.id",ondelete="RESTRICT"))
    actor: Mapped[str]=mapped_column(String(254))
    action: Mapped[str]=mapped_column(String(100))
    result: Mapped[str]=mapped_column(String(30))
    detail: Mapped[str|None]=mapped_column(Text)
    created_at: Mapped[datetime]=mapped_column(DateTime(timezone=True),server_default=func.now())

# Batch 02：既有 baseline 表的 ORM 對應，不建立或變更任何資料表。
from datetime import date
from sqlalchemy import Boolean, Date

class MasterFields:
    id: Mapped[int]=mapped_column(BigInteger,Identity(),primary_key=True)
    name: Mapped[str]=mapped_column(CITEXT,unique=True)
    active: Mapped[bool]=mapped_column(Boolean,server_default="true")
    created_at: Mapped[datetime]=mapped_column(DateTime(timezone=True),server_default=func.now())
    updated_at: Mapped[datetime]=mapped_column(DateTime(timezone=True),server_default=func.now())

class FoodCategory(MasterFields,Base):
    __tablename__="food_categories"

class Kitchenware(MasterFields,Base):
    __tablename__="kitchenware_catalog"

class FoodCatalog(Base):
    __tablename__="food_catalog"
    id: Mapped[int]=mapped_column(BigInteger,Identity(),primary_key=True)
    name: Mapped[str]=mapped_column(String(100))
    default_unit: Mapped[str|None]=mapped_column(String(30))
    created_at: Mapped[datetime]=mapped_column(DateTime(timezone=True),server_default=func.now())

class FoodCatalogCategory(Base):
    __tablename__="food_catalog_categories"
    catalog_id: Mapped[int]=mapped_column(ForeignKey("food_catalog.id"),primary_key=True)
    category_id: Mapped[int]=mapped_column(ForeignKey("food_categories.id"),primary_key=True)

class Ingredient(Base):
    __tablename__="ingredients"
    id: Mapped[int]=mapped_column(BigInteger,Identity(),primary_key=True)
    user_id: Mapped[int]=mapped_column(ForeignKey("users.id"))
    catalog_id: Mapped[int|None]=mapped_column(ForeignKey("food_catalog.id"))
    name: Mapped[str]=mapped_column(String(80))
    storage: Mapped[str|None]=mapped_column(String(32))
    batch_source: Mapped[str|None]=mapped_column(String(32))
    review_pending: Mapped[bool]=mapped_column(Boolean,server_default="false")
    shelf_life: Mapped[str|None]=mapped_column(String(40))
    stock_status: Mapped[str]=mapped_column(String(32),server_default="remaining")
    purchase_date: Mapped[date|None]=mapped_column(Date)
    expiry_date: Mapped[date|None]=mapped_column(Date)
    opened_date: Mapped[date|None]=mapped_column(Date)
    expiry_source: Mapped[str]=mapped_column(String(32),server_default="unknown")
    notes: Mapped[str|None]=mapped_column(Text)
    deleted_at: Mapped[datetime|None]=mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime]=mapped_column(DateTime(timezone=True),server_default=func.now())
    updated_at: Mapped[datetime]=mapped_column(DateTime(timezone=True),server_default=func.now())

class IngredientCategory(Base):
    __tablename__="ingredient_categories"
    ingredient_id: Mapped[int]=mapped_column(ForeignKey("ingredients.id"),primary_key=True)
    category_id: Mapped[int]=mapped_column(ForeignKey("food_categories.id"),primary_key=True)

class UserKitchenware(Base):
    __tablename__="user_kitchenware"
    user_id: Mapped[int]=mapped_column(ForeignKey("users.id"),primary_key=True)
    kitchenware_id: Mapped[int]=mapped_column(ForeignKey("kitchenware_catalog.id"),primary_key=True)
    created_at: Mapped[datetime]=mapped_column(DateTime(timezone=True),server_default=func.now())

# Batch 03：家庭成員／飲食限制／站內提醒，沿用原有資料庫欄位。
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

class Notification(Base):
    __tablename__="notifications"
    id: Mapped[int]=mapped_column(BigInteger,Identity(),primary_key=True)
    user_id: Mapped[int]=mapped_column(ForeignKey("users.id"))
    ingredient_id: Mapped[int]=mapped_column(ForeignKey("ingredients.id"))
    type: Mapped[str]=mapped_column(String(32))
    message: Mapped[str]=mapped_column(String(500))
    read: Mapped[bool]=mapped_column(Boolean,server_default="false")
    expiry_date: Mapped[date]=mapped_column(Date)
    created_at: Mapped[datetime]=mapped_column(DateTime(timezone=True),server_default=func.now())

# Batch 04：料理推薦、完成與辨識結果；仍使用原 29 表基線。
from sqlalchemy import Integer, Numeric, CHAR, Index, ForeignKeyConstraint, CheckConstraint
from sqlalchemy.dialects.postgresql import JSONB
from decimal import Decimal

class Recommendation(Base):
    __tablename__="recipe_recommendations"
    id: Mapped[int]=mapped_column(BigInteger,Identity(),primary_key=True)
    user_id: Mapped[int]=mapped_column(ForeignKey("users.id"))
    request_json: Mapped[dict]=mapped_column(JSONB)
    model: Mapped[str|None]=mapped_column(String(100))
    prompt_version: Mapped[str|None]=mapped_column(String(50))
    status: Mapped[str]=mapped_column(String(30))
    created_at: Mapped[datetime]=mapped_column(DateTime(timezone=True),server_default=func.now())

class Recipe(Base):
    __tablename__="recipes"
    id: Mapped[int]=mapped_column(BigInteger,Identity(),primary_key=True)
    user_id: Mapped[int]=mapped_column(ForeignKey("users.id"))
    recommendation_id: Mapped[int|None]=mapped_column(ForeignKey("recipe_recommendations.id"))
    title: Mapped[str]=mapped_column(String(200))
    image_url: Mapped[str|None]=mapped_column(String(1000))
    servings: Mapped[int]=mapped_column(Integer)
    # migration 0007：食譜資料庫的原始份量；外部食譜、AI 生成為 NULL（不換算）。
    base_servings: Mapped[int|None]=mapped_column(Integer)
    preference_key: Mapped[str|None]=mapped_column(String(64))
    preference_features: Mapped[list|None]=mapped_column(JSONB)
    minutes: Mapped[int|None]=mapped_column(Integer)
    difficulty: Mapped[str]=mapped_column(String(32))
    warnings: Mapped[list|None]=mapped_column(JSONB)
    created_at: Mapped[datetime]=mapped_column(DateTime(timezone=True),server_default=func.now())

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
    __tablename__="recipe_catalog"
    id: Mapped[int]=mapped_column(BigInteger,Identity(),primary_key=True)
    source: Mapped[str]=mapped_column(String(50))
    external_id: Mapped[str]=mapped_column(String(200))
    source_url: Mapped[str]=mapped_column(String(1000))
    source_license: Mapped[str]=mapped_column(String(200))
    source_text: Mapped[str|None]=mapped_column(Text)
    title: Mapped[str]=mapped_column(String(200))
    cuisine_tag: Mapped[str]=mapped_column(String(50))
    tags: Mapped[list]=mapped_column(JSONB)
    ingredients: Mapped[list]=mapped_column(JSONB)
    steps: Mapped[list]=mapped_column(JSONB)
    required_kitchenware: Mapped[list]=mapped_column(JSONB)
    servings: Mapped[int]=mapped_column(Integer,server_default="2")
    minutes: Mapped[int|None]=mapped_column(Integer)
    difficulty: Mapped[str]=mapped_column(String(32),server_default="medium")
    imported_at: Mapped[datetime]=mapped_column(DateTime(timezone=True),server_default=func.now())

Index("uq_recipe_catalog_source_external", RecipeCatalog.source, RecipeCatalog.external_id, unique=True)

class RecipeIngredient(Base):
    __tablename__="recipe_ingredients"
    id: Mapped[int]=mapped_column(BigInteger,Identity(),primary_key=True)
    user_id: Mapped[int]=mapped_column(ForeignKey("users.id"))
    recipe_id: Mapped[int]=mapped_column(ForeignKey("recipes.id"))
    ingredient_id: Mapped[int|None]=mapped_column(ForeignKey("ingredients.id"))
    name: Mapped[str]=mapped_column(String(80))
    quantity: Mapped[Decimal]=mapped_column(Numeric(12,3))
    unit: Mapped[str]=mapped_column(String(30))
    available: Mapped[bool]=mapped_column(Boolean)

class RecipeStep(Base):
    __tablename__="recipe_steps"
    recipe_id: Mapped[int]=mapped_column(ForeignKey("recipes.id"),primary_key=True)
    step_no: Mapped[int]=mapped_column(Integer,primary_key=True)
    instruction: Mapped[str]=mapped_column(Text)

class RecipeKitchenware(Base):
    __tablename__="recipe_kitchenware"
    recipe_id: Mapped[int]=mapped_column(ForeignKey("recipes.id"),primary_key=True)
    kitchenware_id: Mapped[int]=mapped_column(ForeignKey("kitchenware_catalog.id"),primary_key=True)

class CookingHistory(Base):
    __tablename__="cooking_history"
    id: Mapped[int]=mapped_column(BigInteger,Identity(),primary_key=True)
    user_id: Mapped[int]=mapped_column(ForeignKey("users.id"))
    recipe_id: Mapped[int]=mapped_column(ForeignKey("recipes.id"))
    request_id: Mapped[str]=mapped_column(CHAR(36))
    request_hash: Mapped[str]=mapped_column(CHAR(64))
    result_json: Mapped[dict]=mapped_column(JSONB)
    created_at: Mapped[datetime]=mapped_column(DateTime(timezone=True),server_default=func.now())

class OCRRecord(Base):
    __tablename__="ocr_records"
    id: Mapped[int]=mapped_column(BigInteger,Identity(),primary_key=True)
    user_id: Mapped[int]=mapped_column(ForeignKey("users.id"))
    result_json: Mapped[dict]=mapped_column(JSONB)
    status: Mapped[str]=mapped_column(String(30))
    created_at: Mapped[datetime]=mapped_column(DateTime(timezone=True),server_default=func.now())

# Batch 05：採買及公開報價，原 schema/seed 不變。
class ShoppingItem(Base):
    __tablename__="shopping_items"
    id: Mapped[int]=mapped_column(BigInteger,Identity(),primary_key=True)
    user_id: Mapped[int]=mapped_column(ForeignKey("users.id"))
    name: Mapped[str]=mapped_column(String(100))
    quantity: Mapped[Decimal]=mapped_column(Numeric(12,3))
    unit: Mapped[str]=mapped_column(String(30))
    checked: Mapped[bool]=mapped_column(Boolean,server_default="false")
    created_at: Mapped[datetime]=mapped_column(DateTime(timezone=True),server_default=func.now())
    updated_at: Mapped[datetime]=mapped_column(DateTime(timezone=True),server_default=func.now())

class PriceComparison(Base):
    __tablename__="price_comparisons"
    id: Mapped[int]=mapped_column(BigInteger,Identity(),primary_key=True)
    store: Mapped[str]=mapped_column(String(100))
    product_name: Mapped[str]=mapped_column(String(200))
    price: Mapped[Decimal]=mapped_column(Numeric(12,2))
    currency: Mapped[str]=mapped_column(CHAR(3),server_default="TWD")
    package_quantity: Mapped[Decimal]=mapped_column(Numeric(12,3))
    unit: Mapped[str]=mapped_column(String(30))
    source_type: Mapped[str]=mapped_column(String(32),server_default="demo")
    source_url: Mapped[str|None]=mapped_column(String(1000))
    observed_at: Mapped[datetime|None]=mapped_column(DateTime(timezone=True))
    availability: Mapped[str]=mapped_column(String(32),server_default="unknown")

# Batch 06：營養來源與週晚餐快照，沿用 Alembic 0001。
class FoodNutrition(Base):
    __tablename__="food_nutrition"
    id: Mapped[str]=mapped_column(String(100),primary_key=True)
    name: Mapped[str]=mapped_column(String(200))
    aliases: Mapped[str]=mapped_column(Text)
    description: Mapped[str]=mapped_column(Text)
    energy: Mapped[Decimal|None]=mapped_column(Numeric(14,6))
    protein: Mapped[Decimal|None]=mapped_column(Numeric(14,6))
    carbs: Mapped[Decimal|None]=mapped_column(Numeric(14,6))
    fat: Mapped[Decimal|None]=mapped_column(Numeric(14,6))
    sugar: Mapped[Decimal|None]=mapped_column(Numeric(14,6))
    sodium: Mapped[Decimal|None]=mapped_column(Numeric(14,6))
    fiber: Mapped[Decimal|None]=mapped_column(Numeric(14,6))
    source_url: Mapped[str]=mapped_column(String(1000))
    source_version: Mapped[str]=mapped_column(String(100))
    imported_at: Mapped[datetime]=mapped_column(DateTime(timezone=True),server_default=func.now())

class WeeklyMealPlan(Base):
    __tablename__="weekly_meal_plans"
    id: Mapped[int]=mapped_column(BigInteger,Identity(),primary_key=True)
    user_id: Mapped[int]=mapped_column(ForeignKey("users.id"))
    draft_signature: Mapped[str|None]=mapped_column(String(64), unique=True)
    week_start: Mapped[date|None]=mapped_column(Date)
    budget: Mapped[Decimal]=mapped_column(Numeric(12,2))
    people: Mapped[int]=mapped_column(SmallInteger)
    scope: Mapped[str]=mapped_column(String(32),server_default="dinner")
    estimated_total: Mapped[Decimal]=mapped_column(Numeric(12,2))
    days: Mapped[list]=mapped_column(JSONB)
    purchases: Mapped[list]=mapped_column(JSONB)
    created_at: Mapped[datetime]=mapped_column(DateTime(timezone=True),server_default=func.now())



class WeeklyMealDay(Base):
    __tablename__ = "weekly_meal_plan_days"
    plan_id: Mapped[int] = mapped_column(ForeignKey("weekly_meal_plans.id", ondelete="CASCADE"), primary_key=True)
    day: Mapped[int] = mapped_column(SmallInteger, primary_key=True)
    meal: Mapped[dict] = mapped_column(JSONB)
