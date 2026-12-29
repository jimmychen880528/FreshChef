# FreshChef 程式碼地圖

> 狀態：**backend 重整已執行**（[backend-ddd-plan.md](backend-ddd-plan.md) 步驟 0-14，2026-12-25）。本文 §1-§3 描述執行後的實際目錄；§4 保留重整前提案的新舊對照做歷史參考；§5 是仍待處理的檔名問題。
> 基準：分支 `refactor/architecture-restructure`，HEAD `16da594`，`git ls-files` 共 993 個追蹤檔（2026-12-25）。
> 相關文件：[api-map.md](api-map.md)、[data-flow.md](data-flow.md)、[class-diagrams.md](class-diagrams.md)、[system-design.md](system-design.md)、[review-2026-12-24.md](review-2026-12-24.md)。

---

## 1. 專案一覽

### 1.1 頂層樹（depth 2）

圖例：`[R]` 執行期（會進 Docker 映像或被 app 讀取）、`[B]` 建置 / CI / 本機工具、`[D]` 文件、`[DATA]` 資料。

```
FreshChef/
├─ backend/            [R]    FastAPI 後端（174 個追蹤檔：148 個 .py + m2 的 23 + data 的 3）
│  ├─ main.py models.py       app 工廠、ORM 註冊表（根層只允許這兩個，加 __init__.py）
│  ├─ kernel/ integrations/   最底層：共用核心、對外適配器
│  ├─ 12 個 context 套件      identity household food_knowledge inventory intake recipes
│  │                          meal_planning shopping pricing nutrition notifications ops
│  ├─ m2/                     vendored 的拍照辨識引擎（有 MANIFEST.sha256，不改）
│  └─ data/                   storage_rules.json、ingredient_names_200.json、ingredients-200.csv
├─ frontend/           [R]    Vite + TypeScript 前端（337 檔，其中 304 張食材圖）
│  ├─ src/ (26 檔)            member.ts / admin.ts 兩個入口
│  └─ public/assets/          ingredients/*.webp x304、cat.svg
├─ alembic/            [R]    DB migration，0001-0013
├─ database/           [DATA] 001_schema.sql、seed.sql、mysql_*_reference.sql、recipes/ 原始食譜資料（163 檔）
├─ data/recipes/       [R]    4 份食譜 JSON（兩份被 Docker 映像 COPY）
├─ templates/          [DATA] verified_prices.csv（採買價格匯入範本）
├─ deploy/             [R]    api / cloud / web 三個 Dockerfile、nginx.conf、logging.json、啟動腳本
├─ scripts/            [B]    35 支維運 / 匯入 / gate 腳本（含兩支快照腳本；api 映像會整包 COPY）
├─ tests/              [B]    102 檔：82 個 test_*.py（含 26 個 test_pg_*，需要 PostgreSQL）+ fixtures
├─ e2e/                [B]    Playwright 瀏覽器 E2E 的 fixture 與流程（4 檔）
├─ postman/            [B]    Postman collection（check_structure 寫死）
├─ docs/               [D]    124 檔（其中 archive 67 檔、architecture 15 檔）
├─ .github/            [B]    ci.yml、deploy-pages.yml、issue / PR 範本
├─ compose.yaml                 [B] 基底：PostgreSQL
├─ compose.full.yaml            [B] 疊在基底上：api + web
├─ compose.test.yaml            [B] pytest 用的 PG（5434）
├─ compose.e2e.yaml             [B] 瀏覽器 E2E 獨立環境
├─ compose.restore.yaml         [B] 備份還原演練（獨立、無網路）
├─ compose.demo.yaml            [B] 期末展示（獨立 standalone）
├─ compose.w2.yaml              [B] W2 本機環境的映像名 override
├─ compose.w2.mock.yaml         [B] W2 用 mock M2 取代 api command
├─ pyproject.toml uv.lock       [B] Python 依賴與鎖檔
├─ requirements-e2e.txt         [B] 瀏覽器 E2E 的 pip 依賴（CI 與 check_repository 引用）
├─ alembic.ini .python-version .nvmrc .env.example .dockerignore .gitattributes .gitignore
├─ Start-M6.cmd                 [B] 某位成員本機啟動 M6 的 Windows 批次檔（無人引用）
└─ README.md CHANGELOG.md       [D]
```

### 1.2 其他資料夾（depth 3，大目錄以數量代替）

```
frontend/
├─ index.html admin.html vite.config.ts tsconfig.json package.json package-lock.json
├─ public/assets/ingredients/        304 張 .webp
├─ public/assets/cat.svg
└─ src/                              26 檔（未動）
   ├─ 入口      member.ts admin.ts
   ├─ 共用      api.ts common.ts
   ├─ 功能      dashboard inventory recipes shopping shopping_actions market market_rules
   │            meal_plans nutrition notifications household ratings recognition
   │            photo-intake intake-storage ingredient-art ingredient-art-map
   │            admin_prices admin_status
   └─ 樣式      style.css integration.css weekly_history.css

tests/
├─ conftest.py w2_m2_mock.py w2_m2_smoke.py
├─ fixtures/api_snapshot.json models_snapshot.json     重構護欄用的快照
├─ fixtures/photo_intake/samples/                      README.md + 14 張 Screenshot*.png
└─ test_*.py                                           82 檔（其中 test_pg_*.py 26 檔）
   護欄：test_api_snapshot（86 條路由 + OpenAPI 雜湊）、test_models_equivalence（32 張表）、
         test_layering（6 個架構測試）、test_inventory_domain（16 個不連 DB 的聚合測試）

scripts/                              35 檔
├─ gate / CI   check_structure check_repository check_frontend check_junit check_docker check_db
│              check_services check_observability_runtime release_acceptance release_pg_preflight
├─ 快照        api_snapshot models_snapshot（隨護欄測試新增）
├─ 資料匯入    import_official_recipes import_recipe_library import_freshchef_catalog
│              import_curated_recipes import_wikibooks_recipes import_nutrition
│              import_verified_prices enrich_recipe_catalog normalize_catalog_traditional
│              restore_wikibooks_content build_w2_category_lexicon seed
├─ 維運        backup_restore backup_ci_fixture schema_state create_admin demo_init
│              demo_environment setup_dependencies run_browser_e2e
└─ 個人 / 本機  m6_local.py start_w2.ps1 acceptance.ps1

deploy/   api.Dockerfile cloud.Dockerfile web.Dockerfile nginx.conf logging.json
          docker_runtime.py cloud_start.py

docs/
├─ 根目錄    README.md api_extensions.md FreshChef_API_V1.3.5.yaml W2_M2_API.yaml W2_PHOTO_INTAKE_API.yaml
├─ api/ (1) architecture/ (15) database/ (2) features/ (m2..m7，共 11)
├─ guides/ (3) operations/ (10) product/ (10：PRD.md + original-spec-v1.3.5/ 9 檔)
└─ archive/ 67 檔
   ├─ evidence/              37 檔（測試證據，以數量代替）
   ├─ handover-2026-12-12/   18 檔（交接包）
   └─ migration-history/     11 檔（BATCH*/MIGRATION 紀錄）

database/
├─ 001_schema.sql seed.sql mysql_schema_reference.sql mysql_seed_reference.sql
└─ recipes/ (163 檔)
   ├─ gov_*/ 38 個來源資料夾（各 csv + json + 來源與授權說明.txt）
   ├─ 手工整理的 7 個蔬菜資料夾與 common_ingredients/
   ├─ catalog/freshchef_catalog.json   (3.8 MB，與 data/recipes/freshchef_catalog.json 逐位元相同)
   ├─ db/        build_sql.py data.sql(8.5 MB) export_catalog.py import_catalog.py schema.sql w2_rules.py
   │             master_200.txt gov_images_來源.py 說明.md
   └─ w2_audit/  audit_163.csv ingredient-names-200.txt per_ingredient.json ri.tsv

data/recipes/   freshchef_catalog.json official_recipes.json recipe_library_w2.json wikibooks_curated.json
alembic/        env.py script.py.mako versions/0001_baseline ... 0013_gemini_usage
.github/        workflows/{ci.yml,deploy-pages.yml} ISSUE_TEMPLATE/ PULL_REQUEST_TEMPLATE.md
```

---

## 2. backend/ 現況

### 2.1 實際目錄樹（行數為執行後的 `wc -l`，不含 `__init__.py`）

```
backend/
├─ __init__.py
├─ main.py                    150  app 工廠：掛 15 個 router、middleware、DomainError / APIError handler、OpenAPI 合併
├─ models.py                   20  ORM 註冊表：只 import 各 context 的 models，讓 Base.metadata 完整
│
├─ kernel/                         最底層，不 import 任何 context、不 import 上層
│  ├─ db.py 46            Base、MasterFields、engine、transaction
│  ├─ security.py 58      JWT：Claims、require(role)、digest、key
│  ├─ errors.py 20        APIError、DomainError、fail
│  ├─ deps.py 19          days_value、bool_query
│  ├─ envelope.py 13      ok、message、utc
│  ├─ schemas.py 38       StrictBody、ID、MasterCreate / MasterPatch
│  ├─ clock.py 29         today_tw、Clock Protocol、TaiwanClock、FixedClock
│  ├─ ratelimit.py 31     Limiter、rate
│  ├─ observability.py 188  Monitor、ObservabilityMiddleware、observe_service
│  ├─ http_safety.py 77   ResponseSafetyMiddleware、security_headers
│  ├─ numbers.py 12       decimal_number
│  ├─ settings.py 13      pages_origin
│  └─ paths.py 6          REPO_ROOT、DATA_DIR
│
├─ integrations/                   對外世界的適配器，只依賴 kernel
│  ├─ http.py 19          NoRedirect、strict_json
│  ├─ llm/client.py 194   LLMClient：Gemini + Ollama + fallback
│  ├─ llm/openai_compat.py 83   OpenAI-compatible 單次 generate
│  └─ mail/smtp.py 52     寄信
│
├─ identity/                       Generic，平鋪
│  ├─ router.py 167  avatar.py 95  schemas.py 47  models.py 55
│  ├─ service.py 43       issue、authorized（交易 + 會話檢查）、audit、user_data
│  └─ api.py 2            公開面：ROLES、audit、authorized、issue、user_data
├─ household/                      Supporting，平鋪
│  ├─ router.py 94  kitchenware.py 81  schemas.py 54  models.py 38
│  └─ api.py 47           restrictions_for、廚具查詢、create_default_settings
├─ food_knowledge/                 Supporting，domain 為主
│  ├─ domain/             allergens diets food_names health matching reference_lists storage_rules synonyms（純函式）
│  ├─ infrastructure/models.py   FoodCategory、FoodCatalog、FoodCatalogCategory
│  ├─ interface/admin_router.py  食材分類管理端
│  └─ api.py 90           normalize / canonical / 同義詞 / 目錄查詢
├─ inventory/                      Core，完整 DDD（唯一一個）
│  ├─ domain/             stock_batch events ports factory expiry errors
│  ├─ application/use_cases.py
│  ├─ infrastructure/     repository mapper models read_queries wiring food_knowledge_adapter
│  ├─ interface/          router schemas presenters
│  └─ api.py 61           add_batch、remaining_batches、expiring_batches、lock_batch、record_cooking_use ...
├─ intake/                         Supporting，ACL（拍照辨識）
│  ├─ infrastructure/     m2_acl（m2 的宿主接線）category_projection image_rules quota models
│  └─ interface/          router schemas
├─ recipes/                        Core，務實分層（沒有 domain/）
│  ├─ application/        rules(443) chat(394) preferences rerank translate chat_settings
│  ├─ infrastructure/     mealdb_source web_recipes library rating_store models
│  ├─ interface/          router(611) schemas
│  └─ api.py 39           missing_ingredients、catalog_entries、rating_rows ...
├─ meal_planning/                  Core，務實分層（有 domain/，沒有 api.py）
│  ├─ domain/             measures(單位換算、份量) allocation(庫存分配) search(排程搜尋與評分)
│  ├─ application/        planner(319) catalog stock preferences
│  ├─ infrastructure/models.py   WeeklyMealPlan、WeeklyMealDay
│  └─ interface/          router(確認方案) draft_router(草稿 / 簽章快照) schemas
├─ shopping/                       Supporting，平鋪
│  ├─ router.py 79  actions.py 79  rules.py 11  schemas.py 77  models.py 18
│  └─ api.py 3            merge_pending、shopping_list、ConfirmedItems
├─ pricing/                        Core，務實 + ACL
│  ├─ domain/             quotes admin_rules verified_import
│  ├─ infrastructure/     live_markets(430) price_cache amis repository models
│  ├─ interface/          router schemas
│  └─ api.py 5            get_offers、compare、live_prices、select_quotes ...
├─ nutrition/              router rules models（平鋪，無 api）
├─ notifications/          router rules schemas models（平鋪，無 api）
├─ ops/router.py 132       健康檢查 / 系統狀態（平鋪，無 api）
│
├─ m2/                     vendored，不改（MANIFEST.sha256）
└─ data/                   storage_rules.json ingredient_names_200.json ingredients-200.csv
```

### 2.2 深度規則

| 規則 | 說明 |
|---|---|
| 最深 3 層 | `backend/<context>/<layer>/<file>.py`；平鋪 context 只有 2 層 |
| 四層只在有真實領域規則時才長出 | `domain` / `application` / `infrastructure` / `interface`；其他 context 平鋪 |
| `domain/` 只放純程式 | 只能 import 標準庫、`kernel`、自己的 `domain`；不得 import `fastapi`、`sqlalchemy`、`pydantic`、`starlette`、`httpx`、`psycopg`。依賴 pydantic 或別的 context 的規則放 `application/` |
| context 之間只經 `api.py` | 對方的 `domain`、`infrastructure`、`models`、`router` 都是私有 |
| 底層 | `kernel` 不 import 任何東西；`integrations` 只 import `kernel` 與自己 |
| 根層 | 只允許 `__init__.py`、`main.py`、`models.py` |

以上由 `tests/test_layering.py` 的 AST 測試與 `.importlinter` 的 15 條 import-linter 契約（`uv run lint-imports`，並由 `test_layering.py` 呼叫，所以 CI 的 pytest 也會跑）自動檢查，兩套工具互相獨立。

### 2.3 context 形狀與規模

| context | 分類 | 層次 | `api.py` | `.py` 檔 | 行數 |
|---|---|---|---|---:|---:|
| `inventory` | Core | 完整四層 | 有 | 22 | 944 |
| `recipes` | Core | application / infrastructure / interface | 有 | 18 | 2720 |
| `meal_planning` | Core | application / infrastructure / interface | 無 | 13 | 1111 |
| `pricing` | Core | domain / infrastructure / interface | 有 | 15 | 946 |
| `food_knowledge` | Supporting | domain / infrastructure / interface | 有 | 15 | 952 |
| `intake` | Supporting | infrastructure / interface | 無 | 10 | 437 |
| `household` | Supporting | 平鋪 | 有 | 6 | 315 |
| `shopping` | Supporting | 平鋪 | 有 | 7 | 268 |
| `nutrition` | Supporting | 平鋪 | 無 | 4 | 139 |
| `identity` | Generic | 平鋪 | 有 | 7 | 410 |
| `notifications` | Generic | 平鋪 | 無 | 5 | 98 |
| `ops` | Generic | 平鋪 | 無 | 2 | 133 |
| `kernel` | 共用核心 | 平鋪 | - | 14 | 551 |
| `integrations` | 對外適配器 | 平鋪 + 子套件 | - | 7 | 351 |

檔數與行數含 `__init__.py` 與 `models.py`。

### 2.4 護欄

| 測試 | 鎖定的東西 |
|---|---|
| `tests/test_api_snapshot.py` | 86 條路由、註冊順序、OpenAPI 雜湊（快照 `tests/fixtures/api_snapshot.json`，由 `scripts/api_snapshot.py` 產生） |
| `tests/test_models_equivalence.py` | 32 張表的逐表結構（快照 `tests/fixtures/models_snapshot.json`，由 `scripts/models_snapshot.py` 產生）、`import backend.models` 後 `Base.metadata` 表數一致 |
| `tests/test_layering.py` | §2.2 的深度與方向規則，含一個「故意製造違規」的探針測試 |
| `tests/test_inventory_domain.py` | `StockBatch` 聚合的 16 個不連 DB 單元測試 |

### 2.5 仍存在的問題

1. **`recipes/domain/rules.py` 約 440 行、`chat.py` 394 行仍是大檔**；`recipes` 與 `meal_planning` 已把純規則抽進 `domain/`、把推薦流程拆出 router，並補上評價、料理紀錄、週菜單三個聚合與 repository port（見 [backend-ddd-plan.md](backend-ddd-plan.md) §0.4）。
2. **`inventory/infrastructure/read_queries.py` 的 `pending_shopping_count`** 仍是對 `shopping_items` 的跨 context 原生 SQL（有 TODO）。
3. **`identity` 與 `household` 互相 import 對方的 `api`**。
4. **`ingredient_usage_logs` 沒有 ORM class**（`text()` 寫入）。
5. **兩套 LLM 入口仍並存**：`integrations/llm/client.py`（Gemini / Ollama）與 `openai_compat.py`（OpenAI-compatible）；視覺辨識另走 `m2/gemini_e_core.py`（經 `intake/infrastructure/m2_acl.py`）。
6. **`recipes` 內部仍有函式內延遲 import 的循環**（見 [class-diagrams.md](class-diagrams.md) §5.4）。
7. **`meal_planning/interface/draft_router.py` 的 router 沒有 `/api/v1` prefix**，由 `meal_planning/interface/router.py` 掛入時才加；與其他 router 不一致。

---

## 3. 重整已做了什麼、還剩什麼

### 3.1 已完成

backend 15 個步驟（0-14）的逐步結果、commit、與規劃的差異、心得都在 [backend-ddd-plan.md](backend-ddd-plan.md) §0，這裡不重複。重點：

- 66 個平鋪模組與 `api/`、`core/` 全部進入 context 或 `kernel` / `integrations`；根層只剩 `main.py`、`models.py`。
- 所有舊路徑 shim（57 個 `sys.modules` 別名與 3 個相容模組）已刪除，tests、scripts、e2e、deploy、alembic 改用新路徑。
- 路由、路由順序、OpenAPI 與資料表都與重整前一致。

### 3.2 仍待處理

| 項目 | 狀態 |
|---|---|
| `recipes`、`meal_planning` 戰術 DDD 深化 | 未做 |
| repo 層級的檔名問題 | 未做，見 §5 |
| 資料夾整理（D4：catalog 正本、`database/recipes` 去留） | 未做 |
| `frontend/` 重整（review F1-F5） | 未做 |
| `scripts/` 分層（D8）、`tests/` 加 `pg` marker（D9） | 未做 |

---

## 4. 重整前提案的新舊對照（已執行，僅供歷史參考）

重整前的 backend 共 66 個平鋪模組加 `api/`、`core/`。下表是實際執行的結果；與當時提案的 `modules/` 結構不同，最終採用 [backend-ddd-plan.md](backend-ddd-plan.md) 的 bounded context 結構。完整逐檔結果可用 `git diff -M --name-status f8ee6dc HEAD -- backend` 重現。

| 舊檔（`backend/` 下） | 新位置 | 備註 |
|---|---|---|
| `db`、`security`、`errors`、`clock`、`http_safety`、`observability`、`cloud`、`api/deps`、`api/envelope`、`core/paths`、`core/ratelimit` | `kernel/{db,security,errors,clock,http_safety,observability,settings,deps,envelope,paths,ratelimit}.py` | `cloud.py` 改名為 `settings.py`；`inventory_schemas` 的 `StrictBody` 抽成 `kernel/schemas.py` |
| `core/audit` | `identity/service.py`（`audit`） | 解掉 core 反向依賴 `models` |
| `ai_provider`、`llm_client`、`mail_provider` | `integrations/llm/openai_compat.py`、`integrations/llm/client.py`、`integrations/mail/smtp.py` | `NoRedirect`、`strict_json` 抽成 `integrations/http.py` |
| `auth`、`avatar`、`schemas` | `identity/router.py`、`identity/avatar.py`、`identity/schemas.py` | |
| `family`、`household_schemas`、`masters` | `household/router.py`、`household/schemas.py`、`household/kitchenware.py` | 食材分類管理端拆到 `food_knowledge/interface/admin_router.py` |
| `synonyms`、`ingredient_master`、`food_match`、`allergen_tags`、`allergen_supplement`、`diets`、`health_rules`、`master_lists`、`inventory_rules`（儲存規則部分） | `food_knowledge/domain/{synonyms,food_names,matching,allergens,diets,health,reference_lists,storage_rules}.py` | `allergen_tags` 併入 `allergens.py` |
| `ingredients`、`inventory_schemas`、`inventory_rules`（效期計算部分） | `inventory/interface/{router,schemas}.py`、`inventory/domain/*`、`inventory/application/use_cases.py`、`inventory/infrastructure/*` | 試點：完整 DDD；`ingredients.py` 已刪除 |
| `recognition`、`recognition_rules`、`recognition_categories`、`recognition_quota`、`m2_host` | `intake/interface/router.py`、`intake/infrastructure/{image_rules,category_projection,quota,m2_acl}.py` | `m2_host` 變成 ACL |
| `recipes`、`recipe_rules`、`recipe_schemas`、`recipe_chat`、`chat_settings`、`preferences`、`llm_rerank`、`recipe_translate` | `recipes/interface/{router,schemas}.py`、`recipes/application/{rules,chat,chat_settings,preferences,rerank,translate}.py` | 規則放 `application/`，因為依賴 pydantic 與其他 context |
| `rating_store`、`recipe_library`、`recipe_sources`、`web_recipes` | `recipes/infrastructure/{rating_store,library,mealdb_source,web_recipes}.py` | |
| `meal_plans`、`weekly`、`meal_plan_rules`、`meal_plan_schemas` | `meal_planning/interface/{router,draft_router,schemas}.py`、`meal_planning/domain/planner.py` | |
| `weekly_catalog`、`weekly_stock`、`weekly_search`、`weekly_preferences` | `meal_planning/application/{catalog,stock,search,preferences}.py` | |
| `shopping`、`shopping_actions`、`shopping_schemas` | `shopping/{router,actions,schemas}.py` | |
| `prices`、`price_schemas`、`price_admin_rules`、`verified_price_rules`、`shopping_rules` | `pricing/interface/{router,schemas}.py`、`pricing/domain/{admin_rules,verified_import,quotes}.py` | `shopping_rules` 的報價選取成為 `pricing/domain/quotes.py` |
| `shopping_live`、`weekly_prices`、`weekly_amis` | `pricing/infrastructure/{live_markets,price_cache,amis}.py` | |
| `nutrition`、`nutrition_rules` | `nutrition/{router,rules}.py` | |
| `notifications`、`notification_rules` | `notifications/{router,rules}.py` | |
| `ops` | `ops/router.py` | |
| `models`（331 行單檔） | 各 context 的 `models.py`（或 `infrastructure/models.py`）；`models.py` 變註冊表 | 32 張表不變 |
| `m2/`、`data/` | 不動 | MANIFEST、`.gitattributes`、seed 依賴 |

---

## 5. 檔名檢視（整個 repo，尚待處理的部分）

建議欄：**now** = 現在就改（與 backend 無關、風險低）、**leave** = 保持原樣。backend 內的檔名問題（`ai_provider` / `llm_client` 雙入口位置、`weekly_*` 對 `meal_plan_*`、`m2_host` 對 `m2/`、`ops.py` / `cloud.py` 無領域資訊等）已隨重整消失。

### 5.1 重整已解決

| 項目 | 結果 |
|---|---|
| `backend/m2_host.py` | 成為 `backend/intake/infrastructure/m2_acl.py` |
| `weekly_*`、`meal_plan_*` 兩套命名 | 統一在 `backend/meal_planning/` |
| `weekly_prices`、`weekly_amis`（其實是價格來源） | 移到 `backend/pricing/infrastructure/` |
| `recognition*`（辨識） | 移到 `backend/intake/` |
| `scripts/m6_local.py` 引用的 `backend.weekly_prices` | 已改為新路徑（檔名本身仍是代號，見 §5.2） |
| `tests/w2_m2_mock.py`、`w2_m2_smoke.py` 引用的 `backend.m2_host` | 已改為新路徑（檔名本身仍是代號，見 §5.2） |

### 5.2 中文 / 空白 / 代號進檔名（仍存在）

| 目前名稱 | 問題 | 建議名稱 | 風險 | 建議 |
|---|---|---|---|---|
| `tests/test_pg_m7採買與比價.py` | 中文檔名；`m7` 是代號；與 `test_pg_shopping.py`、`test_pg_prices.py` 並存，看不出差別 | `tests/test_pg_shopping_pricing_flow.py` | Low | now（同步改 `docs/features/archive/shopping-pricing/store-integration.md`、`docs/product/PRD.md`） |
| `e2e/m7採買與比價_browser.py` | 同上 | `e2e/shopping_pricing_browser.py` | Low | now |
| `Start-M6.cmd`（根目錄） | 個人機器專用，硬編碼路徑，無人引用 | 刪除，或移到 `tools/local/` | Low | now（D6） |
| `scripts/m6_local.py` | 代號 | `scripts/local_weekly_menu.py` | Low | now |
| `scripts/start_w2.ps1` | `w2` 是衝刺週次 | `scripts/start_local_stack.ps1` 或隨 compose.w2 處理 | Low | now（D5） |
| `scripts/acceptance.ps1` | 註解寫 `Batch 10`，與 `release_acceptance.py` 容易混淆 | 確認被涵蓋後刪除 | Low | leave（先問 D6） |
| `scripts/build_w2_category_lexicon.py` | `w2` 代號；依賴 vendored `m2/data/w2_recognition_categories.json` | 不改（連動 MANIFEST） | High | leave |
| `compose.w2.yaml`、`compose.w2.mock.yaml` | `w2` 衝刺代號；合計 12 行；不是 CI 或 `check_repository` 必要項 | 併入 `compose.full.yaml` 的 profile，或刪除（D5） | Low | now |
| `tests/w2_m2_mock.py`、`tests/w2_m2_smoke.py` | `w2_m2` 代號；不是 `test_*`，放在 tests 根目錄易誤認為測試 | `e2e/photo_intake_mock.py`、`e2e/photo_intake_smoke.py` | Med（`compose.w2.mock.yaml` 引用） | 隨 compose.w2 一起 |
| `tests/test_w2_intake_workflow.py`、`test_w2_category_lexicon.py`、`test_m3_w2_storage.py`、`test_m4_w2.py`、`test_pg_m4_w2.py`、`test_m6_cache.py` | 名稱含 `w2` / `m3` / `m4` / `m6` 代號 | `test_photo_intake_workflow.py`、`test_category_lexicon.py`、`test_inventory_storage_rules.py`、`test_today_recommendation.py`、`test_pg_today_recommendation.py`、`test_price_cache.py` | Low | now |
| `backend/m2/`、`backend/m2/data/w2_recognition_categories.json` | vendored、有 MANIFEST | 不改；`backend/m2/README.md` 首行說明「M2 = 拍照辨識」 | High | leave |
| `database/recipes/db/gov_images_來源.py` | 中文檔名的 `.py` | `gov_images_source.py`（授權說明檔保留中文） | Low | now |
| `tests/fixtures/photo_intake/samples/Screenshot 2026-12-19 at 18.13.12.png`（x14） | 空白與時間戳，Windows 與 shell 都不友善 | `sample_01.png` ... `sample_14.png` | Low-Med（先 grep 測試是否點名） | now |

### 5.3 frontend/src 命名混用（未動）

26 個檔中：連字號 4 個（`ingredient-art-map.ts`、`ingredient-art.ts`、`intake-storage.ts`、`photo-intake.ts`），底線 9 個（`admin_prices`、`admin_status`、`market_rules`、`meal_plans`、`shopping_actions` 等），其餘單字。`weekly_history.css` 沿用舊代號，而對應的 `meal_plans.ts` 已改名。

| 目前名稱 | 建議名稱 | 風險 | 建議 |
|---|---|---|---|
| `ingredient-art-map.ts`、`ingredient-art.ts`、`intake-storage.ts`、`photo-intake.ts` | 全改 underscore | Low | now（同一 commit 改 `scripts/check_frontend.py` 的檔名清單與 docs 引用） |
| `weekly_history.css` | `meal_plans.css`（`src/meal_plans.ts:1` 引用） | Low | now |
| `integration.css` | 內容是圖鑑 / 採買 / 通知等整合樣式，名稱無資訊；`features.css` | Low | leave（review F4 一併處理） |
| `market.ts`、`market_rules.ts` | 對齊後端的 `pricing` 改為 `pricing*`（backend 的 `pricing/` 已落地，前提已滿足） | Low | 可做 |
| `member.ts`、`admin.ts` | 不改 | Med | leave |

### 5.4 資料資料夾與重複檔（未動，已用 sha256 驗證）

| 檔案 | 結論 |
|---|---|
| `data/recipes/freshchef_catalog.json` | 基準 |
| `database/recipes/catalog/freshchef_catalog.json` | **與基準逐位元相同**（3,794,608 bytes） |
| `data/recipes/official_recipes.json` | 與基準大小相同、24 個位元組不同，不是重複；兩份都被 Docker 映像 COPY |
| `database/recipes/db/master_200.txt` | 與 `database/recipes/w2_audit/ingredient-names-200.txt` 逐位元相同 |
| `backend/data/ingredient_names_200.json` | 同一份名單的 json dict 格式，不能互換 |

| 目前名稱 | 問題 | 建議 | 風險 | 建議 |
|---|---|---|---|---|
| `database/recipes/catalog/freshchef_catalog.json` | 與 `data/recipes/` 的 3.8 MB 副本重複 | 刪除，並把 `db/export_catalog.py`、`db/import_catalog.py` 預設路徑指向 `data/recipes/` | Low-Med | now（D4） |
| `database/recipes/w2_audit/ingredient-names-200.txt` | 與 `db/master_200.txt` 相同 | 刪除 | Low | now |
| `database/recipes/w2_audit/` 其餘 | 審計暫存 | 移到 `docs/archive/` 或刪除 | Low | now（D4） |
| `database/recipes/db/data.sql`（8.5 MB） | 由 `build_sql.py` 產生，不應追蹤 | 移出版控 | Low | now（D4） |
| `data/recipes/` 兩份 catalog | 名字看不出誰是正本 | 決策 D4 | Med | leave 至 D4 |
| `data/recipes/recipe_library_w2.json` | `w2` 代號 | `recipe_library_extended.json`（同步 `scripts/import_recipe_library.py`、`import_official_recipes.py`） | Low | now |
| `backend/data/ingredients-200.csv` vs `ingredient_names_200.json` | 同資料兩種格式、hyphen / underscore 混用 | 統一為 `ingredients_200.csv`（`scripts/seed.py` 引用） | Low | now |
| `database/recipes/gov_*`（38 個資料夾） | 縮寫命名、看不出來源機關 | 歸入 `raw/`，與 D4 一起 | Low | leave |
| 資料夾 `data/`、`database/`、`backend/data/`、`templates/` | 四個「資料」位置，新人分不清 | 整理（D4） | Med | leave 至 D4 |

### 5.5 根目錄與 docs

| 目前名稱 | 問題 | 建議 | 風險 | 建議 |
|---|---|---|---|---|
| `compose.*.yaml`（8 個） | 3 個 overlay、5 個獨立，新人不知道用哪個 | 主線 `compose.yaml` + `compose.full.yaml` 留根目錄，其餘移到 `deploy/compose/`；w2 兩個見 D5 | Med（引用多） | leave，或 D5 |
| `requirements-e2e.txt` | 第二套依賴宣告，`playwright==1.62.0` 在兩處 | 併入 `pyproject.toml` 的 dependency-group（D7） | Med | leave |
| `postman/FreshChef_Modern_Batch07.postman_collection.json` | 名稱帶 `Batch07`；`check_structure.py` 寫死 | `FreshChef.postman_collection.json` | Low-Med（gate 鎖定） | leave |
| `templates/` | 只有 1 個 csv | `data/templates/` | Low | leave |
| `docs/W2_M2_API.yaml`、`docs/W2_PHOTO_INTAKE_API.yaml` | 衝刺代號；被 `backend/main.py`、兩個 Dockerfile、`.dockerignore` 引用 | `photo_intake_api.yaml`、`photo_intake_extra_api.yaml` | Med | 單獨一個 PR |
| `docs/features/archive/inventory/api-draft.md`、`m4-recommendation/w1-expiry-mvp.md`、`w2-today-recommendation.md` | 衝刺週次進檔名 | `api-draft.md`、`expiry-mvp.md`、`today-recommendation.md` | Low | now |
| `docs/FreshChef_API_V1.3.5.yaml`、`docs/api_extensions.md`、`docs/archive/` 內中文檔名、`docs/product/original-spec-v1.3.5/` | 被 runtime / gate 讀取，或封存內容 | 不改 | - | leave |
| `scripts/` 35 支平鋪 | `check_*`、`import_*`、維運、本機混在同層 | 不分層（D8），改補 `scripts/README.md` 表列用途 | High | leave |
| `tests/test_pg_*.py`（26）與其他混在同層 | 靠檔名前綴區分 | 加 pytest marker `pg`（D9） | Med | leave |

### 5.6 建議順序

1. **一個低風險 PR**：§5.2 的 `m7` 兩檔改英文、4 個前端 hyphen 檔改 underscore（同步 `check_frontend.py`）、`weekly_history.css`、`docs/features/*/w*-*.md`、兩份已證實重複的檔、Screenshot 樣本。
2. **資料整理（D4）**：決定 catalog 正本與 `database/recipes` 的去留，之後才碰 Dockerfile 與 `.dockerignore`。
3. **可選**：compose 搬移（D5）、`requirements-e2e.txt` 併入（D7）、前端 `features/` 重整、`recipes` 與 `meal_planning` 戰術 DDD。

### 5.7 待 owner 決定的事項

| # | 決策 | 建議 |
|---|---|---|
| D4 | `database/recipes/catalog` 與 `data/recipes` 的正本；`gov_*`、`data.sql`、`w2_audit` 的去留 | 先刪已證實重複的兩份；`official_recipes.json` 為準；`data.sql` 移出版控；Docker 映像與匯入腳本同一 PR 改 |
| D5 | `compose.w2*.yaml` 與 `start_w2.ps1` 是否還需要 | 刪除或併入 compose.full 的 profile |
| D6 | `Start-M6.cmd`、`scripts/m6_local.py`、`scripts/acceptance.ps1` | `Start-M6.cmd` 刪除；`m6_local.py` 移到 `tools/local/`；`acceptance.ps1` 確認後刪 |
| D7 | `requirements-e2e.txt` 是否併入 `pyproject.toml` | 併入 |
| D8 | scripts/ 是否分層 | 不分 |
| D9 | tests 是否加 `pg` marker | marker |

（D1-D3、D10-D12 已隨 backend 重整決定或消失。）

---

附註：行數與檔案數取自 `git ls-files` 與 `wc -l`（2026-12-25）；重複檔以 `sha256sum` 與 `cmp` 驗證。
