# FreshChef 類別與結構圖

> 對象：要讀懂程式碼模型的全端工程師。範圍：`backend/`（FastAPI + SQLAlchemy）與 `frontend/src/`（Vite + TypeScript）。
> 資料以 branch `refactor/architecture-restructure` HEAD `16da594`（2026-12-25）的程式碼為準，Alembic head 為 `0013_gemini_usage`。backend 已依 [backend-ddd-plan.md](./backend-ddd-plan.md) 重整成 bounded context 套件，本文的檔案位置與依賴圖都已對應新結構。
> 相關文件：[api-map.md](./api-map.md)（端點對照）、[data-flow.md](./data-flow.md)（資料流）、[codebase-map.md](./codebase-map.md)（目錄地圖與檔名檢視）、[system-design.md](./system-design.md)（系統設計）。

## 目錄

1. [圖例與讀法](#1-圖例與讀法)
2. [ORM 領域模型](#2-orm-領域模型)
3. [Pydantic 請求與驗證模型](#3-pydantic-請求與驗證模型)
4. [後端執行期物件](#4-後端執行期物件)
5. [後端模組依賴圖](#5-後端模組依賴圖)
6. [前端 TypeScript 型別與模組](#6-前端-typescript-型別與模組)
7. [命名與分層觀察](#7-命名與分層觀察)

---

## 1. 圖例與讀法

### 1.1 這個後端大部分不是 class

後端有 148 個 `.py` 檔（不含 `m2/`），真正的 `class` 有五類：

| 類別種類 | 位置 | 說明 |
|---|---|---|
| SQLAlchemy ORM | 各 context 的 `models.py`（`backend/models.py` 只是註冊表） | 32 個映射類別，2.0 與 2.1-2.7 |
| 領域物件 | `backend/inventory/domain/` | `StockBatch` 聚合、`StockStatusChanged` 事件、port、錯誤；不依賴 ORM，2.8 |
| Pydantic model | 各 context 的 `schemas.py`、`kernel/schemas.py`、`meal_planning/interface/draft_router.py`、`recipes/application/{rerank,chat,translate}.py` | 請求驗證與 LLM 輸出驗證，第 3 節 |
| 執行期物件 | `Limiter`、`Monitor`、`DatabaseProbe`、`Claims`、`TeamRecognition`、LLM client 等 | 第 4 節 |
| Protocol / dataclass | `LLMClient`、`Clock`、`PreferenceReader`、`RecipeSource`、`WebSource`、`Ledger`、`Transport` 等 | 依賴注入的接縫，第 4.3 節 |

其餘邏輯（推薦規則、週菜單演算法、報價抓取）仍是模組層級的函式；庫存效期計算在 `inventory/domain/expiry.py`，也是純函式。這類模組在圖中用「模組當命名空間」的方式表示：

- 在 classDiagram 中以 `<<module>>` 標記的方塊代表一個 `.py` 檔，方塊內的項目是該檔的公開函式，不是方法。
- 在 flowchart 中，節點就是檔名（去掉 `.py`），箭頭 `A --> B` 代表「A 在原始碼中 `from .B import ...`（含函式內延遲 import）」；第 5 節的節點是 context 或套件。

### 1.2 符號

| 符號 | 意義 |
|---|---|
| `PK` / `FK` / `UQ` | 主鍵 / 外鍵 / 唯一鍵 |
| `NULL` | 欄位可為 NULL（ORM 以 `X \| None` 宣告） |
| `A "1" --> "0..*" B` | A 一筆對應 B 零到多筆（外鍵在 B） |
| `<<module>>` | 純函式模組，非 class |
| `<<table, no ORM>>` | 資料表存在於 DB，但沒有對應的 ORM 類別 |
| `<<Protocol>>` | `typing.Protocol`，用 `Depends(get_xxx)` 注入，或在 inventory 是 domain 的 port |
| 實線箭頭 | 繼承或組合 |
| 虛線箭頭 `..>` | 使用（import 或呼叫） |

### 1.3 型別縮寫

為了避免 Mermaid 把括號當成方法，圖中型別使用縮寫：`BigInt`、`Int`、`SmallInt`、`Str`（VARCHAR / CHAR）、`Text`、`Bool`、`Date`、`Ts`（TIMESTAMPTZ）、`JSONB`、`Num`（NUMERIC）、`Citext`。長度限制請看各 context 的 `models.py`。

### 1.4 ORM 的重要事實

- 29 張表的基線在 `database/001_schema.sql`，由 `alembic/versions/0001_baseline.py` 以原始 SQL 執行。ORM 是對 DB 的映射，不是建表來源；`backend/models.py` 只負責 import 各 context 的 ORM 讓 `Base.metadata` 完整。
- 之後的 migration 新增：`recipe_catalog`（0003）、`recipe_ratings`（0008）、`weekly_meal_plan_days`（0011）、`gemini_usage`（0013）。`0005` 建立的 `shelf_life_rules` 已在 `0006` 移除。
- 結果：DB 目前 33 張表，ORM 映射 32 張；唯一沒有 ORM 的是 `ingredient_usage_logs`（`inventory/infrastructure/repository.py` 的 `SqlStockBatchRepository.save` 用 raw SQL 寫入，內容來自領域事件 `StockStatusChanged`）。
- 多數子表以 `(user_id, id)` 做複合外鍵，確保資料屬於同一位會員；ORM 只宣告單欄 `ForeignKey`，複合外鍵只在 SQL（與 `RecipeRating` 的 `ForeignKeyConstraint`）中存在。圖上以註記標示。

---

## 2. ORM 領域模型

### 2.0 ORM 檔案位置

ORM 類別依 bounded context 分檔，`backend/models.py` 只是註冊表：它 import 每個 context 的 models，讓 `import backend.models` 之後 `Base.metadata` 含全部 32 張表（scripts、tests 與舊式 `from backend.models import X` 仰賴這點）。`Base` 與 `MasterFields` 在 `kernel/db.py`。下面各小節的圖仍以「資料表關係」為主，跨 context 的 FK 只存在於資料庫，不存在於 import（context 之間不能 import 對方的 ORM）。

| context | ORM 檔 | 類別 |
|---|---|---|
| `identity` | `identity/models.py` | `User`、`Admin`、`SessionFields`（mixin）、`UserSession`、`AdminSession`、`PasswordReset`、`AdminLog` |
| `household` | `household/models.py` | `FamilySettings`、`FamilyMember`、`MemberFoodRestriction`、`UserKitchenware`、`Kitchenware` |
| `food_knowledge` | `food_knowledge/infrastructure/models.py` | `FoodCategory`、`FoodCatalog`、`FoodCatalogCategory` |
| `inventory` | `inventory/infrastructure/models.py` | `Ingredient`、`IngredientCategory` |
| `intake` | `intake/infrastructure/models.py` | `OCRRecord`、`GeminiUsage` |
| `recipes` | `recipes/infrastructure/models.py` | `Recommendation`、`Recipe`、`RecipeRating`、`RecipeCatalog`、`RecipeIngredient`、`RecipeStep`、`RecipeKitchenware`、`CookingHistory` |
| `meal_planning` | `meal_planning/infrastructure/models.py` | `WeeklyMealPlan`、`WeeklyMealDay` |
| `shopping` | `shopping/models.py` | `ShoppingItem` |
| `pricing` | `pricing/infrastructure/models.py` | `PriceComparison` |
| `nutrition` | `nutrition/models.py` | `FoodNutrition` |
| `notifications` | `notifications/models.py` | `Notification` |

`tests/test_models_equivalence.py` 把這 32 張表的結構與重整前的快照逐表比對，確保拆檔沒有改動資料庫。

### 2.1 身分與會話

`User` 與 `Admin` 是兩個完全分離的主體；三張會話型表（`UserSession`、`AdminSession`、`PasswordReset`）共用 mixin `SessionFields`，只存 token 的 SHA-256 雜湊，不存明文。`identity/service.py` 的 `authorized()` 在每次請求以 `token_hash + revoked_at + expires_at` 回查資料庫（JWT 與 DB 雙重驗證）。家庭成員與飲食限制也掛在 `User` 之下，放在這張圖。

```mermaid
classDiagram
    class User {
        +BigInt id PK
        +Citext email UQ
        +Str password_hash
        +Str display_name
        +Str avatar_url NULL
        +Ts last_login NULL
        +Ts created_at
        +Ts updated_at
    }
    class Admin {
        +BigInt id PK
        +Citext username UQ
        +Str password_hash
        +Ts created_at
    }
    class SessionFields {
        <<mixin>>
        +BigInt id PK
        +Str token_hash UQ
        +Ts expires_at
        +Ts revoked_at NULL
        +Ts created_at
    }
    class UserSession {
        user_sessions
        +BigInt user_id FK
    }
    class AdminSession {
        admin_sessions
        +BigInt admin_id FK
    }
    class PasswordReset {
        password_resets
        +BigInt user_id FK
    }
    class FamilySettings {
        family_settings
        +BigInt user_id PK_FK
        +SmallInt servings
        +Ts updated_at
    }
    class FamilyMember {
        family_members
        +BigInt id PK
        +BigInt user_id FK
        +Str name
        +Text notes NULL
    }
    class MemberFoodRestriction {
        member_food_restrictions
        +BigInt id PK
        +BigInt member_id FK
        +Str kind
        +Str name
    }
    class AdminLog {
        admin_logs
        +BigInt id PK
        +BigInt admin_id FK_NULL
        +Str actor
        +Str action
        +Str result
        +Text detail NULL
    }
    SessionFields <|-- UserSession
    SessionFields <|-- AdminSession
    SessionFields <|-- PasswordReset
    User "1" --> "0..*" UserSession : user_id
    User "1" --> "0..*" PasswordReset : user_id
    User "1" --> "0..1" FamilySettings : user_id
    User "1" --> "0..*" FamilyMember : user_id
    FamilyMember "1" --> "0..*" MemberFoodRestriction : member_id
    Admin "1" --> "0..*" AdminSession : admin_id
    Admin "1" --> "0..*" AdminLog : admin_id
```

- `MemberFoodRestriction.kind` 的值對應 `household/schemas.py` 的 `KINDS`：`allergen`、`avoid`、`dislike`。
- 所有 FK 在這一組皆為 `ON DELETE RESTRICT`；`FamilySettings` 在註冊時與 `User` 同交易建立（`identity/router.py` 的 `register`）。
- `AdminLog` 由 `identity/service.py` 的 `audit()` 在呼叫者的交易內寫入。

### 2.2 食材主檔與庫存

兩層結構：共用主檔（`FoodCatalog`、`FoodCategory`、以 `MasterFields` 為基底）與會員私有庫存（`Ingredient`）。`Ingredient.catalog_id` 可為 NULL（使用者手動輸入、主檔查不到）。

```mermaid
classDiagram
    class User {
        +BigInt id PK
    }
    class MasterFields {
        <<mixin>>
        +BigInt id PK
        +Citext name UQ
        +Bool active
        +Ts created_at
        +Ts updated_at
    }
    class FoodCategory {
        food_categories
    }
    class FoodCatalog {
        food_catalog
        +BigInt id PK
        +Str name
        +Str default_unit NULL
        +Ts created_at
    }
    class FoodCatalogCategory {
        food_catalog_categories
        +BigInt catalog_id PK_FK
        +BigInt category_id PK_FK
    }
    class Ingredient {
        ingredients
        +BigInt id PK
        +BigInt user_id FK
        +BigInt catalog_id FK_NULL
        +Str name
        +Str storage NULL
        +Str stock_status
        +Date purchase_date NULL
        +Date expiry_date NULL
        +Date opened_date NULL
        +Str expiry_source
        +Str batch_source NULL
        +Bool review_pending
        +Str shelf_life NULL
        +Ts deleted_at NULL
    }
    class IngredientCategory {
        ingredient_categories
        +BigInt ingredient_id PK_FK
        +BigInt category_id PK_FK
    }
    class IngredientUsageLogs {
        <<table, no ORM>>
        ingredient_usage_logs
        +BigInt id PK
        +BigInt user_id
        +BigInt ingredient_id
        +BigInt cooking_id NULL
        +Str before_status
        +Str after_status
    }
    class OCRRecord {
        ocr_records
        +BigInt id PK
        +BigInt user_id FK
        +JSONB result_json
        +Str status
        +Ts created_at
    }
    class GeminiUsage {
        gemini_usage
        +BigInt user_id PK_FK
        +Date usage_date PK
        +Int calls
    }
    MasterFields <|-- FoodCategory
    FoodCatalog "1" --> "0..*" FoodCatalogCategory : catalog_id
    FoodCategory "1" --> "0..*" FoodCatalogCategory : category_id
    FoodCatalog "1" --> "0..*" Ingredient : catalog_id
    User "1" --> "0..*" Ingredient : user_id
    Ingredient "1" --> "0..*" IngredientCategory : ingredient_id
    FoodCategory "1" --> "0..*" IngredientCategory : category_id
    Ingredient "1" ..> "0..*" IngredientUsageLogs : raw SQL
    User "1" --> "0..*" OCRRecord : user_id
    User "1" --> "0..*" GeminiUsage : user_id
```

- `Ingredient.stock_status` 值：`remaining`、`depleted`；`storage` 值：`refrigerated`、`frozen`、`room_temperature`（見 `inventory/interface/schemas.py` 的 `Storage`）；`expiry_source` 值：`label`、`estimated`、`unknown`。
- 對外回傳的 `status`（`expired`、`expiring`、`fresh`、`unknown`、`depleted`）不是欄位，由 `inventory/domain/expiry.py` 的 `expiry_status` 依日期計算。
- `OCRRecord` 在實際使用上存放 M2 照片辨識的證據（`intake/interface/router.py` 的 `save_food_evidence` 寫入 `result_json`），名稱仍是 OCR。
- `GeminiUsage` 是每位會員每個台北日一列的計數器；全站上限由 `intake/infrastructure/quota.py` 的 `reserve()` 以 advisory lock（`LOCK_KEY`）保護，預設會員 20 次／日、全站 500 次／日。
- `Kitchenware` 見 2.3 與 2.6。

### 2.3 食譜

`Recipe` 是「某位會員的一次推薦或收藏結果」，`RecipeCatalog` 是共用的食譜資料庫（來源與授權資訊跟著資料）。評分以「菜名正規化後的 `preference_key`」為鍵，而不是 recipe id，所以同一道菜在不同次推薦共用一筆星等。

```mermaid
classDiagram
    class User {
        +BigInt id PK
    }
    class Ingredient {
        +BigInt id PK
    }
    class Kitchenware {
        kitchenware_catalog
        +BigInt id PK
        +Citext name UQ
        +Bool active
    }
    class Recommendation {
        recipe_recommendations
        +BigInt id PK
        +BigInt user_id FK
        +JSONB request_json
        +Str model NULL
        +Str prompt_version NULL
        +Str status
    }
    class Recipe {
        recipes
        +BigInt id PK
        +BigInt user_id FK
        +BigInt recommendation_id FK_NULL
        +Str title
        +Int servings
        +Int base_servings NULL
        +Str preference_key NULL
        +JSONB preference_features NULL
        +Int minutes NULL
        +Str difficulty
        +JSONB warnings NULL
    }
    class RecipeIngredient {
        recipe_ingredients
        +BigInt id PK
        +BigInt user_id FK
        +BigInt recipe_id FK
        +BigInt ingredient_id FK_NULL
        +Str name
        +Num quantity
        +Str unit
        +Bool available
    }
    class RecipeStep {
        recipe_steps
        +BigInt recipe_id PK_FK
        +Int step_no PK
        +Text instruction
    }
    class RecipeKitchenware {
        recipe_kitchenware
        +BigInt recipe_id PK_FK
        +BigInt kitchenware_id PK_FK
    }
    class CookingHistory {
        cooking_history
        +BigInt id PK
        +BigInt user_id FK
        +BigInt recipe_id FK
        +Str request_id UQ_with_user
        +Str request_hash
        +JSONB result_json
    }
    class RecipeRating {
        recipe_ratings
        +BigInt user_id PK_FK
        +Str preference_key PK
        +BigInt recipe_id FK
        +SmallInt stars
        +JSONB features
    }
    class RecipeCatalog {
        recipe_catalog
        +BigInt id PK
        +Str source
        +Str external_id
        +Str source_url
        +Str source_license
        +Str title
        +Str cuisine_tag
        +JSONB tags
        +JSONB ingredients
        +JSONB steps
        +JSONB required_kitchenware
    }
    User "1" --> "0..*" Recommendation : user_id
    Recommendation "1" --> "0..*" Recipe : recommendation_id
    User "1" --> "0..*" Recipe : user_id
    Recipe "1" --> "0..*" RecipeIngredient : recipe_id
    Ingredient "0..1" --> "0..*" RecipeIngredient : ingredient_id
    Recipe "1" --> "0..*" RecipeStep : recipe_id
    Recipe "1" --> "0..*" RecipeKitchenware : recipe_id
    Kitchenware "1" --> "0..*" RecipeKitchenware : kitchenware_id
    Recipe "1" --> "0..*" CookingHistory : composite user_id, recipe_id
    Recipe "1" --> "0..*" RecipeRating : composite user_id, recipe_id
```

- `RecipeCatalog` 沒有任何 FK；它與 `Recipe` 的關聯是「推薦時把 catalog 列複製成 `Recipe` 列」，由 `recipes/interface/router.py` 的 `save_recipe` / `catalog_rows` 完成。`(source, external_id)` 有唯一索引 `uq_recipe_catalog_source_external`。
- `CookingHistory` 以 `(user_id, request_id)` 唯一，達成「完成料理」的冪等；`request_hash` 用來偵測相同 `request_id` 卻不同內容。
- `RecipeRating` 的 `stars` 有 CHECK 1 到 5；`features` 存菜系與食材特徵，供偏好排序用（`recipes/application/preferences.py`）。
- `Recipe.base_servings` 為食譜資料庫的原始份量，外部（TheMealDB、網路搜尋）與 AI 生成食譜為 NULL，代表不換算份量（migration 0007）。

### 2.4 週菜單

```mermaid
classDiagram
    class User {
        +BigInt id PK
    }
    class WeeklyMealPlan {
        weekly_meal_plans
        +BigInt id PK
        +BigInt user_id FK
        +Str draft_signature UQ_NULL
        +Date week_start NULL
        +Num budget
        +SmallInt people
        +Str scope
        +Num estimated_total
        +JSONB days
        +JSONB purchases
        +Ts created_at
    }
    class WeeklyMealDay {
        weekly_meal_plan_days
        +BigInt plan_id PK_FK
        +SmallInt day PK
        +JSONB meal
    }
    User "1" --> "0..*" WeeklyMealPlan : user_id
    WeeklyMealPlan "1" --> "0..*" WeeklyMealDay : plan_id ON DELETE CASCADE
```

- 菜單內容同時存在兩處：`WeeklyMealPlan.days`（整週 JSONB）與 `WeeklyMealDay.meal`（逐日 JSONB，migration 0011 起用於單日換菜 `swap`）。見第 7 節。
- `draft_signature` 是草稿確認用的 HMAC（`weekly.signature()`，`m6-draft:` 前綴 + `JWT_SECRET_KEY`），唯一鍵讓同一份草稿不能重複確認。
- 週菜單內的每餐沒有獨立資料表；餐點內容（`title`、`ingredients`、`steps`、`tool`）全在 JSONB 中，前端型別見 6.2 的 `PlanDay`。

### 2.5 採買與報價

`ShoppingItem` 是會員私有的待買清單；`PriceComparison` 是所有會員共用的報價表，沒有任何 FK，管理者只能維護 `source_type = demo` 的合成報價。即時賣場價格（全聯、好市多等）不入庫，由純函式模組抓取並以檔案或記憶體快取。

```mermaid
classDiagram
    class User {
        +BigInt id PK
    }
    class ShoppingItem {
        shopping_items
        +BigInt id PK
        +BigInt user_id FK
        +Str name
        +Num quantity
        +Str unit
        +Bool checked
        +Ts created_at
        +Ts updated_at
    }
    class PriceComparison {
        price_comparisons
        +BigInt id PK
        +Str store
        +Str product_name
        +Num price
        +Str currency
        +Num package_quantity
        +Str unit
        +Str source_type
        +Str source_url NULL
        +Ts observed_at NULL
        +Str availability
    }
    class live_markets {
        <<module pricing.infrastructure.live_markets>>
        compare_cached name
        compare name
        fetch store name
        Cards HTMLParser
    }
    class price_cache {
        <<module pricing.infrastructure.price_cache>>
        live_prices
        refresh folder names
        read_cache folder
    }
    class amis {
        <<module pricing.infrastructure.amis>>
        refresh_report folder
        parse_report page today
    }
    User "1" --> "0..*" ShoppingItem : user_id
    PriceComparison <.. price_cache : 週菜單報價來源之一
    price_cache ..> live_markets : compare
    price_cache ..> amis : 批發行情
```

- `PriceComparison.source_type` 在資料庫是自由字串（預設 `demo`），驗證只在 `pricing/interface/schemas.py` 的 `DemoOffer`（`Literal["demo"]`）。
- `live_markets.compare_cached`（在 `pricing/infrastructure/live_markets.py`，經 `pricing.api` 對外）有 900 秒 TTL、最多 200 筆的程序內快取；`price_cache` 以 `M6_MARKET_CACHE` 指定的資料夾做檔案快取。
- `live_markets.Cards` 是 `HTMLParser` 子類別，是這組模組中唯一的 class。

### 2.6 其他：通知、廚具、營養

```mermaid
classDiagram
    class User {
        +BigInt id PK
    }
    class Ingredient {
        +BigInt id PK
    }
    class Notification {
        notifications
        +BigInt id PK
        +BigInt user_id FK
        +BigInt ingredient_id FK
        +Str type
        +Str message
        +Bool read
        +Date expiry_date
        +Ts created_at
    }
    class Kitchenware {
        kitchenware_catalog
        +BigInt id PK
        +Citext name UQ
        +Bool active
    }
    class UserKitchenware {
        user_kitchenware
        +BigInt user_id PK_FK
        +BigInt kitchenware_id PK_FK
        +Ts created_at
    }
    class FoodNutrition {
        food_nutrition
        +Str id PK
        +Str name
        +Text aliases
        +Num energy NULL
        +Num protein NULL
        +Num carbs NULL
        +Num fat NULL
        +Num sugar NULL
        +Num sodium NULL
        +Num fiber NULL
        +Str source_url
        +Str source_version
    }
    User "1" --> "0..*" Notification : user_id
    Ingredient "1" --> "0..*" Notification : ingredient_id
    User "1" --> "0..*" UserKitchenware : user_id
    Kitchenware "1" --> "0..*" UserKitchenware : kitchenware_id
```

- `FoodNutrition` 是獨立的唯讀參考資料（衛福部食藥署資料集匯入），與其他表沒有任何外鍵，主鍵是字串，不是 BigInt。
- `Notification.type` 值：`expired`、`expiring`；通知由 `notifications/rules.py` 依庫存效期計算後寫入。
- `UserKitchenware` 的 owned 切換由 `household/kitchenware.py` 以 `household/schemas.py` 的 `Ownership` 請求處理。

### 2.7 ER 總覽（僅表名與關係）

這張圖包含全部 33 張表（32 張 ORM + `ingredient_usage_logs`），不含欄位。`||--o{` 為「一對多」，`|o--o{` 為「零或一對多」。

```mermaid
erDiagram
    users ||--o{ user_sessions : has
    users ||--o{ password_resets : has
    users ||--o| family_settings : has
    users ||--o{ family_members : has
    family_members ||--o{ member_food_restrictions : has
    admins ||--o{ admin_sessions : has
    admins |o--o{ admin_logs : writes
    users ||--o{ ingredients : owns
    food_catalog |o--o{ ingredients : classifies
    food_catalog ||--o{ food_catalog_categories : has
    food_categories ||--o{ food_catalog_categories : has
    ingredients ||--o{ ingredient_categories : has
    food_categories ||--o{ ingredient_categories : has
    ingredients ||--o{ ingredient_usage_logs : logs
    cooking_history |o--o{ ingredient_usage_logs : caused_by
    users ||--o{ ocr_records : has
    users ||--o{ gemini_usage : counts
    users ||--o{ recipe_recommendations : requests
    recipe_recommendations |o--o{ recipes : yields
    users ||--o{ recipes : owns
    recipes ||--o{ recipe_ingredients : has
    ingredients |o--o{ recipe_ingredients : matches
    recipes ||--o{ recipe_steps : has
    recipes ||--o{ recipe_kitchenware : needs
    kitchenware_catalog ||--o{ recipe_kitchenware : used_by
    recipes ||--o{ cooking_history : completed_as
    recipes ||--o{ recipe_ratings : rated_as
    users ||--o{ recipe_ratings : gives
    users ||--o{ user_kitchenware : owns
    kitchenware_catalog ||--o{ user_kitchenware : owned_by
    users ||--o{ notifications : receives
    ingredients ||--o{ notifications : triggers
    users ||--o{ shopping_items : owns
    users ||--o{ weekly_meal_plans : owns
    weekly_meal_plans ||--o{ weekly_meal_plan_days : has
    recipe_catalog
    price_comparisons
    food_nutrition
```

沒有任何 FK 的獨立表：`recipe_catalog`、`price_comparisons`、`food_nutrition`（共用參考資料），以及兩個主檔 `food_categories`、`kitchenware_catalog` 只被子表參照。

### 2.8 `inventory` 的領域模型（非 ORM）

`inventory` 是唯一做完整 DDD 的 context。聚合 `StockBatch` 是不依賴 SQLAlchemy 的 dataclass，持久化用的 `Ingredient`（2.2）只出現在 `infrastructure/`，兩者由 `mapper` 轉換。`tests/test_inventory_domain.py` 的 16 個測試完全不連資料庫。

```mermaid
classDiagram
    class StockBatch {
        <<aggregate root, dataclass>>
        +int owner_id
        +int id
        +str name
        +int catalog_id
        +str storage
        +str stock_status
        +date purchase_date
        +date expiry_date
        +str expiry_source
        +list category_ids
        +list events
        +change_status new cooking_id log_noop
        +edit values
        +replace_categories ids when
        +discard when
        +pull_events
    }
    class StockStatusChanged {
        <<domain event, frozen>>
        +int owner_id
        +int batch_id
        +str before
        +str after
        +int cooking_id
    }
    class DomainError {
        <<kernel.errors>>
        +int status
        +str code
        +str message
    }
    class BatchNotFound {
        status 404
    }
    class DepletedCannotRestock
    class EstimateOutOfRange
    class UnknownCatalogEntry
    class UnknownOrInactiveCategory
    class factory {
        <<module domain.factory>>
        register
        check_references
    }
    class expiry {
        <<module domain.expiry>>
        parse_shelf_life
        expiry_status
        estimate_expiry
    }
    class FoodKnowledge {
        <<Protocol, port>>
        +labels
        +normalize name
        +canonical name
        +food_for name
    }
    class ReferenceCatalog {
        <<Protocol, port>>
        +catalog_exists catalog_id
        +category_state category_id
    }
    class StockBatchRepository {
        <<Protocol, port>>
        +get owner_id batch_id for_update
        +remaining owner_id include_expired today
        +add batch
        +save batch
    }
    class SqlStockBatchRepository {
        +get
        +remaining
        +expiring
        +labelled_in_window
        +names_expiring_between
        +add
        +save
    }
    class FoodKnowledgeAdapter
    class ReferenceCatalogAdapter
    class Services {
        <<dataclass, frozen>>
        +repo
        +knowledge
        +refs
    }
    class mapper {
        <<module infrastructure.mapper>>
        to_domain
        new_row
        apply
        sync
    }
    class Ingredient {
        <<ORM, table ingredients>>
    }
    class use_cases {
        <<module application.use_cases>>
        add_batch
        estimate
        consume
        patch_batch
        delete_batch
        lock_batch
        record_cooking_use
    }

    DomainError <|-- BatchNotFound
    DomainError <|-- DepletedCannotRestock
    DomainError <|-- EstimateOutOfRange
    DomainError <|-- UnknownCatalogEntry
    DomainError <|-- UnknownOrInactiveCategory
    StockBatch "1" *-- "0..*" StockStatusChanged : events
    StockBatch ..> DepletedCannotRestock : change_status raises
    factory ..> StockBatch : creates
    factory ..> FoodKnowledge
    factory ..> ReferenceCatalog
    factory ..> EstimateOutOfRange
    factory ..> UnknownCatalogEntry
    factory ..> UnknownOrInactiveCategory
    expiry ..> FoodKnowledge
    StockBatchRepository ..> StockBatch
    StockBatchRepository <|.. SqlStockBatchRepository
    FoodKnowledge <|.. FoodKnowledgeAdapter
    ReferenceCatalog <|.. ReferenceCatalogAdapter
    SqlStockBatchRepository ..> mapper
    SqlStockBatchRepository ..> StockStatusChanged : writes ingredient_usage_logs
    mapper ..> StockBatch
    mapper ..> Ingredient
    Services o-- SqlStockBatchRepository : repo
    Services o-- FoodKnowledgeAdapter : knowledge
    Services o-- ReferenceCatalogAdapter : refs
    use_cases ..> Services
    use_cases ..> factory
    use_cases ..> StockBatch
    use_cases ..> BatchNotFound
```

用例與對外介面：

| 項目 | 位置 | 說明 |
|---|---|---|
| 用例 | `inventory/application/use_cases.py` | 每個函式明確接收 `services`（repository、knowledge、refs），測試可換成假物件；交易由呼叫者持有（請求的 `authorized` 區塊），用例只 flush |
| 組裝點 | `inventory/infrastructure/wiring.py` | `services(session)` 回傳 `Services`，router 與 `api.py` 共用 |
| 讀取側 | `inventory/infrastructure/read_queries.py` | 清單、儀表板、即將到期是純讀取，直接投影，不經聚合；`pending_shopping_count` 仍是對 `shopping_items` 的跨 context SQL（TODO） |
| HTTP | `inventory/interface/router.py` | 11 個端點；`PATCH` 與 `consume` 對「已用完不可恢復」的狀態碼不同（400 與 409），由用例轉換，維持舊行為 |
| 對外公開面 | `inventory/api.py` | `add_batch`、`remaining_batches`、`expiring_batches`、`labelled_batches`、`names_expiring_between`、`lock_batch`、`record_cooking_use`、`present`、`estimate_expiry`，另轉出 `Storage`、`Stock`、`ExpirySource`、`IngredientFields` 給其他 context 的 schemas 使用 |

聚合保護的不變條件：已用完（`depleted`）不能回到 `remaining`（要新增一批）；每次狀態變更都累積一個 `StockStatusChanged`，`SqlStockBatchRepository.save` 在同一交易把它寫成 `ingredient_usage_logs` 的一列（`log_noop=True` 時，狀態沒變也記錄，煮菜用到食材的情況）；軟刪除的批次不參與任何查詢（由 repository 篩選）。

---

## 3. Pydantic 請求與驗證模型

整個後端沒有使用 `response_model`；回應都是手工組成的 `dict`，由 `kernel/envelope.py` 的 `ok()` 包成 `{"success": true, "data": ...}`。因此 Pydantic 只出現在「請求輸入」與「不可信的 LLM 輸出」。

基底類別有兩個，行為不同：

| 基底 | 位置 | 設定 | 使用者 |
|---|---|---|---|
| `APIModel` | `backend/identity/schemas.py` | `extra="ignore"`、`strict=True` | 登入、註冊、密碼等身分請求 |
| `StrictBody` | `backend/kernel/schemas.py` | `extra="forbid"`、`strict=True`，並在 `mode="before"` 拒絕含 NUL 的字串 | 其他所有領域 |

PATCH 的共同慣例：以 `model_fields_set` 判斷「有傳哪些欄位」，已傳欄位不得為 `null`，且 PATCH 不可為空（`nonempty` validator）。

### 3.1 身分、家庭與通知

```mermaid
classDiagram
    class APIModel {
        <<base, extra ignore>>
    }
    class StrictBody {
        <<base, extra forbid>>
    }
    class ForgotPassword {
        +Email email
        valid_email lowercases
    }
    class Login {
        +Password password
    }
    class Register {
        +Name display_name
    }
    class ResetPassword {
        +Str reset_token
        +Password new_password
    }
    class UserUpdate {
        +Name display_name
    }
    class ChangePassword {
        +Password current_password
        +Password new_password
    }
    class AdminLogin {
        +Name username
        +Str password
    }
    class FamilySettingsInput {
        +Int servings 1 to 12
    }
    class FamilyFields {
        +Name name
        +Str notes
        +list allergens
        +list avoid_foods
        +list dislikes
        normalize_restrictions dedupe
        reject_nulls
    }
    class MemberCreate {
        +Name name required
    }
    class MemberPatch {
        nonempty
    }
    class NotificationUpdate {
        +Bool read
    }
    APIModel <|-- ForgotPassword
    ForgotPassword <|-- Login
    Login <|-- Register
    APIModel <|-- ResetPassword
    APIModel <|-- UserUpdate
    APIModel <|-- ChangePassword
    APIModel <|-- AdminLogin
    StrictBody <|-- FamilySettingsInput
    StrictBody <|-- FamilyFields
    FamilyFields <|-- MemberCreate
    FamilyFields <|-- MemberPatch
    StrictBody <|-- NotificationUpdate
```

| 模型 | 使用的 router | 端點（前綴 `/api/v1`） |
|---|---|---|
| `Register` | `identity/router.py` | `POST /auth/register` |
| `Login` | `identity/router.py` | `POST /auth/login` |
| `ForgotPassword`、`ResetPassword` | `identity/router.py` | `POST /auth/forgot-password`、`/auth/reset-password` |
| `UserUpdate`、`ChangePassword` | `identity/router.py` | `PATCH /users/me`、`/users/me/password` |
| `AdminLogin` | `identity/router.py` | `POST /admin/login` |
| `FamilySettingsInput` | `household/router.py` | `PUT` 家庭設定 |
| `MemberCreate`、`MemberPatch` | `household/router.py` | 家庭成員新增與修改 |
| `NotificationUpdate` | `notifications/router.py` | 通知已讀切換 |

實際路徑與 HTTP 方法請以 [api-map.md](./api-map.md) 為準。

### 3.2 食材、主檔與照片入庫

```mermaid
classDiagram
    class StrictBody {
        <<base, extra forbid>>
    }
    class IngredientFields {
        +FoodName name
        +Storage storage
        +ID catalog_id
        +list category_ids
        +date purchase_date
        +date expiry_date
        +date opened_date
        +ExpirySource expiry_source
        +Stock stock_status
        +Str notes
        +Str shelf_life
        parse_date YYYY-MM-DD
        unique_categories
    }
    class IngredientCreate {
        +FoodName name required
        +Storage storage required
    }
    class IngredientPatch {
        +False review_pending
        nonempty
    }
    class PhotoIntakeItem {
        +FoodName name
        +Storage storage NULL
        +list category_ids
        +date purchase_date required
        +Bool estimate_expiry
    }
    class PhotoIntakeBatch {
        +list items 1 to 6
    }
    class Consume {
        +Stock stock_status
    }
    class Estimate {
        +FoodName name
        +date purchase_date
        +date opened_date
    }
    class MasterCreate {
        +MasterName name
    }
    class MasterPatch {
        +MasterName name
        +Bool active
    }
    class Ownership {
        +Bool owned
    }
    StrictBody <|-- IngredientFields
    IngredientFields <|-- IngredientCreate
    IngredientFields <|-- IngredientPatch
    StrictBody <|-- PhotoIntakeItem
    StrictBody <|-- PhotoIntakeBatch
    StrictBody <|-- Consume
    StrictBody <|-- Estimate
    StrictBody <|-- MasterCreate
    StrictBody <|-- MasterPatch
    StrictBody <|-- Ownership
    PhotoIntakeBatch o-- PhotoIntakeItem : items
```

| 模型 | 使用的 router |
|---|---|
| `IngredientCreate`、`IngredientPatch`、`Consume`、`Estimate`（`inventory/interface/schemas.py`） | `inventory/interface/router.py` |
| `PhotoIntakeBatch`（`intake/interface/schemas.py`） | `intake/interface/router.py` |
| `MasterCreate`、`MasterPatch`（`kernel/schemas.py`）、`Ownership`（`household/schemas.py`） | `household/kitchenware.py`、`food_knowledge/interface/admin_router.py` |

- 共用型別已拆開：`StrictBody`、`ID`、`FoodName`、`Unit` 在 `kernel/schemas.py`；`Storage`、`Stock`、`ExpirySource`、`Status` 仍在 `inventory/interface/schemas.py`，由 `inventory/api.py` 轉出給 `recipes`、`shopping` 的 schemas 使用。
- `IngredientPatch.review_pending` 只接受 `False`：照片入庫產生的待確認旗標，只能由使用者明確清除。
- 辨識端點 `POST /ingredients/recognize` 的請求是 multipart 檔案，沒有 Pydantic 模型；驗證在 `m2/team_recognition.py` 的 `_validate_image` 與 `intake/infrastructure/image_rules.py` 的 `clean_image`。

### 3.3 食譜推薦、對話與 LLM 輸出

```mermaid
classDiagram
    class StrictBody {
        <<base, extra forbid>>
    }
    class RecipeRequest {
        +list ingredient_ids
        +ID primary_ingredient_id
        +list kitchenware_ids
        +list member_ids
        +Int servings 1 to 12
        +Bool exclude_dislikes
        +Bool allow_missing
        +Bool prioritize_expiring
        +Bool low_oil_low_salt
        +Int count 1 to 10
        +Bool apply_preferences
        +Str difficulty
        +list exclude_titles
        unique ids
    }
    class ChatRequest {
        +Str message
        +list history max 5
        +list diets
        known_diets
    }
    class Consumption {
        +ID ingredient_id
        +Stock stock_status
    }
    class CompleteRecipe {
        +list consumptions
        +Str request_id UUID
        unique ingredient ids
    }
    class RecipeRatingInput {
        +Int stars 1 to 5
    }
    class Candidate {
        +Str title
        +Difficulty difficulty
        +Int minutes
        +list ingredients
        +list steps
        +list kitchenware_ids
        +list warnings
    }
    class CandidateIngredient {
        +FoodName name
        +Decimal quantity
        +Str unit
    }
    class LLMPicks {
        +list picks 1 to 30
    }
    class Pick {
        +Int index
        +Any reason
    }
    class Wish {
        +Literal intent
        +list keywords_zh
        +list styles
        +list keywords_en
        +Int max_minutes
        +list avoid
        +list diets
    }
    class Translation {
        +Str title
        +list steps
    }
    StrictBody <|-- RecipeRequest
    RecipeRequest <|-- ChatRequest
    StrictBody <|-- Consumption
    StrictBody <|-- CompleteRecipe
    StrictBody <|-- RecipeRatingInput
    StrictBody <|-- Candidate
    StrictBody <|-- CandidateIngredient
    CompleteRecipe o-- Consumption : consumptions
    Candidate o-- CandidateIngredient : ingredients
    LLMPicks o-- Pick : picks
```

| 模型 | 位置 | 角色 | 使用者 |
|---|---|---|---|
| `RecipeRequest` | `recipes/interface/schemas.py` | 請求 | `recipes/interface/router.py` 推薦端點 |
| `ChatRequest` | `recipes/interface/schemas.py` | 請求（繼承 `RecipeRequest`） | `recipes/interface/router.py` 對話端點 |
| `CompleteRecipe`、`Consumption` | `recipes/interface/schemas.py` | 請求 | `recipes/interface/router.py` 完成料理 |
| `RecipeRatingInput` | `recipes/interface/schemas.py` | 請求 | `recipes/interface/router.py`、`meal_planning/interface/router.py`（兩處共用） |
| `Candidate`、`CandidateIngredient` | `recipes/interface/schemas.py` | 驗證 LLM 或外部來源的食譜 | `recipes/domain/rules.py` 內部呼叫 `Candidate.model_validate` |
| `LLMPicks`、`Pick` | `recipes/application/rerank.py` | 驗證 LLM 重排結果（`extra="forbid"`） | `recipes/application/rerank.py` |
| `Wish` | `recipes/application/chat.py` | 驗證 LLM 解析對話的結果；同時以 `model_json_schema()` 當 Ollama 的輸出格式 | `recipes/application/chat.py` |
| `Translation` | `recipes/application/translate.py` | 驗證 LLM 翻譯結果 | `recipes/application/translate.py` |

注意：後三者（`LLMPicks`、`Wish`、`Translation`）直接繼承 `pydantic.BaseModel`，不是 `StrictBody`；這是「不可信模型輸出」專用的驗證，不是 HTTP 請求。

### 3.4 採買、報價與週菜單

```mermaid
classDiagram
    class StrictBody {
        <<base, extra forbid>>
    }
    class ShoppingFields {
        +FoodName name
        +Decimal quantity
        +Unit unit
        +Bool checked
        reject_nulls
    }
    class ShoppingInput {
        +name quantity unit required
        +Bool checked default false
    }
    class ShoppingPatch {
        nonempty
    }
    class ConfirmedItems {
        +list items 1 to 100
        pending_only
    }
    class ShoppingFromRecipe {
        +ID recipe_id
    }
    class RestockLine {
        +ID item_id
        +FoodName name
        +Storage storage
        +date purchase_date
        +date expiry_date
        +ExpirySource expiry_source
    }
    class RestockInput {
        +list items 1 to 100
        +list remove_pending
        distinct ids
    }
    class DemoOffer {
        +Literal store 5 stores
        +FoodName product_name
        +Decimal price
        +Decimal package_quantity
        +Unit unit
        +Literal source_type demo
    }
    class PriceOffersInput {
        +list offers max 500
        unique key
    }
    class MealPlanInput {
        +Decimal budget 1 to 1000000
        +Int people 1 to 12
    }
    class PreferencePreviewInput {
        +Int people
    }
    class Draft {
        +Str week_start Monday
        +Bool exclude
        +Bool preferences
    }
    class Confirmation {
        +Str snapshot
        +Str signature hex64
    }
    class Swap {
        +Int day 1 to 7
    }
    StrictBody <|-- ShoppingFields
    ShoppingFields <|-- ShoppingInput
    ShoppingFields <|-- ShoppingPatch
    StrictBody <|-- ConfirmedItems
    ConfirmedItems <|-- ShoppingFromRecipe
    StrictBody <|-- RestockLine
    StrictBody <|-- RestockInput
    StrictBody <|-- DemoOffer
    StrictBody <|-- PriceOffersInput
    StrictBody <|-- MealPlanInput
    StrictBody <|-- PreferencePreviewInput
    MealPlanInput <|-- Draft
    StrictBody <|-- Confirmation
    Confirmation <|-- Swap
    ConfirmedItems o-- ShoppingInput : items
    RestockInput o-- RestockLine : items
    PriceOffersInput o-- DemoOffer : offers
```

| 模型 | 位置 | 使用的 router |
|---|---|---|
| `ShoppingInput`、`ShoppingPatch`、`ShoppingFromRecipe` | `shopping/schemas.py` | `shopping/router.py` |
| `RestockInput`、`RestockLine`、`ShoppingInput` | `shopping/schemas.py` | `shopping/actions.py`（補貨入庫） |
| `ConfirmedItems` | `shopping/schemas.py` | `meal_planning/interface/router.py`（菜單轉採買，經 `shopping.api`） |
| `PriceOffersInput`、`DemoOffer` | `pricing/interface/schemas.py` | `pricing/interface/router.py`（管理者維護） |
| `MealPlanInput`、`PreferencePreviewInput` | `meal_planning/interface/schemas.py` | `meal_planning/interface/router.py` |
| `Draft`、`Confirmation`、`Swap` | `meal_planning/interface/draft_router.py`（定義在 router 同檔） | `draft_router.py`，再由 `meal_planning/interface/router.py` 以 `router.include_router` 掛入 |

- `Draft`、`Confirmation`、`Swap` 與其餘請求模型不同：它們定義在 router 檔案內，而非 `schemas.py`。
- `decimal_number()`（`kernel/numbers.py`）是數量驗證的共用函式：拒絕自動四捨五入，數值需為正且精度符合欄位（數量 3 位、價格 2 位）。

---

## 4. 後端執行期物件

### 4.1 App factory 與 `app.state`

`main.create_app()` 建立 FastAPI 並把四個長壽命物件掛在 `app.state`。這些物件都是「單一程序」的記憶體狀態，多 worker 時各自獨立（`Monitor.snapshot()` 的 `scope` 固定回報 `single_process`）。

```mermaid
classDiagram
    class FastAPI {
        +state monitor
        +state database_probe
        +state limiter
        +state m2_food
        +include_router
        +add_middleware
        +exception_handler
    }
    class Monitor {
        -Lock _lock
        -deque _recent maxlen 20
        -deque _sample maxlen 256
        -dict _classes
        -dict _services
        +request event
        +service name outcome duration_ms request_id
        +snapshot
    }
    class DatabaseProbe {
        -Lock _lock
        -str _state
        -float _checked
        +check
    }
    class Limiter {
        +OrderedDict buckets
        +Lock lock
        +consume bucket limit window
    }
    class M2FoodService {
        <<callable from build_service>>
        +bool billable
        +call source consent mode
    }
    class ObservabilityMiddleware {
        <<ASGI>>
        +app
        +monitor
        +call scope receive send
    }
    class ResponseSafetyMiddleware {
        <<ASGI>>
        +app
        +call scope receive send
    }
    class CORSMiddleware {
        <<only if FRESHCHEF_PAGES_ORIGIN>>
    }
    class observe_service {
        <<contextmanager>>
        name ai_text ai_vision smtp
    }
    class CURRENT {
        <<ContextVar>>
        monitor and request_id
    }
    class ops_router {
        <<module>>
        health live ready
        system_status
    }
    class rate {
        <<function in kernel.ratelimit>>
        request action identity limit status
    }
    FastAPI "1" *-- "1" Monitor : state.monitor
    FastAPI "1" *-- "1" DatabaseProbe : state.database_probe
    FastAPI "1" *-- "1" Limiter : state.limiter
    FastAPI "1" *-- "1" M2FoodService : state.m2_food
    FastAPI "1" o-- "1" ObservabilityMiddleware : add_middleware
    FastAPI "1" o-- "1" ResponseSafetyMiddleware : add_middleware
    FastAPI "1" o-- "0..1" CORSMiddleware : add_middleware
    ObservabilityMiddleware --> Monitor : monitor.request
    ObservabilityMiddleware ..> CURRENT : set and reset
    observe_service ..> CURRENT : get
    observe_service ..> Monitor : monitor.service
    ops_router ..> Monitor : snapshot
    ops_router ..> DatabaseProbe : check
    rate ..> Limiter : request.app.state.limiter
```

建構順序（`backend/main.py`）：

1. `ResponseSafetyMiddleware` 先加入（最內層）。
2. 建立 `Monitor`、`DatabaseProbe`，再加入 `ObservabilityMiddleware(monitor=...)`（在 Safety 外層）。
3. 建立 `Limiter`、`m2_food`（`intake/infrastructure/m2_acl.py` 的 `build_service()`，測試可用 `create_app(m2_service=...)` 注入假服務）。
4. 依序 `include_router`（共 15 個）：`ops`、`identity`（auth）、`identity`（avatar）、`intake`、`inventory`、`household`（kitchenware）、`food_knowledge`（分類管理端）、`household`（family）、`notifications`、`recipes`、`shopping`、`shopping`（actions）、`pricing`、`nutrition`、`meal_planning`（內含草稿 router）。順序即路由註冊順序，由 `tests/test_api_snapshot.py` 鎖定。
5. 註冊五個 exception handler：`APIError`、`DomainError`（與 `APIError` 同一個錯誤信封）、`RequestValidationError`（改回 400，不是 FastAPI 預設的 422）、`HTTPException`、`Exception`。
6. 模組載入時，若 `FRESHCHEF_PAGES_ORIGIN` 有設，最後才加入 `CORSMiddleware`（最外層）。

### 4.2 Middleware 順序與一個請求經過的物件

```mermaid
flowchart LR
    client([Client]) --> cors["CORSMiddleware<br/>(optional, outermost)"]
    cors --> obs["ObservabilityMiddleware<br/>request_id, CURRENT, Monitor.request"]
    obs --> safe["ResponseSafetyMiddleware<br/>8 MiB body cap, security headers"]
    safe --> exc["Exception handlers<br/>APIError, validation 400, 500"]
    exc --> route["Router function"]
    route --> dep["Depends: require role<br/>-> Claims"]
    dep --> auth["authorized claims<br/>transaction + DB session check"]
    auth --> db[("PostgreSQL")]
```

- `ObservabilityMiddleware` 的 `try/except` 在最外層補一個 500 回應，並確保回應一定帶 `X-Request-ID`；已送出 response start 後才失敗的請求記為 `stream_failed`。
- `ResponseSafetyMiddleware` 只攔截 `/api/` 的寫入方法（POST、PUT、PATCH、DELETE），把 body 讀完並檢查 `Content-Length` 與實際長度，再以 `replay()` 把 body 還給下游。
- `Monitor` 只記固定欄位（路由範本、狀態類別、耗時），不記 URL、query、header、body、IP、例外文字或使用者身分；`/api/v1/health*` 與 `/api/v1/admin/system-status` 不列入統計。

### 4.3 驗證與錯誤：`Claims`、`APIError`、`authorized`

```mermaid
classDiagram
    class Claims {
        <<dataclass, frozen>>
        +str role
        +int ident
        +str token_hash
    }
    class APIError {
        <<Exception, kernel.errors>>
        +int status
        +str code
        +str message
    }
    class DomainError {
        <<Exception, kernel.errors>>
        +int status
        +str code
        +str message
    }
    class security {
        <<module kernel.security>>
        TTL 3600
        key
        digest value
        require role -> dependency
        invalid message
        unauthorized
    }
    class deps {
        <<module kernel.deps>>
        Member = Claims via require user
        Admin = Claims via require admin
        Ident Path 1..2^63
        days_value
    }
    class envelope {
        <<module kernel.envelope>>
        ok data
        message text
        utc value
    }
    class identity_service {
        <<module identity.service>>
        ROLES
        issue session role principal_id
        authorized claims -> context manager
        audit session ident actor action result detail
        user_data user
    }
    class User
    class Admin
    class UserSession
    class AdminSession
    class AdminLog
    security ..> Claims : creates
    security ..> APIError : fail raises
    deps ..> security : require
    deps ..> Claims : Annotated type
    identity_service ..> security : key digest now
    identity_service ..> Claims : authorized takes
    identity_service ..> User : ROLES user
    identity_service ..> Admin : ROLES admin
    identity_service ..> UserSession : token_hash check
    identity_service ..> AdminSession : token_hash check
    identity_service ..> AdminLog : audit adds
```

- `APIError` 與 `DomainError` 都定義在 `kernel/errors.py`（不依賴資料庫）。`APIError` 是 HTTP 層的錯誤；`DomainError`（帶 `status` 與 `code`）是 domain 層的規則違反（例如 `inventory` 的 `BatchNotFound`），由 `main.py` 的全域 handler 轉成同一個錯誤信封。`kernel/security.py` 為了舊呼叫者仍重新匯出 `APIError` 與 `fail`。
- 一般 router 的寫法：`claims: Member`（`kernel/deps.py`）取得 `Claims`，再 `with authorized(claims) as (session, row, active):`（`identity/service.py`，其他 context 經 `identity.api` 取得）在單一交易內鎖定主體列（`FOR UPDATE`）並驗證會話仍有效。
- JWT 內含 `sub`、`role`、`jti`、`iat`、`exp`、`iss=freshchef-api`、`aud=freshchef-user|admin`；`require(role)` 驗完簽章後，角色與 `role` 不符回 403。`kernel/security.py` 不碰資料庫，會話回查在 `identity/service.py`。
- 資料庫交易由 `kernel/db.py` 的 `transaction()` 提供：每個請求獨立 `Session`，`engine()` 以 `lru_cache` 懶建立。

### 4.4 M2 照片辨識

`intake/interface/router.py`（router）→ `app.state.m2_food`（`intake/infrastructure/m2_acl.py` 的 `build_service()` 回傳的閉包）→ `m2.team_recognition.TeamRecognition`。`m2/` 套件是「凍結」的團隊程式碼（見 `backend/m2/README.md` 與 `MANIFEST.sha256`），宿主 `m2_acl.py`（intake 的 ACL）負責注入金鑰、模型、傳輸與主檔查詢。

```mermaid
classDiagram
    class recognition_router {
        <<module intake.interface.router>>
        recognize POST ingredients/recognize
        process
        within_quota
        save_food_evidence
    }
    class m2_acl {
        <<module>>
        build_service api_key model transport
        lookup_catalog name
    }
    class TeamRecognition {
        +IntakeAdapter adapter
        +adapt report lookup_catalog
        +recognize_food source authorize ledger transport api_key
    }
    class IntakeAdapter {
        +adapt_record record variant
        +add_display_names recognition
    }
    class TeamRecognitionResult {
        <<dataclass, frozen>>
        +int status_code
        +dict body
        +dict evidence
    }
    class CatalogMatch {
        <<dataclass, frozen>>
        +int catalog_id
        +tuple category_ids
    }
    class FoodRecognitionService {
        <<dataclass, frozen, tests only>>
        +bool enabled
        +authorize
        +ledger
        +transport
        +lookup_catalog
    }
    class Ledger {
        <<Protocol>>
        reserve request_id fingerprint channel retry
        settle request_id report
    }
    class Transport {
        <<Protocol>>
        call url payload headers timings
    }
    class gemini_e_core {
        <<module>>
        infer source authorize transport api_key model
        post_gemini_json
        gemini_endpoint model
        UNIFIED_INTAKE_PROMPT
    }
    class intake_quota {
        <<module>>
        reserve session user_id day
    }
    class GeminiUsage
    class OCRRecord
    recognition_router ..> m2_acl : app.state.m2_food
    recognition_router ..> intake_quota : within_quota
    recognition_router ..> OCRRecord : evidence
    intake_quota ..> GeminiUsage : increments
    m2_acl ..> TeamRecognition : adapt
    m2_acl ..> gemini_e_core : infer
    m2_acl ..> CatalogMatch : lookup_catalog
    TeamRecognition *-- IntakeAdapter
    TeamRecognition ..> TeamRecognitionResult : returns
    TeamRecognition ..> gemini_e_core : recognize_food
    FoodRecognitionService ..> TeamRecognition
    FoodRecognitionService o-- Ledger
    FoodRecognitionService o-- Transport
    gemini_e_core ..> Transport
    gemini_e_core ..> Ledger
```

- 正式路徑只用 `m2_acl.build_service()`；`FoodRecognitionService` 與 `team_recognition.create_router()` 只在 `backend/m2/tests/` 內使用（團隊交付時的獨立測試宿主），正式的 `intake/interface/router.py` 不經過它們。
- 收據（`mode="receipt"`）與食物照片共用 `infer`，差別在 `prepare_image`：收據走 `_prepare_receipt`（長邊 2400、JPEG 92），食物走 `camera_image.prepare_mobile_image`。
- 配額只在「這次呼叫確實會打到 Gemini」（`recognize.billable` 為真且使用者已同意）時才預留，並且在外部呼叫之前就提交，避免持鎖等待 Gemini（`intake/interface/router.py` 的 `within_quota`，配額邏輯在 `intake/infrastructure/quota.py`）。

### 4.5 可注入的 Protocol 與實作

服務層只依賴 Protocol；組裝層（`get_llm_client` 等 `get_*` 工廠）才讀環境變數，並以 `Depends` 注入。測試用 `app.dependency_overrides` 換成假物件。`recipes/interface/router.py` 的推薦與對話端點一次注入五個。

```mermaid
classDiagram
    class LLMClient {
        <<Protocol>>
        +str name
        +chat_json system user
    }
    class OllamaLLMClient {
        +str base_url
        +str model
        +float timeout
        +chat_json system user
    }
    class GeminiLLMClient {
        +str api_key
        +str model
        +float timeout
        +chat_json system user
    }
    class FallbackLLMClient {
        +list clients
        +float cooldown
        +str name
        +chat_json system user
    }
    class LLMError {
        <<Exception>>
        +bool busy
    }
    class RecipeSource {
        <<Protocol>>
        search ingredient_names
        search_names words
    }
    class MealDbRecipeSource {
        TheMealDB
    }
    class WebSource {
        <<Protocol>>
        search ingredient_names
        search_dishes words
    }
    class WebRecipeSource {
        Tavily plus Gemini or Ollama
        +search ingredient_names
        +search_dishes words
    }
    class Clock {
        <<Protocol>>
        today
    }
    class TaiwanClock
    class FixedClock {
        +date day
    }
    class PreferenceReader {
        <<Protocol>>
        load session user_id
    }
    class StoredPreferences
    class NoPreferences
    class Preferences {
        <<dataclass, frozen>>
        +frozenset cuisines
        +dict stars
        star hidden rank reason
    }
    class RatingPreferences
    class PreferenceProfile {
        +score key features
    }
    class WeeklyProfile {
        +set blocked_titles
        +bool enabled
    }
    LLMClient <|.. OllamaLLMClient
    LLMClient <|.. GeminiLLMClient
    LLMClient <|.. FallbackLLMClient
    FallbackLLMClient o-- LLMClient : clients
    LLMClient ..> LLMError : raises
    RecipeSource <|.. MealDbRecipeSource
    WebSource <|.. WebRecipeSource
    WebRecipeSource o-- LLMClient : local fallback
    Clock <|.. TaiwanClock
    Clock <|.. FixedClock
    PreferenceReader <|.. StoredPreferences
    PreferenceReader <|.. NoPreferences
    Preferences <|-- RatingPreferences
    RatingPreferences o-- PreferenceProfile
    PreferenceProfile <|-- WeeklyProfile
    StoredPreferences ..> RatingPreferences : creates
```

| Protocol | 工廠（讀環境變數） | 位置 | 備註 |
|---|---|---|---|
| `LLMClient` | `get_llm_client()` | `integrations/llm/client.py` | Gemini（可多個型號）在前、Ollama 在後；都沒設定回 `None`，推薦改走規則排序 |
| `RecipeSource` | `get_recipe_source()` | `recipes/infrastructure/mealdb_source.py` | TheMealDB；未啟用回 `None` |
| `WebSource` | `get_web_recipe_source()` | `recipes/infrastructure/web_recipes.py` | 需 Tavily 與 Gemini 或本機 LLM |
| `Clock` | `get_clock()` | `kernel/clock.py` | 台灣時間（UTC+8） |
| `PreferenceReader` | `get_preference_reader()` | `recipes/application/preferences.py` | 讀會員星等，產生排序與隱藏規則 |

- `FallbackLLMClient` 的 `name` 會在成功後改成「實際回答的模型名稱」，推薦記錄（`Recommendation.model`）存的是這個名稱。
- LLM 回 429、503 或逾時時（`LLMError.busy=True`），該模型冷卻 300 秒；冷卻狀態是模組層級的 `_cooling` 字典（跨請求共用、程序內）。
- `integrations/llm/openai_compat.py` 是另一套較舊的單次呼叫工具（OpenAI-compatible `generate`），目前由 `ops/router.py`（設定狀態檢查）使用；`NoRedirect` 與 `strict_json` 已抽到 `integrations/http.py`，由 `llm/client.py`、`openai_compat.py`、`recipes/infrastructure/mealdb_source.py`、`web_recipes.py` 共用。

---

## 5. 後端模組依賴圖

依賴關係由 `ast` 掃描 `backend/**/*.py`（不含 `m2/`）的相對 import 得到，與 `tests/test_layering.py` 使用同一種方法，所以圖上的每條 context 邊都符合「只經對方的 `api.py`」。每個 context 都另外依賴 `kernel`（圖中省略）。

### 5.1 Context 層級總覽

箭頭 `A --> B` 表示「A 內至少有一個檔案 `from ..B import api`（或 `from ..B.api import ...`）」。`integrations` 的邊是直接 import 其子模組（`integrations` 不是 context，沒有 `api.py`）。

```mermaid
flowchart TB
    main["main.py<br/>app factory"]
    models_reg["models.py<br/>ORM 註冊表"]

    subgraph core["Core"]
        inventory["inventory<br/>完整 DDD"]
        recipes["recipes"]
        meal_planning["meal_planning"]
        pricing["pricing"]
    end
    subgraph sup["Supporting"]
        food_knowledge["food_knowledge"]
        intake["intake"]
        household["household"]
        shopping["shopping"]
        nutrition["nutrition"]
    end
    subgraph gen["Generic"]
        identity["identity"]
        notifications["notifications"]
        ops["ops"]
    end
    integrations["integrations<br/>http, llm, mail"]
    m2["m2/<br/>vendored"]
    kernel["kernel<br/>最底層"]

    meal_planning --> recipes
    meal_planning --> inventory
    meal_planning --> pricing
    meal_planning --> shopping
    meal_planning --> household
    meal_planning --> food_knowledge
    meal_planning --> identity
    meal_planning --> integrations
    shopping --> recipes
    shopping --> inventory
    shopping --> pricing
    shopping --> food_knowledge
    shopping --> identity
    recipes --> inventory
    recipes --> household
    recipes --> food_knowledge
    recipes --> identity
    recipes --> integrations
    intake --> inventory
    intake --> food_knowledge
    intake --> identity
    intake --> m2
    inventory --> food_knowledge
    inventory --> identity
    notifications --> inventory
    notifications --> identity
    pricing --> identity
    nutrition --> identity
    household --> identity
    identity --> household
    food_knowledge --> identity
    identity --> integrations
    ops --> identity
    ops --> integrations

    main --> core
    main --> sup
    main --> gen
    models_reg --> core
    models_reg --> sup
    models_reg --> gen
    core --> kernel
    sup --> kernel
    gen --> kernel
    integrations --> kernel
```

讀圖重點：

- **上層到下層**：`meal_planning` 依賴最廣（7 個 context 加 `integrations`），`shopping` 次之；`inventory` 只向 `food_knowledge` 與 `identity` 取資料，下游有 `recipes`、`shopping`、`intake`、`meal_planning`、`notifications` 五個。
- **沒有 context 依賴 `meal_planning`、`intake`、`nutrition`、`notifications`、`ops`**，所以它們沒有 `api.py`。
- **目前唯一的 context 層級環**：`identity <-> household`（註冊時建立預設家庭設定，家庭 router 需要 `identity.api` 的授權）。
- **`food_knowledge -> identity`** 只是管理端 router 要驗證管理者。
- `main.py` 直接 import 各 context 的 router 與 `intake` 的 `build_service`，`models.py` 直接 import 各 context 的 ORM；這兩個根層檔案不受「只經 api」規則限制。

### 5.2 Context 內部：層與方向

四層只在 `inventory` 完整存在。下圖是它的實際 import 方向；其他 context 是子集（沒有的層就沒有那個節點）。

```mermaid
flowchart LR
    api["api.py<br/>對外公開面"]
    interface["interface<br/>router, schemas, presenters"]
    application["application<br/>use_cases"]
    domain["domain<br/>StockBatch, events, ports"]
    infrastructure["infrastructure<br/>repository, mapper, models, adapters"]
    kernel["kernel"]
    others["其他 context 的 api"]

    api --> application
    api --> infrastructure
    api --> interface
    interface --> application
    interface --> infrastructure
    application --> domain
    infrastructure --> domain
    infrastructure --> others
    domain --> kernel
    application --> kernel
    infrastructure --> kernel
    interface --> kernel
```

| 層 | 可以 import | 不可以 import |
|---|---|---|
| `domain` | 標準庫、`kernel`、自己的 `domain` | `fastapi`、`sqlalchemy`、`pydantic`、`starlette`、`httpx`、`psycopg`、其他層（`test_layering` 檢查） |
| `application` | `domain`、`kernel` | 具體的 repository 與 ORM（由 `infrastructure/wiring.py` 組裝後傳入） |
| `infrastructure` | `domain`、`kernel`、其他 context 的 `api` | 自己的 `interface` |
| `interface` | `application`、`infrastructure`、`kernel` | |
| `api.py` | 自己的任何層 | |

務實分層的 context（`recipes`、`meal_planning`、`pricing`、`intake`）沒有這麼嚴格的方向：規則放在 `application/`（因為依賴 pydantic 或其他 context），`interface` 與 `application` 之間有彼此 import（例如 `recipes/domain/rules.py` 匯入 `recipes/interface/schemas.py` 的 `Candidate`）。

### 5.3 `m2/` 套件內部

`m2/` 內只有相對 import，且不 import `backend/` 其他模組，只有 `intake` 單向依賴它。

```mermaid
flowchart LR
    host["intake/infrastructure/m2_acl.py"] --> tr["team_recognition"]
    host --> core["gemini_e_core"]
    host --> cam["camera_image"]
    rec["intake/interface/router.py"] --> tr
    cat["intake/infrastructure/category_projection.py"] --> cls["ingredient_classification"]
    cat --> proj["intake_projection"]
    tr --> core
    tr --> adp["intake_adapter"]
    tr --> names["intake_names"]
    tr --> proj
    core --> cam
    adp --> names
    proj --> names
    names --> cls
    names --> spec["name_specs"]
```

### 5.4 仍存在的循環與反向依賴

| 項目 | 位置 | 說明 |
|---|---|---|
| `recipes.application.rules` -> `.preferences` | `recipes/domain/rules.py:303`（函式內） | 延遲 import |
| `recipes.application.preferences` -> `infrastructure.rating_store` | `recipes/application/preferences.py:134`（函式內） | 延遲 import |
| `inventory` 直接查 `shopping_items` | `inventory/infrastructure/read_queries.py` 的 `pending_shopping_count` | 原生 SQL，不經 `shopping.api`（有 TODO）；`shopping` 又依賴 `inventory.api`，要先決定誰組裝 |
| `main.py` 的函式內 import | `main.py` 的 `lifespan`（`M6_WARM_CACHE` 時）匯入 `pricing.infrastructure.price_cache.live_prices` | 根層檔案直接碰 infrastructure |

已消失的循環：`diets <-> recipe_chat`、`recipe_rules <-> recipe_chat`（`food_names` 抽到 `food_knowledge` 後解開）、所有 router 互相 import（改走各 context 的 `api`）。；`identity <-> household`（註冊改成 `identity.api.on_member_registered` 訂閱點，由 `main.py` 接線）。

---

## 6. 前端 TypeScript 型別與模組

前端是 Vite 多頁應用，沒有框架：每個頁面模組匯出 `createXxx(ctx: ViewContext)` 工廠，用字串模板產生 HTML、事件綁定寫在工廠內。兩個入口：

| 入口 HTML | 入口腳本 | 範圍 |
|---|---|---|
| `frontend/index.html` | `src/member.ts` | 會員單頁（導覽、登入、所有會員功能頁） |
| `frontend/admin.html` | `src/admin.ts` | 管理者後台（會員列表、稽核紀錄、報價維護、系統狀態） |

### 6.1 基礎層：`api.ts` 與 `common.ts`

```mermaid
classDiagram
    class api_ts {
        <<module>>
        apiOrigin
        token role
        setToken role value
        onUnauthorized role fn
        api T role path options
    }
    class ApiError {
        <<class extends Error>>
        +int status
        +str requestId
    }
    class Role {
        <<type>>
        member or admin
    }
    class Token {
        +str access_token
        +str token_type
        +int expires_in
    }
    class User {
        +int id
        +str email
        +str display_name
        +str avatar_url
    }
    class Member {
        +int id
        +str name
        +str email
        +str created_at
        +str last_login
    }
    class Audit {
        +int id
        +str actor
        +str action
        +str result
        +str detail
        +str created_at
    }
    class Options {
        <<internal>>
        +method
        +data
        +auth
    }
    class ViewContext {
        +HTMLElement root
        +heading page sub
        +go page
        +toast message
        +active epoch
        +bindForm id handler
    }
    class common_ts {
        <<module>>
        el id
        escape value
        errorBlock
        errorText e
        value form name
        toast message
        bindForm id active handler
        initTheme
    }
    api_ts --> ApiError : throws
    api_ts --> Role
    api_ts --> Options
    api_ts ..> Token : returns T
    api_ts ..> User : returns T
    api_ts ..> Member : returns T
    api_ts ..> Audit : returns T
    common_ts ..> ApiError : errorText
    common_ts --> ViewContext : exports
```

- `api()` 強制「角色與路徑一致」：`role === 'admin'` 若且唯若路徑以 `/admin/` 開頭，否則直接 `throw`。
- 回應信封 `{success, data | error}` 在 `api()` 內解開，呼叫端拿到的是 `data`；401 或 403 時若 token 仍是當時送出的那個，會清除 token 並觸發 `onUnauthorized` 註冊的登出處理。
- `ApiError.requestId` 來自回應標頭 `x-request-id`（32 位十六進位），`errorText()` 會把它附在錯誤訊息後面，對應後端 `ObservabilityMiddleware` 產生的 ID。
- `ViewContext` 由 `member.ts` 組裝後傳給每個 `createXxx`；`active(epoch)` 用來丟棄「頁面已切換後才回來的非同步結果」。

### 6.2 領域型別

```mermaid
classDiagram
    class Rated {
        +str preference_key
        +int rating
    }
    class RatingResult {
        +str preference_key
        +int rating
        +int recipe_id
    }
    class Recipe {
        +int id
        +str title
        +int servings
        +int base_servings
        +str difficulty
        +list ingredients
        +list steps
        +list missing_kitchenware
        +str reason
        +str source
        +str ranked_by
        +str preferences
    }
    class RecipeIngredient {
        +int ingredient_id
        +str name
        +num quantity
        +str unit
        +bool available
    }
    class ChatReply {
        +list recipes
        +str understood
        +str note
        +str ranked_by
        +list diets
    }
    class PlanDay {
        +int day
        +str title
        +str tool
        +list ingredients
        +list steps
        +int recipe_id
        +int catalog_id
    }
    class PlanPurchase {
        +str name
        +num quantity
        +str unit
        +WeeklyOffer offer
        +int packs
        +num total
    }
    class MealPlan {
        +int id
        +num budget
        +int people
        +str scope
        +num estimated_total
        +list days
        +list purchases
        +str created_at
    }
    class PlanCalendar {
        +getPlan week
        +selectWeek week
        +getWeek
    }
    class PriceOffer {
        +str store
        +str product_name
        +num price
        +num package_quantity
        +str unit
        +str source_type
        +str source_url
        +str availability
    }
    class Ingredient {
        +int id
        +str name
        +str storage
        +int catalog_id
        +str expiry_date
        +str stock_status
        +str status
        +bool review_pending
    }
    class Category {
        +int id
        +str name
        +bool active
    }
    class Catalog {
        +int id
        +str name
        +list category_ids
        +str default_unit
    }
    class ShoppingDraft {
        +str name
        +num quantity
        +str unit
        +bool checked
    }
    class ShoppingItem {
        +int id
    }
    class FamilySettings {
        +int servings
    }
    class MemberDraft {
        +str name
        +str notes
        +list allergens
        +list avoid_foods
        +list dislikes
    }
    class FamilyMember {
        +int id
    }
    class Notification {
        +int id
        +int ingredient_id
        +str type
        +str message
        +bool read
    }
    class FoodCandidate {
        +str name
        +list alternatives
        +str category
        +str expiry_date
        +str storage_method
        +str shelf_life
    }
    class IntakePrefill {
        <<type alias>>
        +str name
        +str purchaseDate
        +list choices
        +list suggestions
    }
    class CategorySuggestion {
        +str name
        +list categories
    }
    Rated <|-- RatingResult
    Rated <|-- Recipe
    Rated <|-- PlanDay
    Recipe "1" *-- "0..*" RecipeIngredient
    ChatReply "1" o-- "0..*" Recipe
    MealPlan "1" *-- "0..*" PlanDay
    MealPlan "1" *-- "0..*" PlanPurchase
    PlanPurchase ..> PriceOffer : offer
    PlanDay ..> ShoppingDraft : ingredients
    ShoppingDraft <|-- ShoppingItem
    MemberDraft <|-- FamilyMember
    FoodCandidate <.. IntakePrefill : Pick
    IntakePrefill o-- CategorySuggestion
    Ingredient ..> Category : category_ids
    Ingredient ..> Catalog : catalog_id
    PlanCalendar ..> MealPlan
```

- 前端型別是手寫的，與後端沒有共用產生機制：`Ingredient` 對應後端 `ingredients.serialize()` 的輸出，不是 `models.Ingredient`。
- 另外有模組內私有型別（未 `export`）：`market.ts` 的 `Offer`、`Live`；`nutrition.ts` 的 `Sample`、`Result`；`admin_status.ts` 的 `Event`、`Status`；`photo-intake.ts` 的 `ReviewItem`、`Estimate`；`recipes.ts` 的 `Complete`、`Completed`、`ChatRequest`；`inventory.ts` 的 `Estimate`。`Estimate` 在 `inventory.ts` 與 `photo-intake.ts` 各有一份不同形狀的定義（見第 7 節）。

### 6.3 模組依賴圖

實線為值 import，虛線為 `import type`（編譯後消失）。除下列「不依賴 `api.ts`」的模組外，所有功能模組都 import `api.ts` 與 `common.ts`，為了避免整張圖變成蜘蛛網，那兩個基礎層節點只畫在分組層級。

```mermaid
flowchart TB
    member["member.ts<br/>會員入口"]
    admin["admin.ts<br/>管理者入口"]
    subgraph base["基礎層"]
        api["api.ts"]
        common["common.ts"]
    end
    subgraph pure["純函式與資料"]
        market_rules["market_rules.ts"]
        ratings["ratings.ts"]
        intake_storage["intake-storage.ts"]
        art["ingredient-art.ts"]
        art_map["ingredient-art-map.ts"]
    end
    subgraph feat["會員功能頁"]
        inventory["inventory.ts"]
        recognition["recognition.ts"]
        photo["photo-intake.ts"]
        household["household.ts"]
        dashboard["dashboard.ts"]
        notifications["notifications.ts"]
        recipes["recipes.ts"]
        shopping["shopping.ts"]
        shopping_actions["shopping_actions.ts"]
        market["market.ts"]
        nutrition["nutrition.ts"]
        meal_plans["meal_plans.ts"]
    end
    subgraph adm["管理者功能頁"]
        admin_prices["admin_prices.ts"]
        admin_status["admin_status.ts"]
    end

    member --> feat
    member --> ratings
    member --> base
    admin --> adm
    admin --> base
    feat --> base
    adm --> base
    common --> api

    inventory --> recognition
    inventory --> art
    inventory --> intake_storage
    recognition --> photo
    photo --> art
    photo --> intake_storage
    photo -.-> recognition
    art --> art_map
    recipes --> ratings
    meal_plans --> ratings
    recipes --> market_rules
    meal_plans --> market_rules
    market --> market_rules
    nutrition --> market_rules
    shopping --> market_rules
    admin_prices --> market_rules
    recipes -.-> inventory
    recipes -.-> household
    dashboard --> inventory
    dashboard -.-> meal_plans
    dashboard -.-> household
    meal_plans --> dashboard
    meal_plans -.-> shopping
    shopping --> shopping_actions
    shopping_actions -.-> shopping
    ratings --> api
```

- 值 import 的循環：`dashboard.ts` 匯入 `meal_plans.ts` 的型別（`PlanCalendar`，虛線），而 `meal_plans.ts` 匯入 `dashboard.ts` 的 `weekDates`（實線）；`photo-intake.ts` 與 `recognition.ts`、`shopping_actions.ts` 與 `shopping.ts` 也互相引用，但回頭的那一邊都是 `import type`，執行期沒有循環。
- 不 import `api.ts` 的模組：`market_rules.ts`、`intake-storage.ts`、`ingredient-art.ts`、`ingredient-art-map.ts`（純函式或靜態資料）。
- `common.ts` 還負責載入全域樣式：`import './style.css'` 與 `./integration.css`；`meal_plans.ts` 另外載入 `weekly_history.css`。
- `meal_plans.ts` 與 `inventory.ts`、`recipes.ts` 各自在檔內重新包裝 `api`：`inventory.ts` 把 `api` 固定成 `member` 角色；`meal_plans.ts` 另包一層，把 `ApiError` 轉成不帶請求編號的普通 `Error`。

### 6.4 模組匯出一覽

| 模組 | 匯出的函式與常數 | 匯出的型別 |
|---|---|---|
| `api.ts` | `apiOrigin`、`token`、`setToken`、`onUnauthorized`、`api`、`ApiError`（class） | `Role`、`Token`、`User`、`Member`、`Audit` |
| `common.ts` | `el`、`escape`、`errorBlock`、`errorText`、`value`、`toast`、`bindForm`、`initTheme` | `Page`、`ViewContext` |
| `member.ts` | 無（入口，組裝 `ViewContext` 並呼叫各 `createXxx`） | |
| `admin.ts` | 無（入口） | |
| `admin_prices.ts` | `toDraft`、`emptyDraft`、`demoPayload`、`demoSignature`、`createAdminPrices` | `OfferDraft` |
| `admin_status.ts` | `createAdminStatus` | |
| `dashboard.ts` | `taipeiDate`、`weekDates`、`createDashboard` | |
| `household.ts` | `servingsPayload`、`memberPayload`、`changedFields`、`createHousehold` | `FamilySettings`、`MemberDraft`、`FamilyMember` |
| `ingredient-art.ts` | `ingredientArtSources`、`setIngredientArt` | |
| `ingredient-art-map.ts` | `ingredientArtMap`（約 730 行靜態對照） | |
| `intake-storage.ts` | `storageLabels`、`recognizedStorage` | `Storage` |
| `inventory.ts` | `stores`、`statuses`、`listQuery`、`formPayload`、`createInventory` | `Storage`、`Status`、`Category`、`Catalog`、`Ingredient` |
| `market.ts` | `createMarket` | |
| `market_rules.ts` | `marketStores`、`scaled`、`quantity`、`cleanText`、`priceQuery`、`quoteMath`、`quotesFor`、`totalText`、`safeSource`、`productPage` | `PriceOffer` |
| `meal_plans.ts` | `planPayload`、`displayWeek`、`planID`、`planShoppingPayload`、`money`、`difference`、`hasDemo`、`createMealPlans` | `PlanDay`、`PlanPurchase`、`MealPlan`、`PlanCalendar` |
| `notifications.ts` | `notificationQuery`、`createNotifications` | `Notification`、`Days` |
| `nutrition.ts` | `nutritionQuery`、`NUTRITION_ATTRIBUTION`、`attributionHtml`、`nutrientText`、`createNutrition` | |
| `photo-intake.ts` | `reviewItem`、`photoPayload`、`openPhotoIntake` | |
| `ratings.ts` | `ratingWidget`、`updateRating`、`installRatingControls` | `Rated`、`RatingResult` |
| `recipes.ts` | `recipeAmount`、`ingredientLine`、`servingsText`、`kitchenwareLine`、`completenessBadge`、`rankedBanner`、`preferenceBanner`、`reasonLine`、`externalTag`、`sourceLink`、`normalized`、`usable`、`MAX_COUNT`、`recipePayload`、`CHAT_MAX`、`CHAT_HISTORY`、`chatPayload`、`morePayload`、`pushHistory`、`SHOWN_MAX`、`nextShown`、`asksMore`、`fewerNote`、`restoreForm`、`applyAmounts`、`SETTINGS_SAID`、`chatBubble`、`completionPayload`、`recipeShoppingPayload`、`createRecipes` | `RecipeIngredient`、`Recipe`、`ChatReply`、`ChatEntry` |
| `recognition.ts` | `suggestedCategoryNames`、`recognitionForm`、`createRecognition` | `FoodCandidate`、`CategorySuggestion`、`IntakePrefill` |
| `shopping.ts` | `shoppingPayload`、`shoppingChanges`、`createShopping` | `ShoppingDraft`、`ShoppingItem` |
| `shopping_actions.ts` | `createShoppingActions` | |

命名慣例：`createXxx` 是頁面工廠（有 DOM 與事件）；`xxxPayload`、`xxxQuery`、`xxxChanges` 是把表單轉成請求內容的純函式，這一類是前端單元測試的主要對象。

---

## 7. 命名與分層觀察

只列事實與檔案位置，不下建議（建議見 [codebase-map.md](./codebase-map.md)）。backend 於 2026-12-25 完成 bounded context 重整（見 [backend-ddd-plan.md](./backend-ddd-plan.md) §0），舊版本觀察中的許多問題已解決，下面先列已解決的，再列仍存在的。

### 7.0 重整已解決

| 舊觀察 | 現況 |
|---|---|
| 所有 ORM 在單一 `models.py`，docstring 寫「29 表」 | 各 context 擁有自己的 ORM；`backend/models.py` 只是註冊表（20 行），docstring 已更新 |
| router 互相 import（`avatar -> auth`、`recipes -> ingredients`、`meal_plans -> recipes, prices, shopping, weekly` 等） | 跨 context 一律經 `api.py`，由 `tests/test_layering.py` 強制 |
| `core/` 反向依賴上層（`core/audit` import `models`、`core/ratelimit` import `security`） | `core/` 與 `api/` 已刪除；`audit` 在 `identity/service.py`，`kernel/` 不 import 任何 context |
| `inventory_schemas.py` 兼任全後端共用型別庫 | `StrictBody`、`ID`、`FoodName`、`Unit` 在 `kernel/schemas.py`；`Storage`、`Stock`、`ExpirySource`、`Status` 在 `inventory/interface/schemas.py`，由 `inventory/api.py` 轉出 |
| `ingredients.py` 是 router + 查詢 + 商業規則三合一 | 拆成 `inventory` 的 domain / application / infrastructure / interface |
| `weekly.py` 以工作名稱命名、`weekly_*` 對 `meal_plan_*` 兩套命名 | 統一在 `meal_planning/`，`weekly.py` 變成 `meal_planning/interface/draft_router.py` |
| 兩套 LLM 與 HTTP helper 混在 `ai_provider.py` | `NoRedirect`、`strict_json` 在 `integrations/http.py`；`llm/client.py` 與 `llm/openai_compat.py` 分開 |
| 循環 import：`diets <-> recipe_chat`、`recipe_rules <-> recipe_chat` | 已解開（`food_names` 抽到 `food_knowledge`） |
| `m2_host.py` 與 `m2/` 像同一包的兩半 | `m2_host` 變成 `intake/infrastructure/m2_acl.py` |
| `inventory_rules.today_tw` 與 `clock.py` 兩套「今天」 | 只剩 `kernel/clock.py` 的 `today_tw` |

### 7.1 資料模型

- `ingredient_usage_logs` 沒有 ORM 類別，由 `inventory/infrastructure/repository.py` 的 `SqlStockBatchRepository.save` 以 `text("INSERT ...")` 寫入（事件 `StockStatusChanged` 的唯一消費者）。
- ORM 類別名與資料表名不一致：`Recommendation` ↔ `recipe_recommendations`、`Kitchenware` ↔ `kitchenware_catalog`、`WeeklyMealDay` ↔ `weekly_meal_plan_days`、`OCRRecord` ↔ `ocr_records`（實際存的是 M2 辨識證據，不是 OCR 結果）。
- 複合外鍵只在 SQL 中：`cooking_history`、`recipe_ratings` 等以 `(user_id, recipe_id)` 約束；`CookingHistory` 的 ORM 只宣告單欄 `recipe_id`，`RecipeRating` 用 `ForeignKeyConstraint`。
- 週菜單內容有兩份：`weekly_meal_plans.days`（JSONB）與 `weekly_meal_plan_days.meal`（JSONB），後者由 migration 0011 加入。
- `FoodCategory` 與 `Kitchenware` 使用 `MasterFields`（`name` 為 `CITEXT` 唯一），`FoodCatalog` 的 `name` 卻是普通 `String(100)` 且不唯一。
- `FoodNutrition.id` 是字串主鍵，其餘表全是 `BigInt` identity。
- `price_comparisons.source_type` 在 DB 是自由字串，驗證只在 Pydantic（`pricing/interface/schemas.py` 的 `DemoOffer`）。
- `inventory` 的 domain 物件（`StockBatch`）與 ORM（`Ingredient`）分開，由 `infrastructure/mapper.py` 轉換；其餘 context 的 ORM 類別兼當 domain 物件。

### 7.2 Schema 與驗證

- 驗證模型分散在各 context 的 `schemas.py`（`identity/schemas.py`、`household/schemas.py`、`shopping/schemas.py`、`notifications/schemas.py`、`inventory/interface/schemas.py` 等）；`Draft`、`Confirmation`、`Swap` 仍定義在 router 檔 `meal_planning/interface/draft_router.py` 內。
- 兩個基底類別設定相反：`APIModel`（`identity/schemas.py`，`extra="ignore"`）與 `StrictBody`（`kernel/schemas.py`，`extra="forbid"`）；LLM 輸出模型（`LLMPicks`、`Wish`、`Translation`）又直接用 `BaseModel`。
- 重複定義：`Name` 在 `identity/schemas.py` 與 `household/schemas.py` 各一份；`Unit` 在 `kernel/schemas.py`（strict）與 `recipes/interface/schemas.py`（非 strict）各一份，約束不同。
- 沒有 `response_model`；回應形狀只由各 router 內的 dict 組裝與 `docs/FreshChef_API_V1.3.5.yaml` 約定，`main.py` 另在執行期合併 OpenAPI。

### 7.3 分層與依賴

- 只有 `inventory` 有完整的 domain / application / infrastructure / interface；`recipes`、`meal_planning`、`pricing`、`intake` 是務實分層，其餘 6 個 context 與 `kernel` 平鋪。`recipes/interface/router.py` 已縮到約 300 行，只剩 HTTP 處理與少量查詢；商業邏輯在 `recipes/application/{candidates,recommend}.py` 與 `recipes/domain/`。
- `meal_planning/interface/draft_router.py` 的 `router = APIRouter()` 沒有 prefix，掛入 `meal_planning/interface/router.py`（`prefix="/api/v1"`）時才有路徑；與其他 router 不一致。
- `kernel/security.py` 重新匯出 `APIError` 與 `fail`，`identity/router.py` 重新匯出 `Limiter`、`rate`（皆以 `# noqa: F401` 標註為「給舊呼叫者」）。
- `ok()` 在 `kernel/envelope.py` 與 `ops/router.py` 各定義一份。
- `identity <-> household` 在 context 層級互相依賴（見 5.4）。
- `inventory` 的 `pending_shopping_count` 直接以 SQL 查 `shopping_items`（見 5.4）。
- 兩處延遲 import 仍在 `recipes`（`rules.py:303`、`preferences.py:134`）；`main.py` 的 `lifespan` 在 `M6_WARM_CACHE` 時直接匯入 `pricing.infrastructure.price_cache.live_prices`。
- 授權取得方式統一為 `claims: Member`（`kernel/deps.py`）加 `with authorized(claims) ...`（`identity.api`）；`kernel/security.py` 只含 JWT 與角色依賴，不碰資料庫。

### 7.4 LLM 與外部服務

- 兩套 LLM 呼叫仍並存：`integrations/llm/openai_compat.py`（較舊的單次 `generate`）與 `integrations/llm/client.py`（Protocol + Ollama/Gemini/Fallback）；兩者共用 `integrations/http.py`。
- `GEMINI_URL` 常數在 `integrations/llm/client.py` 與 `recipes/infrastructure/web_recipes.py` 各一份；`m2/gemini_e_core.py` 另有 `gemini_endpoint()` 與 `_NoRedirect`。
- `m2/` 是凍結的團隊套件（有 `MANIFEST.sha256`），它的 `FoodRecognitionService`、`create_router`、`Ledger` 在正式程式路徑沒有使用者，只被 `m2/tests/` 使用；正式宿主是 `intake/infrastructure/m2_acl.py` 的 `build_service()` 閉包。
- `Monitor` 的服務名稱固定為 `ai_text`、`ai_vision`、`smtp`；`observe_service` 只在 `integrations/llm/openai_compat.py`（`ai_text`、`ai_vision`）與 `integrations/mail/smtp.py`（`smtp`）使用；M2 辨識與 `llm/client.py` 不經過它。

### 7.5 前端

前端沒有在這次重整中動過，以下觀察仍然有效。

- 型別手寫，與後端回應沒有產生器或共用定義；`Estimate` 在 `inventory.ts` 與 `photo-intake.ts` 各有一份不同形狀（前者含 `basis`、`warning`，後者只有日期與建議保存方式），`Category` 在 `inventory.ts`（有 export）與 `photo-intake.ts`（私有）各一份，`Storage` 在 `inventory.ts` 與 `intake-storage.ts` 各一份。
- 檔名風格混用底線與連字號：`market_rules.ts`、`shopping_actions.ts`、`admin_prices.ts` 對 `photo-intake.ts`、`intake-storage.ts`、`ingredient-art.ts`。
- 模組之間有 `dashboard.ts` <-> `meal_plans.ts` 的雙向引用（一側為 type-only）；`dashboard.ts` 匯出的 `weekDates` 被 `meal_plans.ts` 使用，工具函式放在頁面模組內。
- `inventory.ts` 的 `api` 是為 `member` 角色預先綁定的版本；`meal_plans.ts` 與 `recipes.ts` 各自在檔內再包一層 `api`，包裝方式不同。
- `recipes.ts` 有 439 行，同時含請求組裝、對話狀態、HTML 字串與事件綁定，是最大的功能模組；`ingredient-art-map.ts` 737 行但全是靜態資料。
