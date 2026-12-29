# 02 容器與元件

> 範圍：§3–§4

本篇說明執行時有哪些容器（C4 Level 2），以及後端程式內部怎麼分組（C4 Level 3），以及已實作的 bounded context 分層與依賴規則。各模組的類別與函式細節見 [class-diagrams.md](../class-diagrams.md)，檔案與目錄導覽見 [codebase-map.md](../codebase-map.md)，前端見 [frontend.md](../frontend.md)。

上一份：[01 概述與系統脈絡](01-overview-and-context.md)　｜　[回索引](../system-design.md)　｜　下一份：[03 資料流與時序](03-flows-and-sequences.md)

---

## 3. C4 Level 2：Container

這張圖回答：執行時有哪些容器與儲存體，瀏覽器的請求怎麼到達 API 與資料庫。

```mermaid
flowchart TB
  browser["瀏覽器<br/>index.html 會員 / admin.html 管理者"]
  pagesSite["GitHub Pages<br/>選配：靜態 dist + VITE_API_ORIGIN"]

  subgraph compose ["Docker Compose 專案 freshchef-modern"]
    web["web<br/>nginx 1.28-alpine :8080<br/>Vite 產出的靜態檔 + 同源反向代理"]
    api["api<br/>FastAPI on Uvicorn 單一程序 :8000<br/>python 3.12-slim, UID 10001"]
    chromium["Chromium headless<br/>Playwright 子程序，位於 api 容器內"]
    migrate["migrate 一次性 job<br/>alembic upgrade head + check_db"]
    pg[("postgres<br/>PostgreSQL 16")]
    pgvol[("pg_data volume")]
    mkvol[("m6_markets volume<br/>/app/instance/markets/cache")]
    avatar[("bind mount<br/>instance/avatars")]
  end

  ext["外部 HTTPS 服務<br/>Gemini Tavily TheMealDB 賣場 AMIS SMTP"]
  ollamaHost["Ollama<br/>主機或區網服務，選配"]

  browser -->|"127.0.0.1:5173"| web
  browser -.->|"Pages 模式：CORS 直連 API"| api
  pagesSite -.-> browser
  web -->|"/api /media /docs /openapi.*<br/>proxy_read_timeout 150s"| api
  api -->|"psycopg pool"| pg
  migrate --> pg
  pg --- pgvol
  api --- mkvol
  api --- avatar
  api -->|"好市多查價"| chromium
  chromium --> ext
  api --> ext
  api -.-> ollamaHost
```

**表：容器清單**

| Container | 技術與設定 | 責任 | 證據 |
|---|---|---|---|
| web | nginx 1.28-alpine，非 root，`read_only`，`client_max_body_size 8m`，靜態頁 CSP，隱私 log format（不記 URL/IP） | 提供 member/admin 兩個入口；把 `/api/`、`/media/`、Swagger 代理到 api | `deploy/web.Dockerfile`、`deploy/nginx.conf:8-10,25-60` |
| api | Uvicorn 單一程序（沒有 `--workers`），`--no-proxy-headers --no-access-log`，JSON 日誌設定 | 全部 HTTP API、外部整合、背景價格刷新執行緒 | `deploy/docker_runtime.py:49-67`、`deploy/api.Dockerfile` |
| Chromium | Playwright 安裝在映像 `/opt/ms-playwright`，build 時實測可啟動 | 只用於好市多的動態列表渲染 | `deploy/api.Dockerfile:17-20,31`、`backend/pricing/infrastructure/live_markets.py` |
| migrate | 與 api 同映像，`restart: "no"`，api 依賴它 `service_completed_successfully` | 套用 Alembic 到 head，再驗證 schema | `compose.full.yaml:26-33,72-76`、`deploy/docker_runtime.py:58-61` |
| postgres | `postgres:16`，只綁 `127.0.0.1:5433`，`TZ=UTC`，pg_isready healthcheck | 唯一的持久化資料庫 | `compose.yaml:3-18` |
| m6_markets volume | 每個食材一個 JSON（153 個）加 `amis.json` | 一週菜單的報價快取，讓爬蟲離開請求路徑 | `compose.full.yaml:59-61,64`、`backend/pricing/infrastructure/price_cache.py` |
| avatars | bind mount，`create_host_path: false` | 頭像檔案 | `compose.full.yaml:65-69` |

前端是兩個入口的 MPA：`frontend/vite.config.ts` 的 `rollupOptions.input` 定義 `member`（`index.html`）與 `admin`（`admin.html`）。會員端在 `frontend/src/member.ts:25,62,153` 以 hash 路由切頁，token 存在 `sessionStorage`（`frontend/src/api.ts:12-16`）。`api()` 會拒絕角色與路徑不一致的呼叫（`frontend/src/api.ts:24-27`）。細節見 [frontend.md](../frontend.md)。

---

## 4. C4 Level 3：Component

後端已依 bounded context 切成套件，這一節描述現況。`backend/` 根層只剩 `__init__.py`、`main.py`（app factory、例外處理、OpenAPI 合併、router 註冊）與 `models.py`（把各 context 的 ORM 匯入，讓 `import backend.models` 仍會把全部資料表註冊到 `Base.metadata`）。其餘程式都在 13 個 context 與共用層裡，`m2/`（vendored）與 `data/` 維持原位。

### 4.1 後端結構

**表：套件與成熟度**

| 套件 | 角色 | 內部分層 | 成熟度 |
|---|---|---|---|
| `kernel` | 共用底層：`db`、`security`、`deps`、`envelope`、`errors`（`APIError`、`DomainError`）、`ratelimit`、`http_safety`、`observability`、`settings`、`paths`、`clock`、`numbers`、`schemas` | 平鋪 | 不依賴任何 context |
| `integrations` | 對外轉接：`llm/client.py`、`llm/openai_compat.py`、`mail/smtp.py`、`http.py` | 平鋪 | 只依賴 `kernel` |
| `inventory` | M3 庫存 | `domain`、`application`、`infrastructure`、`interface`、`api.py` | 完整 DDD：`StockBatch` aggregate、repository port、領域事件、use case |
| `recipes`、`meal_planning`、`pricing`、`intake` | M4/M5、M6、M7 報價、M2 | `application`、`infrastructure`、`interface`，pricing 另有 `domain`，recipes／pricing 另有 `api.py` | 分層但務實：規則放 `application` 或 `domain`，不建 aggregate |
| `food_knowledge` | 食物名稱、同義詞、過敏原、飲食、保存規則、主檔 | `domain`、`infrastructure`、`interface`、`api.py` | 純規則加主檔 ORM |
| `identity`、`household`、`shopping`、`nutrition`、`notifications`、`ops` | 帳號與管理者、家庭與廚具、採買清單、營養、通知、營運端點 | 平鋪（`router.py`、`rules.py`、`schemas.py`、`models.py`） | 單檔為主；identity、household、shopping 另有 `api.py` |

各 context 的檔案清單見 [codebase-map.md](../codebase-map.md)，分階段計畫與取捨見 [backend-ddd-plan.md](../backend-ddd-plan.md)。

這張圖回答：context 之間誰呼叫誰（箭頭都經對方的 `api.py`），以及誰在最底層。

```mermaid
flowchart TB
  main["backend/main.py<br/>create_app, 註冊 router"]

  subgraph ctx ["bounded contexts"]
    identity["identity"]
    household["household"]
    food["food_knowledge"]
    inventory["inventory"]
    intake["intake"]
    recipes["recipes"]
    planning["meal_planning"]
    shopping["shopping"]
    pricing["pricing"]
    flat["nutrition, notifications, ops"]
  end

  integ["integrations<br/>llm, mail, http"]
  kern["kernel<br/>db, security, deps, envelope, errors, ratelimit"]
  m2pkg[("backend/m2 vendored")]

  main --> ctx
  intake -->|"api"| inventory
  intake -->|"api"| food
  inventory -->|"api"| food
  recipes -->|"api"| inventory
  recipes -->|"api"| household
  recipes -->|"api"| food
  planning -->|"api"| recipes
  planning -->|"api"| inventory
  planning -->|"api"| pricing
  planning -->|"api"| shopping
  shopping -->|"api"| inventory
  shopping -->|"api"| pricing
  shopping -->|"api"| recipes
  identity -->|"api"| household
  household -->|"api"| identity
  ctx --> kern
  ctx --> integ
  integ --> kern
  intake --> m2pkg
```

每個需要授權的 context 都經 `identity.api`（`authorized`、`audit`）取得會員交易與稽核，圖上只畫出最重要的 identity 與 household 這一組，其餘省略以免線條過多。

### 4.2 inventory：完整 DDD 的範例

這張圖回答：一個完整 context 內部的依賴方向，其他 context 要升級時照這個方向。

```mermaid
flowchart LR
  routerI["interface<br/>router, schemas, presenters"]
  apiI["api.py<br/>給其他 context 的公開函式"]
  appI["application<br/>use_cases"]
  domI["domain<br/>StockBatch, events, errors, expiry, factory, ports"]
  infraI["infrastructure<br/>repository, mapper, read_queries, wiring, models, food_knowledge_adapter"]
  kernI["kernel"]
  foodI["food_knowledge.api"]

  routerI --> appI
  apiI --> appI
  appI --> domI
  infraI -->|"實作 ports"| domI
  routerI --> infraI
  apiI --> infraI
  infraI --> foodI
  domI --> kernI
```

- `domain` 只含標準函式庫、`kernel` 與自己的 domain：`StockBatch` aggregate 保護狀態轉換（`StockStatusChanged` 事件由 `pull_events()` 取出），`ports.py` 定義 `FoodKnowledge`、`ReferenceCatalog`、`StockBatchRepository`，錯誤繼承 `kernel.errors.DomainError`。
- `application/use_cases.py` 的每個 use case 明確接收 repository 與 collaborator，所以測試用 fake 即可（`tests/test_inventory_domain.py`）。
- `infrastructure/wiring.py` 組出真實的 repository 與 adapter；`infrastructure/food_knowledge_adapter.py` 把 `food_knowledge.api` 轉成 `FoodKnowledge` port。
- `api.py` 是其他 context 唯一能呼叫的入口（`add_batch`、`remaining_batches`、`expiring_batches` 等），都使用呼叫者已開啟的 `authorized` 交易。

### 4.3 依賴規則與強制方式

**表：規則與對應測試**

| 規則 | 強制 |
|---|---|
| `kernel` 不 import 任何 context、`models`、父套件 | `tests/test_layering.py::test_kernel_depends_on_nothing_outside_kernel` |
| `backend/` 根層只能有 `__init__.py`、`main.py`、`models.py` | `test_backend_root_has_only_the_composition_modules` |
| `integrations` 只能 import `kernel` 與自己 | `test_integrations_depend_only_on_kernel_and_themselves` |
| 各 context 的 `domain/` 不得 import `fastapi`、`sqlalchemy`、`pydantic`、`starlette`、`httpx`、`psycopg`，也不得 import 其他層 | `test_domain_layers_are_pure` |
| context 之間只能經對方的 `api` 模組（`from ..other import api` 或 `from ..other.api import X`），不得碰對方的 `domain`、`infrastructure`、`models`、`router` | `test_contexts_talk_only_through_api_modules`，另有一支故意違規的探針測試確認規則抓得到 |
| 路由表、路由順序與 OpenAPI hash 不變 | `tests/test_api_snapshot.py` 比對 `tests/fixtures/api_snapshot.json`（`scripts/api_snapshot.py --write` 重建） |
| 資料表、欄位、約束與索引不變 | `tests/test_models_equivalence.py` 比對 `tests/fixtures/models_snapshot.json`（`scripts/models_snapshot.py --write` 重建；有意改 schema 時才重建，並需要 Alembic migration） |

這些規則同時由兩套互相獨立的工具檢查：`tests/test_layering.py` 用 `ast` 掃描 import，`.importlinter` 的 15 條 import-linter 契約（`uv run lint-imports`，由 `test_layering.py` 呼叫，也是 `scripts/check_structure.py` 的第六道關卡，所以 CI 的 pytest 與 backend 的結構檢查各執行一次）。另有一條測試禁止 context 之間形成循環；identity 與 household 的舊循環已改成 `identity.api.on_member_registered` 訂閱點，由 `main.py` 接線。`backend/m2` 只經 `backend/intake/infrastructure/m2_acl.py` 等 `intake` 內的檔案進入宿主；`intake` 仍直接 import 數個 m2 內部模組，facade 尚未完全收斂（見 [ADR-0004](06-adr.md)）。

### 4.4 現況中值得保留的設計

**表：值得保留的設計**

| 設計 | 證據 |
|---|---|
| LLM 只能回候選 index，理由由程式依真實效期產生；任何失敗退回規則排序 | `backend/recipes/application/rerank.py` |
| 所有對外 HTTP：不走環境代理（`ProxyHandler({})`）、不跟隨轉址（`NoRedirect`）、回應大小上限、`strict_json` 拒絕重複 key 與 NaN | `backend/integrations/llm/openai_compat.py`、`backend/integrations/llm/client.py` |
| 外部 I/O 不在 DB 交易或會員列鎖內等待 | `backend/shopping/actions.py`、`backend/recipes/interface/router.py` |
| 所有入庫路徑（手動、拍照確認、買完入庫）都經 `inventory` 的 `add_batch` 與 factory | `backend/inventory/api.py`、`backend/inventory/domain/factory.py`、`backend/shopping/actions.py`、`backend/intake/interface/router.py` |
| 領域錯誤繼承 `kernel.errors.DomainError`，由 `main.py` 的全域 handler 轉成原契約的狀態與信封，domain 不認識 FastAPI | `backend/kernel/errors.py`、`backend/main.py` |

### 4.5 尚未解決的結構問題

**表：現況的結構問題**

| 結構問題 | 證據 |
|---|---|
| 只有 `inventory` 是完整 DDD；`identity`、`household`、`shopping`、`nutrition`、`notifications`、`ops` 仍是平鋪單檔，router 內混有 SQL 與規則 | `backend/shopping/router.py`、`backend/notifications/router.py` |
| GET 有寫入副作用：`GET /notifications` 每次執行 `INSERT ... ON CONFLICT DO NOTHING` | `backend/notifications/router.py` |
| `main.py` 同時負責組裝、例外處理與 OpenAPI 合併；CORS 加在 factory 之外，`create_app()` 回傳的 app 沒有 CORS | `backend/main.py` |
| m2 vendored 子專案被宿主直接 import 數個內部模組 | `backend/intake/infrastructure/m2_acl.py`、`backend/intake/interface/router.py`、`backend/intake/infrastructure/category_projection.py` |
| LLM 有 4 條通道各自實作 HTTP opener 與 JSON 驗證：`llm/client`、`llm/openai_compat`、`web_recipes`、`m2/gemini_e_core` | `backend/integrations/llm/client.py`、`backend/integrations/llm/openai_compat.py`、`backend/recipes/infrastructure/web_recipes.py`、`backend/m2/gemini_e_core.py` |
| `openai_compat.generate()` 已沒有任何 API 路由呼叫，只剩 `/admin/system-status` 的設定檢查與 CLI 探測 | `backend/ops/router.py`、`scripts/check_services.py` |

搬移時的硬約束仍然有效：operation_id、API path、路由註冊順序（`/ingredients/expiring` 等固定字串路由必須在 `/ingredients/{id}` 之前，`backend/inventory/interface/router.py`）、env 名稱、DB 欄位值一律不變，由兩份 snapshot 守住。

---

上一份：[01 概述與系統脈絡](01-overview-and-context.md)　｜　[回索引](../system-design.md)　｜　下一份：[03 資料流與時序](03-flows-and-sequences.md)
