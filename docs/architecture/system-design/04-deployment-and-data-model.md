# 04 部署與資料模型

> 範圍：§7–§8

本篇說明系統怎麼部署（Compose、容器硬化、雲端、CI）以及資料怎麼存（migration、ERD、非 DB 資料）。操作細節見 [Docker](../../operations/docker.md) 與 [雲端部署](../../operations/cloud-deploy.md)，欄位說明見 [ERD 與資料字典](../../database/erd-and-dictionary.md)。

上一份：[03 資料流與時序](03-flows-and-sequences.md)　｜　[回索引](../system-design.md)　｜　下一份：[05 外部整合、安全與營運](05-integrations-security-ops.md)

---

## 7. 部署

### 7.1 Compose 拓樸

**表：Compose 檔案的角色與合併方式**

| 檔案 | 角色 | 合併方式 | 證據 |
|---|---|---|---|
| `compose.yaml` | 開發 DB（`127.0.0.1:5433`），宣告 `pg_data`、`m6_markets` volume | 單獨使用或作為 base | `compose.yaml:1-21` |
| `compose.full.yaml` | overlay：`migrate`、`api`、`web` | `docker compose -f compose.yaml -f compose.full.yaml up -d --build` | `compose.full.yaml:1-105` |
| `compose.demo.yaml` | 期末展示，獨立 project `freshchef-modern-demo`，DB 不開主機 port，AI 與 SMTP 強制關閉，`avatar_init` 以 `network_mode: none` 只做 chown | **不可**與 base 合併 | `compose.demo.yaml:1-128` |
| `compose.e2e.yaml` | 瀏覽器 e2e 的隔離 PG（`15434`） | 獨立 | `compose.e2e.yaml:1-21` |
| `compose.restore.yaml` | 還原驗證，`network_mode: none`，無主機 port、無 bind | 獨立 | `compose.restore.yaml:1-21` |
| `compose.test.yaml` | pytest PG（`5434`） | 獨立 | `compose.test.yaml` |
| `compose.w2.yaml`、`compose.w2.mock.yaml` | W2 M2 本機驗證 | 獨立 | — |

啟動順序：`postgres` healthy → `migrate` 成功結束 → `api` healthy（`docker_runtime.py health` 打 `/api/v1/health`，同時驗證 DB 與 alembic head）→ `web` healthy（`compose.full.yaml:72-82,97-104`、`deploy/docker_runtime.py:43-46`、`backend/ops/router.py`）。

### 7.2 容器硬化

**表：容器硬化控制**

| 控制 | api / migrate | web | 證據 |
|---|---|---|---|
| 非 root | UID 10001 | `USER nginx` | `deploy/api.Dockerfile:13,30`、`deploy/web.Dockerfile:14` |
| 唯讀根檔案系統 + tmpfs `/tmp`（nosuid,nodev） | 有 | 有 | `compose.full.yaml:20-22,90-92` |
| `cap_drop: [ALL]`、`no-new-privileges` | 有 | 有 | `compose.full.yaml:23-24,93-94` |
| `init: true` | 有（回收 Chromium 子程序） | — | `compose.full.yaml:14` |
| 日誌輪替 10 MB x 3 | 有 | 有 | `compose.full.yaml:15-19,86` |
| 埠只綁 loopback | `127.0.0.1:8000` | `127.0.0.1:5173` | `compose.full.yaml:70-71,95-96` |
| 依賴鎖定 | `uv sync --locked --no-dev` | `npm ci` | `deploy/api.Dockerfile:8`、`deploy/web.Dockerfile:5` |
| 映像不含 `.env` | `.dockerignore` 白名單 | 同 | `.dockerignore` |

### 7.3 雲端與 GitHub Pages

這張圖回答：GitHub Pages 與雲端單一實例如何接起來。

```mermaid
flowchart LR
  dev["main 分支"] -->|"workflow_dispatch 手動"| ghpages["deploy-pages.yml<br/>VITE_API_ORIGIN 必須為 HTTPS origin"]
  ghpages --> pagesOut["GitHub Pages<br/>member 與 admin.html"]
  pagesOut -->|"CORS, Bearer token"| cloudApi["雲端 Docker 服務<br/>deploy/cloud.Dockerfile 單一實例"]
  cloudApi -->|"POSTGRES_SSLMODE verify-full 或 require"| cloudPg[("託管 PostgreSQL 16")]
  cloudApi --> disk[("持久磁碟<br/>AVATAR_DIRECTORY")]
```

`deploy/cloud_start.py` 在啟動前 fail-fast 檢查：`FRESHCHEF_PAGES_ORIGIN` 必須是精確的 HTTPS origin（`backend/kernel/settings.py`）、DB TLS 模式、JWT 金鑰長度、頭像 URL 必須是 HTTPS；接著執行 `alembic upgrade head`、`scripts/check_db.py`，再以 `$PORT` 啟動 Uvicorn（`deploy/cloud_start.py:10-22`）。CORS 只允許該 origin 與固定的方法與 header（`backend/main.py`）。Pages workflow 只能手動觸發、只允許 `main`（`.github/workflows/deploy-pages.yml:2-3,13,30`）。雲端映像沒有建立 `/app/instance/markets/cache`，也沒有設定 `M6_MARKET_CACHE`，所以雲端的一週菜單會改用 DB 的 `price_comparisons`（`deploy/cloud.Dockerfile:13-14`、`backend/meal_planning/interface/draft_router.py`）。實機部署尚未驗收（`docs/operations/cloud-deploy.md`）。

### 7.4 CI

`.github/workflows/ci.yml` 有 7 個 job：`repository-policy`、`backend`（structure、observability runtime、migration、pytest 含 PG、`check_junit --require-pg 10`）、`frontend`（`check_frontend`、`npm ci`、build）、`docker-smoke`（full stack 啟動、HTTP smoke、重啟後檢查 schema）、`browser-e2e`（fixture 與 postgres 兩種 profile）、`backup-restore`、`demo-smoke`。每個 job 結尾都檢查鎖檔沒有變動。pytest 收集範圍包含 `backend/m2/tests`（`pyproject.toml:26`）。

---

## 8. 資料模型

### 8.1 Migration 歷史

`database/001_schema.sql` 是 V1.3.5 的 29 表 PostgreSQL 基線快照。`0001_baseline` 不重寫 DDL，而是在執行時讀這個 SQL 檔、以 `-- statement break` 分段執行（`alembic/versions/0001_baseline.py:9-13`）。之後的 migration 全部手寫；`alembic/env.py` 沒有 `target_metadata`，刻意不用 autogenerate（`alembic/env.py:4`）。含會員資料的 downgrade 一律 `raise RuntimeError`（`0001_baseline.py:15-16`、`0008_recipe_preferences.py:27-29`）。

**表：Alembic migration 歷史**

| Rev | 變更 | 證據 |
|---|---|---|
| 0001 | 29 表基線，來源 `database/001_schema.sql` | `alembic/versions/0001_baseline.py` |
| 0002 | `ingredients.batch_source`，CHECK `confirmed_intake` 或 `shopping_restock` | `0002_m3_batch_source.py:12-20` |
| 0003 | 新表 `recipe_catalog`（共用食譜庫，來源與授權） | `0003_recipe_catalog.py:10` |
| 0004 | `recipe_catalog.source_text` | `0004_recipe_catalog_source_text.py:8` |
| 0005 | 新表 `shelf_life_rules` | `0005_shelf_life_rules.py:9-31` |
| 0006 | 刪除 `shelf_life_rules`（改回程式規則） | `0006_drop_shelf_life_rules.py:9` |
| 0007 | `recipes.base_servings` | `0007_recipe_base_servings.py:10` |
| 0008 | `recipes.preference_key`、`preference_features`；新表 `recipe_ratings` | `0008_recipe_preferences.py:11-24` |
| 0009 | 資料 migration：新增 `food_categories` 的「海鮮」 | `0009_m2_seafood_category.py:11` |
| 0010 | `ingredients.review_pending`、`shelf_life` | `0010_inventory_review.py:12-13` |
| 0011 | `weekly_meal_plans.week_start` 與索引 `weekly_lookup`；新表 `weekly_meal_plan_days`（ON DELETE CASCADE） | `0011_weekly_days.py:19-27` |
| 0012 | `weekly_meal_plans.draft_signature` UNIQUE（確認冪等） | `0012_draft_confirmation.py:13` |
| 0013 | 新表 `gemini_usage`（每會員每日 Gemini 辨識次數，主鍵 `(user_id, usage_date)`） | `0013_gemini_usage.py:9-14` |

alembic head 為 `0013`，業務表共 33 張（29 + `recipe_catalog`、`recipe_ratings`、`weekly_meal_plan_days`、`gemini_usage`）。ORM 映射 32 張，`ingredient_usage_logs` 只以 raw SQL 存取（`backend/models.py`、`backend/inventory/interface/router.py`）。

### 8.2 ERD（alembic head 0013）

這張圖回答：業務表之間有哪些關聯，以及關鍵欄位。

```mermaid
erDiagram
  users ||--o{ user_sessions : "登入"
  users ||--o{ password_resets : "重設"
  users ||--|| family_settings : "設定"
  users ||--o{ family_members : "家人"
  family_members ||--o{ member_food_restrictions : "過敏忌口"
  admins ||--o{ admin_sessions : "登入"
  admins ||--o{ admin_logs : "稽核"
  users ||--o{ ingredients : "庫存批次"
  food_catalog ||--o{ ingredients : "主檔對應"
  ingredients ||--o{ ingredient_categories : "分類"
  food_categories ||--o{ ingredient_categories : "分類"
  food_catalog ||--o{ food_catalog_categories : "分類"
  food_categories ||--o{ food_catalog_categories : "分類"
  users ||--o{ user_kitchenware : "擁有"
  kitchenware_catalog ||--o{ user_kitchenware : "擁有"
  ingredients ||--o{ ingredient_usage_logs : "狀態變更"
  cooking_history ||--o{ ingredient_usage_logs : "完成料理"
  ingredients ||--o{ notifications : "即期提醒"
  users ||--o{ ocr_records : "辨識存證"
  users ||--o{ recipe_recommendations : "推薦請求"
  recipe_recommendations ||--o{ recipes : "產出"
  users ||--o{ recipes : "會員食譜快照"
  recipes ||--o{ recipe_ingredients : "食材"
  ingredients ||--o{ recipe_ingredients : "對應庫存"
  recipes ||--o{ recipe_steps : "步驟"
  recipes ||--o{ recipe_kitchenware : "所需廚具"
  kitchenware_catalog ||--o{ recipe_kitchenware : "所需廚具"
  recipes ||--o{ cooking_history : "完成"
  recipes ||--o{ recipe_ratings : "最新星等"
  users ||--o{ shopping_items : "採買"
  users ||--o{ weekly_meal_plans : "週菜單"
  weekly_meal_plans ||--|{ weekly_meal_plan_days : "七天"
  users ||--o{ gemini_usage : "每日辨識次數"

  users {
    bigint id PK
    citext email UK
    varchar password_hash
    varchar display_name
    varchar avatar_url
    timestamptz last_login
  }
  user_sessions {
    bigint id PK
    bigint user_id FK
    varchar token_hash UK "JWT 的 SHA-256"
    timestamptz expires_at
    timestamptz revoked_at
  }
  admin_sessions {
    bigint id PK
    bigint admin_id FK
    varchar token_hash UK
    timestamptz expires_at
    timestamptz revoked_at
  }
  password_resets {
    bigint id PK
    bigint user_id FK
    varchar token_hash UK
    timestamptz expires_at "15 分鐘"
    timestamptz revoked_at
  }
  admins {
    bigint id PK
    citext username UK
    varchar password_hash
  }
  admin_logs {
    bigint id PK
    bigint admin_id FK
    varchar actor
    varchar action
    varchar result
  }
  family_settings {
    bigint user_id PK
    smallint servings
  }
  family_members {
    bigint id PK
    bigint user_id FK
    varchar name
  }
  member_food_restrictions {
    bigint id PK
    bigint member_id FK
    varchar kind "allergen avoid dislike"
    varchar name
  }
  food_categories {
    bigint id PK
    varchar name UK
    boolean active
  }
  food_catalog {
    bigint id PK
    varchar name
    varchar default_unit
  }
  food_catalog_categories {
    bigint catalog_id PK
    bigint category_id PK
  }
  kitchenware_catalog {
    bigint id PK
    varchar name
    boolean active
  }
  user_kitchenware {
    bigint user_id PK
    bigint kitchenware_id PK
  }
  ingredients {
    bigint id PK
    bigint user_id FK
    bigint catalog_id FK
    varchar name
    varchar storage
    varchar batch_source "0002"
    boolean review_pending "0010"
    varchar shelf_life "0010"
    varchar stock_status "remaining depleted"
    date purchase_date
    date expiry_date
    varchar expiry_source "label estimated unknown"
    timestamptz deleted_at "軟刪除"
  }
  ingredient_categories {
    bigint ingredient_id PK
    bigint category_id PK
  }
  ingredient_usage_logs {
    bigint id PK
    bigint user_id FK
    bigint ingredient_id FK
    bigint cooking_id FK
    varchar before_status
    varchar after_status
  }
  notifications {
    bigint id PK
    bigint user_id FK
    bigint ingredient_id FK
    varchar type "expiring expired"
    boolean read
    date expiry_date
  }
  ocr_records {
    bigint id PK
    bigint user_id FK
    jsonb result_json
    varchar status
  }
  recipe_recommendations {
    bigint id PK
    bigint user_id FK
    jsonb request_json
    varchar model
    varchar prompt_version
    varchar status
  }
  recipes {
    bigint id PK
    bigint user_id FK
    bigint recommendation_id FK
    varchar title
    int servings
    int base_servings "0007"
    varchar preference_key "0008"
    jsonb preference_features "0008"
    jsonb warnings
  }
  recipe_ingredients {
    bigint id PK
    bigint recipe_id FK
    bigint ingredient_id FK
    varchar name
    numeric quantity
    varchar unit
    boolean available
  }
  recipe_steps {
    bigint recipe_id PK
    int step_no PK
    text instruction
  }
  recipe_kitchenware {
    bigint recipe_id PK
    bigint kitchenware_id PK
  }
  recipe_ratings {
    bigint user_id PK
    varchar preference_key PK
    bigint recipe_id FK
    smallint stars "1 到 5"
    jsonb features
  }
  cooking_history {
    bigint id PK
    bigint user_id FK
    bigint recipe_id FK
    char request_id UK "冪等鍵"
    char request_hash
    jsonb result_json
  }
  recipe_catalog {
    bigint id PK
    varchar source UK "與 external_id 組合唯一"
    varchar external_id UK
    varchar source_url
    varchar source_license
    varchar title
    jsonb ingredients
    jsonb steps
    jsonb required_kitchenware
  }
  shopping_items {
    bigint id PK
    bigint user_id FK
    varchar name
    numeric quantity
    varchar unit
    boolean checked
  }
  price_comparisons {
    bigint id PK
    varchar store
    varchar product_name
    numeric price
    numeric package_quantity
    varchar unit
    varchar source_type "demo verified"
    timestamptz observed_at
  }
  food_nutrition {
    varchar id PK
    varchar name
    numeric energy
    numeric protein
    varchar source_version
  }
  weekly_meal_plans {
    bigint id PK
    bigint user_id FK
    varchar draft_signature UK "0012"
    date week_start "0011"
    numeric budget
    smallint people
    numeric estimated_total
    jsonb days
    jsonb purchases
  }
  weekly_meal_plan_days {
    bigint plan_id PK
    smallint day PK
    jsonb meal
  }
  gemini_usage {
    bigint user_id PK, FK
    date usage_date PK "台北日期"
    integer calls "呼叫前預留，不退回"
  }
```

資料模型重點：

- 會員隔離靠複合 FK：子表以 `(user_id, id)` 參照父表，例如 `ingredient_usage_logs` 對 `ingredients (user_id,id)`、`cooking_history` 對 `recipes (user_id,id)`、`recipe_ratings` 對 `recipes (user_id,id)`（`database/001_schema.sql:235-258`、`alembic/versions/0008_recipe_preferences.py:13-21`）。
- 時間一律以 UTC 儲存（連線參數 `-c timezone=UTC`，`backend/kernel/db.py`），效期以 `Asia/Taipei` 的日期判斷（`backend/intake/interface/router.py`、`backend/inventory/domain/expiry.py` 的 `today_tw`）。
- `weekly_meal_plans.days` 與 `weekly_meal_plan_days.meal` 是同一份資料的兩種形狀：前者是整週 JSONB 快照，後者在 confirm 時逐日寫入，供單日評價使用（`backend/meal_planning/interface/draft_router.py`）。legacy `POST /meal-plans` 不寫 `weekly_meal_plan_days`（`backend/meal_planning/interface/router.py`）。
- `gemini_usage` 以台北日期計數，呼叫 Gemini 前預留、失敗不退回；全站上限以 advisory lock 序列化（`backend/intake/infrastructure/quota.py`）。
- `price_comparisons` 只存 `demo` 與 `verified`；即時查價結果是暫時資料，不寫 DB（`backend/pricing/infrastructure/live_markets.py`）。

### 8.3 非 DB 的持久資料

**表：非 DB 的持久資料**

| 資料 | 位置與格式 | 寫入者 | 證據 |
|---|---|---|---|
| 報價快取 | `$M6_MARKET_CACHE/<食材>.json`：`{observed_at, rows:[{store, products}]}`，與 `amis.json`；超過 24 小時視為無效，超過 1 小時列入刷新 | 背景執行緒，`tmp` 寫完再 `replace` 原子更新 | `backend/pricing/infrastructure/price_cache.py` |
| 頭像 | `AVATAR_DIRECTORY` 內的檔案，DB 只存 URL | `POST /users/me/avatar` | `backend/identity/avatar.py` |
| 食譜種子 | `data/recipes/freshchef_catalog.json`、`official_recipes.json`，由 scripts 匯入 `recipe_catalog` | CLI | `deploy/api.Dockerfile:25` |

---

上一份：[03 資料流與時序](03-flows-and-sequences.md)　｜　[回索引](../system-design.md)　｜　下一份：[05 外部整合、安全與營運](05-integrations-security-ops.md)
