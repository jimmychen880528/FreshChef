# FreshChef AI

AI 冰箱管家：拍照把食材登記進冰箱、追蹤效期，依現有食材推薦料理、排一週菜單，並產生採買清單、比較五家賣場的價格。

版本 V1.3.5 Modern（FastAPI + PostgreSQL + TypeScript）。各批次與功能分支的交付紀錄見 [CHANGELOG.md](CHANGELOG.md)。

## 功能

| 模組 | 功能 |
|---|---|
| M1 | 會員註冊登入、家庭成員、廚具、通知 |
| M2 | 拍照辨識食材（Gemini），確認後一次入庫 |
| M3 | 庫存、效期估算、即期提醒 |
| M4 | 今日推薦、用說的找食譜、飲食限制與過敏原過濾 |
| M5 | 五星評價與個人偏好記憶 |
| M6 | 一週菜單：依人數、預算、廚具、庫存與行情排七餐 |
| M7 | 採買清單、全聯／聖德科斯／萬家福／好市多／愛買即時比價 |
| — | 營養查詢、管理後台（主檔、報價、系統狀態） |

需求與範圍見 [PRD](docs/product/PRD.md)，架構見 [系統設計](docs/architecture/system-design.md)。

## 技術

- 後端：Python 3.12、FastAPI、SQLAlchemy 2、Alembic、PostgreSQL 16、Playwright（比價）
- 前端：原生 TypeScript + Vite 多頁（會員 `index.html`、後台 `admin.html`）
- 部署：Docker Compose（nginx + api + postgres），容器以非 root、唯讀檔案系統執行
- AI（皆可關閉，關閉時改用規則）：Gemini（辨識、結構化）、Ollama／Qwen（排序）、Tavily、TheMealDB

## 快速開始

### Docker（建議）

```sh
cp .env.example .env    # 至少填 POSTGRES_USER、POSTGRES_PASSWORD、JWT_SECRET_KEY
mkdir -p instance/avatars
docker compose -f compose.yaml -f compose.full.yaml up -d --build --wait
docker compose -f compose.yaml -f compose.full.yaml exec -T api python scripts/seed.py
docker compose -f compose.yaml -f compose.full.yaml exec -T api python scripts/import_official_recipes.py --apply --all
```

後兩行只用於全新的資料庫。開啟：

- 會員前台 http://127.0.0.1:5173/
- 管理後台 http://127.0.0.1:5173/admin.html（管理者用 `scripts/create_admin.py` 建立）
- Swagger http://127.0.0.1:5173/docs

不要執行 `docker compose down -v`，它會刪掉資料庫與行情快取的 volume。只想展示、不碰既有資料，請用獨立的 DEMO 環境：[docs/guides/demo.md](docs/guides/demo.md)。

### 本機開發

```sh
docker compose up -d                       # 只啟動 PostgreSQL（5433）
uv sync --locked --python 3.12
uv run --locked python -m playwright install --no-shell chromium
uv run alembic upgrade head
uv run python scripts/seed.py
uv run uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

```sh
cd frontend && npm ci && npm run dev       # http://127.0.0.1:5173/，自動 proxy 到 8000
```

Windows 的完整步驟見 [docs/operations/setup-local.md](docs/operations/setup-local.md)。

## 測試

```sh
uv run pytest -q                                   # 單元與 API 測試；PG 測試預設略過
uv run python scripts/check_structure.py           # 60 項契約、operationId、Postman 對應
uv run python scripts/check_repository.py --require-locks --require-git
cd frontend && npm run build
```

PostgreSQL 整合測試：先 `docker compose -f compose.test.yaml up -d`，再用 `FRESHCHEF_PG_TEST=1 uv run pytest -q`。瀏覽器 E2E 見 [docs/operations/e2e.md](docs/operations/e2e.md)。在 Windows 上跑測試請設定 `PYTHONUTF8=1`（PowerShell：`$env:PYTHONUTF8=1`），否則讀取中文檔案時會發生 cp950 解碼錯誤。

重構護欄也在 pytest 裡：`tests/test_layering.py` 強制 context 之間只經 `api.py` 溝通；`tests/test_api_snapshot.py` 與 `tests/test_models_equivalence.py` 比對路由表、OpenAPI hash 與 ORM schema 的 snapshot（`tests/fixtures/`）。刻意變更契約時才用 `uv run python scripts/api_snapshot.py --write`、`uv run python scripts/models_snapshot.py --write` 重建。架構說明見 [docs/architecture/](docs/architecture/README.md)。

## 目錄

```
backend/      FastAPI 應用（backend.main:app），依 bounded context 分套件，根層只有 main.py 與 models.py
  kernel/         共用底層：db、security、deps、envelope、errors（APIError、DomainError）、ratelimit、observability
  integrations/   對外轉接：llm、mail、http
  identity/ household/ food_knowledge/ inventory/ intake/ recipes/
  meal_planning/ shopping/ pricing/ nutrition/ notifications/ ops/   各 context（對外只經 api.py）
  m2/             vendored 的照片辨識子專案；data/ 為執行期資料
frontend/     Vite + TypeScript 前端
alembic/      資料庫 migration（0001 為 database/001_schema.sql 基線）
database/     基線 schema、seed、食譜原始資料
data/         執行期載入的食譜 catalog
deploy/       Dockerfile、nginx、啟動腳本
scripts/      gate 檢查、匯入、備份還原、驗收工具
tests/        pytest（test_pg_* 需要 PostgreSQL）
e2e/          Playwright 瀏覽器驗收
postman/      原 60 項 API 的 Postman collection
docs/         文件，索引見 docs/README.md
```

## 契約與相容性

`docs/FreshChef_API_V1.3.5.yaml` 是凍結的原始 60 項 API 契約，由 `scripts/check_structure.py` 用 SHA256 鎖住；之後新增的端點與欄位都登記在 [docs/api_extensions.md](docs/api_extensions.md)，只能做向下相容的擴充。
