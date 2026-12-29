# FreshChef 更新紀錄

> 這份是原本 README 的完整內容，依時間由新到舊追加，保留每個批次（Batch）與功能分支的交付說明。內容反映當時狀態，安裝方式與數字以新版 [README](README.md) 和 [docs/](docs/README.md) 為準。

## M6 一週菜單與報價快取

### Docker 完整版

在專案根目錄依下方說明設定 .env，至少填入 POSTGRES_USER、POSTGRES_PASSWORD 和 JWT_SECRET_KEY。先建立 instance/avatars，確認容器使用者 UID 10001 可寫入。若自行指定 DOCKER_AVATAR_HOST_DIRECTORY，請改用該目錄。

```sh
docker compose -f compose.yaml -f compose.full.yaml up -d --build --wait
docker compose -f compose.yaml -f compose.full.yaml exec -T api python scripts/seed.py
docker compose -f compose.yaml -f compose.full.yaml exec -T api python scripts/import_official_recipes.py --apply --all
```

後兩行用於全新開發資料庫，分別建立主檔與展示報價、匯入隨專案提供的食譜。已有資料的環境請先確認是否需要匯入。完整模式的 M6 使用行情快取，展示報價不參與即時估價。預設開啟 http://127.0.0.1:5173/ 註冊登入，設定家庭限制和已有廚具。

一週食譜規劃會依人數、預算、廚具、飲食限制及可用報價產生七餐草稿。單日換菜會重算整週採買費用。確認後才儲存，保留最近 30 筆計畫與當時的報價。冰箱食材請設定標示效期，在備註單獨一行填「庫存：300克」或「庫存：6顆」。系統優先抵用用餐日仍有效的庫存，按剩餘需求比較買足所需的整包總價，不會直接變更庫存。可展開報價明細查看採用的商品、來源與觀測時間。缺少零售報價時部分品項採用農糧署批發行情或公告參考價。估價未含運費和會員優惠。

完整模式的 API 啟動時會在背景查價。網站健康檢查通過時，第一輪報價可能仍在更新。請稍後重試排程，或先到賣場比價查詢單項商品。

M6 使用專案專屬的 m6_markets 資料卷，重建 API 會保留快取。啟動及排程時檢查行情，超過一小時的報價可觸發更新，兩次排程觸發至少相隔十分鐘。查不到有效商品時保留該食材原有快取，超過 24 小時不再採用。請勿使用 down -v，該命令也會移除資料庫卷。

可選設定寫入 .env，變更後重新執行上述 up 指令。好市多瀏覽器查價需搭配 M7 的 Chromium 整合版本。將 M6_MARKET_CACHE 設為空字串可切回原有資料庫報價模式。上述預設只套用於 compose.full.yaml，展示模式保留原有設定。

> **最新更新（2026-12-18）｜W1：今日推薦、AI 排序、對話找食譜、依人數換算份量**
> 從食譜資料庫推薦，並依食材齊全、廚具、即期食材排序；可選用本機 Qwen（Ollama）排序並附推薦理由，也可串接 TheMealDB；新增「用說的找食譜」對話框；食譜依人數換算份量。沒裝 AI 也能用（自動改用規則排序）。效期與庫存（M3）由負責同學實作，本分支不含。升級需先執行 `alembic upgrade head`。
> 👉 [W1 更新說明](docs/features/archive/recommendation/expiry-estimation.md)｜[AI 推薦與食譜更新說明](docs/features/archive/recommendation/ai-recipes-chat.md)

---

# FreshChef AI V1.3.5 Modern｜Batch 15 — RC1

## M7 賣場即時比價

M7 即時查詢全聯、聖德科斯、萬家福、好市多及愛買，實際可用性取決於外部網站、供貨與包裝資訊。愛買採用 Yahoo 購物中標示愛買的商品。

### 本機安裝

在專案根目錄使用 Python 3.12 和 uv。第一次安裝或更新 Playwright 後，請用執行 API 的同一個帳號安裝配套瀏覽器，再依原有流程啟動網站。

```sh
uv sync --locked --python 3.12
uv run --locked python -m playwright install --no-shell chromium
```

Linux 若缺系統函式庫，請在安裝指令的字尾使用 `install --with-deps --no-shell chromium`。比價優先使用 Playwright 配套瀏覽器，也可使用已安裝的 Google Chrome。若設定了 `PLAYWRIGHT_BROWSERS_PATH`，安裝和啟動 API 時須使用相同的值。

使用 Docker 時，請依既有環境設定重建 API 映像。完整環境執行 `docker compose -f compose.yaml -f compose.full.yaml up -d --build`，展示環境使用 `docker compose -f compose.demo.yaml up -d --build`。建置需要網路下載瀏覽器與 Linux 系統套件，映像以非 root 帳號測試瀏覽器能否啟動。

登入後開啟「賣場比價」，輸入「雞肉」並選擇好市多。商品數量和價格取決於當下的公開頁面。若同時啟用 M6 大批量行情更新，可設定 `M6_SKIP_BROWSER_REFRESH=1`，讓 M7 即時查詢專用瀏覽器，M6 背景更新使用其餘來源。

本機 W2 食材辨識測試請從 [W2 M2 啟動與驗收](docs/features/archive/photo-intake/local-setup.md) 開始。該流程會使用獨立的 Docker 專案及資料庫。

**V1.3.5 最終交付候選版**（不是已完成全部實機驗收的正式部署）。保留 Batch 01～14、原 60 項契約、29 張業務表、十二份原交接文件。新增候選驗收工具、隔離展示 Compose、使用及交付手冊與來源 SHA256 清單。V1.4.0 Agentic RAG 不在本批。

- [正式交付、環境及 GitHub 準備](docs/operations/release.md)
- [期末獨立 DEMO 環境及展示指南](docs/guides/demo.md)
- [前後台操作手冊](docs/guides/user-guide.md)
- [功能盤點與發布門檻](docs/operations/release-gates.md)
- [實際驗收結果](docs/archive/evidence/batch15/RESULTS.md)

沿用原 .env、project name、PostgreSQL volume、頭像目錄，停止舊 Uvicorn/Vite，Docker Desktop 開啟後：

```powershell
docker compose -f compose.yaml -f compose.full.yaml up -d --build
docker compose -f compose.yaml -f compose.full.yaml ps -a
```

前台 http://127.0.0.1:5173/、管理後台 http://127.0.0.1:5173/admin.html、Swagger http://127.0.0.1:5173/docs。原帳密保留，不需重建 DB。若只打算演示，請選獨立 demo（15174），不會讀取原資料。

獨立候選驗收（新解壓目錄、鎖定依賴已安裝）：

```powershell
uv run --locked python scripts/release_acceptance.py --profile offline
```

每次結果寫在 test-results/，未執行項目 NOT_RUN，不能當成正式發布。舊批次文件保留供追溯，下列歷史說明以本批指南優先；未上傳 GitHub。

---

# FreshChef AI V1.3.5 Modern｜Batch 14

本批新增 **系統日誌、運行監控、健康檢查與異常處理**。保留原 60 項 API 契約、29 張業務表、十二份交接文件、原有所有核心功能與 Batch 13 備份隔離還原工具。新增三個營運端點（不列入原 60 項），既有 /api/v1/health 維持信封格式並檢查 migration。

- [Batch 14 運行監控與排錯（Windows）](docs/operations/observability.md)
- [本批實際測試證據](docs/archive/evidence/batch14/RESULTS.md)
- [Batch 13 安全、備份及還原](docs/operations/security-backup.md)

一般啟動沿用原 .env、project name、PostgreSQL volume、頭像資料夾；先停舊 Uvicorn/Vite 並確認 Docker Desktop 啟動。

```powershell
docker compose -f compose.yaml -f compose.full.yaml up -d --build
docker compose -f compose.yaml -f compose.full.yaml ps -a
```

前台 http://127.0.0.1:5173/、後台 http://127.0.0.1:5173/admin.html（管理者登入後選「系統運行狀態」）、Swagger http://127.0.0.1:5173/docs。

本機開發模式的 API 啟動請使用：

```powershell
uv run --locked uvicorn backend.main:app --host 127.0.0.1 --port 8000 --no-access-log --log-config deploy/logging.json
```

監控為單一程序內的有限統計，重啟歸零，不代表已導入正式監控平台／集中日誌。舊文件保留供版本追溯。

---

# FreshChef AI V1.3.5 Modern｜Batch 13

本批新增 **安全防護、PostgreSQL + 會員頭像備份、完整性驗證、隔離還原**。保留原 60 項 API 契約、29 張業務資料表、十二份交接文件與 Batch 12 全部功能。本批不會自動清除或還原使用者原資料庫。

- [Batch 13 安全、備份與還原逐步教學（Windows）](docs/operations/security-backup.md)
- [Batch 12 瀏覽器驗收](docs/operations/e2e.md)
- [Batch 11 Docker 部署](docs/operations/docker.md)

一般使用：先沿用原 .env、原 project name/volume、頭像目錄，停止舊 Uvicorn/Vite，使用既有 Docker 啟動方式。

```powershell
docker compose -f compose.yaml -f compose.full.yaml up -d --build
docker compose -f compose.yaml -f compose.full.yaml ps -a
```

前台 http://127.0.0.1:5173/、後台 http://127.0.0.1:5173/admin.html、Swagger http://127.0.0.1:5173/docs。備份需要停寫，還原使用獨立 project 和 volume；先閱讀 Batch 13 教學。備份包含敏感資料，未自動加密，不得提交 Git。

下列舊版說明與測試紀錄保留供追溯；Batch 13 最新紀錄見 [本批測試證據](docs/archive/evidence/batch13/RESULTS.md)。

---

# FreshChef AI V1.3.5 Modern｜Batch 12

本批新增 **端到端自動驗收架構**：同一套 15 項 Playwright Chromium 案例，支援離線合成 HTTP fixture 及隔離 PostgreSQL 真實後端 profile；新增 60 API 追蹤清單與 GitHub Actions browser-e2e job。原業務程式、29 張資料表、原 60 API 契約、兩份鎖檔、原 Docker 與 12 份交接文件均保留。

- [Batch 12 瀏覽器驗收指南](docs/operations/e2e.md)
- [60 API 驗收追蹤清單](docs/archive/migration-history/BATCH12_ENDPOINT_CHECKLIST.md)
- [Batch 11 Docker 啟動方式](docs/operations/docker.md)

## 一般啟動（不需要跑 E2E）

請保留原 .env、JWT、PostgreSQL volume、頭像目錄及原 Compose project name；先停原本 Uvicorn/Vite，開啟 Docker Desktop。

```powershell
New-Item -ItemType Directory -Force instance/avatars
docker compose -f compose.yaml -f compose.full.yaml up -d --build
docker compose -f compose.yaml -f compose.full.yaml ps -a
```

若原環境已有會員、管理者與資料，不必重複 seed 或建立帳號。
- 前台 http://127.0.0.1:5173/
- 管理後台 http://127.0.0.1:5173/admin.html
- Swagger http://127.0.0.1:5173/docs

若需執行 E2E，參照 Batch 12 指南的專用測試安裝與 DB 設定。不要拿舊資料庫、正式帳號、外部 AI API key 當測試資料。

本次 **182 pytest passed、10 PG skipped、179 subtests passed**，含 11 個新增驗收工具測試；靜態契約與前端測試、TypeScript/Vite build 通過。此處 Chromium wrapper 存在但缺少真實執行檔，瀏覽器啟動失敗，15 個瀏覽器案例尚未執行；真實 PostgreSQL、Docker、GitHub Actions 及外部服務仍待驗。下方保留舊批次文件與開發模式。

---

# FreshChef AI V1.3.5 Modern｜Batch 11

**本批新增全服務 Docker 部署（PostgreSQL、migration、FastAPI、Nginx/Vite 前端）**；保留 Batch 10 全部業務程式、原 60 項 API 契約、29 張業務資料表、既有 PostgreSQL volume 與 12 份交接文件。從 **[Batch 11 Docker 部署指南](docs/operations/docker.md)** 開始。

## Windows 已有 Modern 資料庫：一鍵啟動

先開啟 Docker Desktop、關閉舊 uvicorn/Vite，將 ZIP 解壓到新資料夾、複製自己舊 Modern 的 .env 並保留 JWT／DB 密碼和既有頭像檔案。沿用原 Compose project name（預設 freshchef-modern），不要刪除 volume。

```powershell
New-Item -ItemType Directory -Force instance/avatars
docker compose -f compose.yaml -f compose.full.yaml config --quiet
docker compose -f compose.yaml -f compose.full.yaml up -d --build
docker compose -f compose.yaml -f compose.full.yaml ps -a
```

- 前台：http://127.0.0.1:5173/
- 管理後台：http://127.0.0.1:5173/admin.html
- Swagger：http://127.0.0.1:5173/docs（直連 http://127.0.0.1:8000/docs）
- migrate Exited (0) 屬正常；其餘服務應 healthy。
- 新裝、既有頭像掛載、疑難排解及唯讀驗收詳見 Batch 11 指南。不要重建管理者、重複 seed 或刪除舊 volume。

本次 171 pytest passed、10 PostgreSQL skipped、179 subtests passed，含 9 個新增部署測試；靜態 5/5、前端規則 28/28、TypeScript/Vite build PASS。沿用 Batch 10 已鎖定安裝的依賴；此次未成功獨立 offline install。Docker build/真實容器/PG/CI/Windows 待驗。以下歷史文件及開發模式仍保留。

---

# FreshChef AI V1.3.5 Modern｜Batch 10

**以 Team Handover（Batch 09）完整程式和文件為基線，本批完成單一 repo 整理、兩份真實鎖檔、鎖定安裝、CI 三 job 及測試驗收。** 原 60 API／29 表／前端設計不變。最新安裝、Git 操作、測試結果及待驗項目見 [Batch 10 團隊與版本管理指南](docs/archive/migration-history/BATCH10_REPOSITORY.md)。

## Windows 既有 Modern 專案升級（新資料夾）
先關閉舊 API/Vite、複製自己的原 Modern .env、保留舊 PostgreSQL volume；不可下 down -v。VS Code 根目錄逐行執行：

```powershell
uv run --no-project --python 3.12 python scripts/setup_dependencies.py --build
docker compose up -d
docker compose ps
uv run --locked alembic upgrade head
uv run --locked python scripts/check_db.py
uv run --locked uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

第二個終端：
```powershell
cd frontend
npm.cmd run dev
```

全新安裝先查 Batch 10 指南的第 2 節建立 .env 與管理者；新組員不要複製其他人的 .env。
- 前台：http://127.0.0.1:5173/
- 管理後台：http://127.0.0.1:5173/admin.html
- Swagger：http://127.0.0.1:8000/docs

本次實際 uv locked sync/npm ci/tsc/Vite build 成功；pytest 162 passed、10 PG skipped，另有 179 subtests passed；靜態 5/5、前端規則 28/28。GitHub CI、PG 真實交易及正式部署待驗。原 12 份 Team Handover 文件保留原始狀態及證據；其未鎖定依賴／build、FastAPI 待驗說明由最新 Batch 10 指南取代。以下為歷史文件（Batch 09 與更早）；一般安裝使用 **本批鎖定指令**，不重生成鎖檔。

---

# FreshChef AI V1.3.5 Modern｜Team Handover

**先閱讀團隊交接總覽、Windows 環境安裝、交付檢查報告。** 本 ZIP 為累計 Batch 09 完整原始碼＋12 份繁體中文團隊開發文件，非升級至 V1.3.6。所有應用程式、原契約、DB schema、migration 及 seed 保留；未通過的實機驗收、安全風險及後續任務請看 08、10、12。docs/product/original-spec-v1.3.5 的原版歷史文件僅供參考。

## 團隊交接文件入口
- [01｜FreshChef AI V1.3.5 Modern 團隊交接總覽](docs/archive/handover-2026-12-12/01_專案交接總覽.md)
- [02｜系統架構與目錄導覽](docs/archive/handover-2026-12-12/02_系統架構與目錄導覽.md)
- [03｜環境安裝與啟動教學（Windows / VS Code）](docs/operations/setup-local.md)
- [04｜PostgreSQL 資料庫、ERD 與中文欄位字典](docs/database/erd-and-dictionary.md)
- [05｜API 契約與 60 項端點清單](docs/api/endpoint-catalog.md)
- [06｜前端頁面與串接指南](docs/architecture/frontend.md)
- [07｜AI 與外部資料服務](docs/archive/handover-2026-12-12/07_AI與外部資料服務.md)
- [08｜測試與完整交付檢查報告](docs/archive/handover-2026-12-12/08_測試與完整交付檢查報告.md)
- [09｜功能完成度清單](docs/archive/handover-2026-12-12/09_功能完成度清單.md)
- [10｜已知問題與安全風險](docs/operations/known-issues.md)
- [11｜GitHub 協作及交付流程](docs/guides/github-workflow.md)
- [12｜後續任務與驗收門檻](docs/archive/handover-2026-12-12/12_後續任務與驗收門檻.md)

---

# FreshChef AI V1.3.5｜新技術架構・遷移 Batch 09

**原契約 60/60 支 API 程式碼已完成遷移（100% 原始碼覆蓋，非 100% 實機驗收）。** Batch 01 13 支 + Batch 02 21 支 + Batch 03 9 支 + Batch 04 5 支 + Batch 05 6 支 + Batch 06 4 支 + Batch 07 2 支。已還原原版日系生活風前端版型／側欄／一週日曆與配色，並串接帳號、首頁、庫存、廚具、家庭、通知、AI 圖片辨識及推薦、食譜／料理完成／日記、採買、比價、營養、七天晚餐及管理者後台（含展示報價）。UI-022 料理 Q 版生成無原 API 契約，仍標示待需求確認。Flask/MySQL 舊版仍保留，不覆蓋、不刪原資料、不自動搬移。原 60 項 YAML、MySQL schema、seed 保存未修改。

## 使用技術（依 2026-12-12 指定）
- HTML5、CSS3、TypeScript、Vite Vanilla TS（不用 React/Vue；手寫來源 .ts，瀏覽器仍由 Vite 編譯為 JS）
- Python、FastAPI、Pydantic、Uvicorn
- PostgreSQL 16、SQLAlchemy ORM、Psycopg 3、Alembic
- Python AI（選配 OpenAI-compatible Chat Completions 服務；預設停用）；Swagger/OpenAPI、Git/GitHub、Docker。

## 已完成 Modern Batch 01～08？使用這條升級路線（不用重建 DB）
1. 在舊版 API 與 Vite 的終端機分別按 Ctrl+C。Docker Desktop 和 PostgreSQL 容器保留。
2. 將本 ZIP 解壓到一個**新的空資料夾**（不要直接覆蓋舊版）；VS Code 開啟其中 FreshChef_AI_V1.3.5_Modern 根目錄。
3. 將舊 Modern 專案根目錄的 **.env** 複製到新專案同一位置（不要重複執行 Copy-Item .env.example .env）。若曾上傳頭像，也複製舊 instance 資料夾，或保留 .env 中原設定的頭像資料夾。
4. compose 專案名稱仍為 freshchef-modern，沿用既有 pg_data。確認容器健康；**請勿 docker compose down -v、刪除 volume、重設密碼或建立重複管理員**。
5. 在新根目錄執行：
```powershell
docker compose up -d
docker compose ps
uv sync
uv run alembic upgrade head
uv run python scripts/check_db.py
uv run uvicorn backend.main:app --host 127.0.0.1 --port 8000
```
6. 另開終端機：
```powershell
cd frontend
npm.cmd install
npm.cmd run dev
```
7. 使用原本帳號登入 http://127.0.0.1:5173/ 和 http://127.0.0.1:5173/admin.html（若舊登入憑證仍有效，會自動載入）。Swagger http://127.0.0.1:8000/docs 有 60 支操作。請參考 [Batch 09 指南](docs/operations/external-services.md)；先前營養及七晚餐驗收見 [Batch 06](docs/archive/migration-history/BATCH06_ACCEPTANCE.md)。

**升級版本不需要再執行 seed 或 create_admin；資料表與 migration 未改，既有資料保留。** 完成後可使用舊 ZIP/專案回退程式碼（資料庫仍是同一份，操作過的資料不自動回退）。 

## 全新安裝步驟（Windows、VS Code；Modern Batch 01～08 已完成者不用重做）
準備 Docker Desktop、uv、Python 3.11+、Node.js 22.13+、Git。解壓到**新的資料夾**，VS Code 開啟 FreshChef_AI_V1.3.5_Modern，確認終端機在此根目錄。
 
### 1. PostgreSQL
啟動 Docker Desktop，執行：

```powershell
Copy-Item .env.example .env
uv run --no-project python -c "import secrets; print(secrets.token_hex(32))"
```

將輸出的亂數填入 .env 的 JWT_SECRET_KEY；POSTGRES_PASSWORD 改為你自己設定的強密碼，勿使用範例字樣。先保持原 port 5433（舊 MySQL 3307 不受影響）。

```powershell
docker compose up -d
docker compose ps
uv sync
uv run alembic upgrade head
uv run python scripts/seed.py
uv run python scripts/check_db.py
```

預期 29 張業務表，另有 alembic_version（共 30 張實體表）。seed 可重跑；報價僅合成展示資料。不自動建立管理者或會員。**勿把舊 MySQL .env 複製過來**。原 MySQL 與新 PostgreSQL 為獨立資料庫。
 
### 2. FastAPI
在根目錄：

```powershell
uv run python scripts/create_admin.py
uv run uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

管理者帳密自行建立；重複帳號不覆寫。會員從前台註冊。此為本機開發服務。
- Swagger: http://127.0.0.1:8000/docs（60 個已遷移操作，不代表實機通過）
- 健康: http://127.0.0.1:8000/api/v1/health
- 原始 60 項 YAML: http://127.0.0.1:8000/openapi.yaml

### 3. Vite 前端
另開終端機，在根目錄：

```powershell
cd frontend
npm.cmd install
npm.cmd run dev
```

- 會員前台 http://127.0.0.1:5173/
- 管理後台 http://127.0.0.1:5173/admin.html

Vite proxy 至 FastAPI 8000，不需手動跨域。正式建置 `npm.cmd run build`；`npm.cmd run preview` 為本機預覽（4173），仍需 API。部署時須將 /api、/media 路徑由反向代理送給 FastAPI；不直接把 API 部署在 GitHub Pages。

## 驗收
在根目錄：
```powershell
uv run python scripts/check_structure.py
uv run pytest -q
uv run python scripts/check_frontend.py
cd frontend
npm.cmd run build
```

本批交付環境：靜態檢查 5/5、Python 離線 93 項（含 Batch 08 安全標頭 2 項、Batch 09 來源與服務 19 項；包含本機 HTTP 傳輸，但未呼叫真實模型/SMTP）、前端純邏輯 28/28、Python/TS 語法通過。uv/npm 離線缺 Alembic 與 @types/node 等快取，未能安裝完整依賴與產生 lockfile；在你的電腦完成 uv sync/npm.cmd install 後提交 lockfiles。FastAPI 完整 pytest、獨立 PostgreSQL workflow、tsc/Vite build、瀏覽器、GitHub CI 均待實測。先依 [隔離 DB 指南](docs/archive/migration-history/MIGRATION_PLAN.md) 和 [Batch 09 驗收](docs/operations/external-services.md) 執行，不要將 .env、會員資料、備份及 test-results 提交 Git。

## 結構
- backend：FastAPI、Pydantic schemas、SQLAlchemy 身分、庫存／主檔、家庭、通知、料理、採買／報價、營養與週晚餐 ORM、JWT/DB 憑證。
- database：001_schema.sql 新 29 表、seed.sql；mysql_*_reference.sql 僅原始基線（不執行）。
- alembic：版本 0001，後續使用 migration revision 逐版擴充；ORM 未涵蓋其餘模型前禁止 autogenerate。
- frontend：原生 HTML/CSS 與手寫 TS；已還原原版日系版型、配色、貓咪、週曆；其餘未遷移頁面標示待開發。
- docs：原 YAML、API 遷移追蹤、本地／測試及資料移轉指南。
- postman：60 支已改寫操作的集合；僅逐支驗收，勿整批 Send，含刪除、改密碼與整批替換展示報價。
- scripts／tests：靜態、Pydantic、FastAPI、獨立 PostgreSQL 驗收。

## 已完成的家庭與通知
登入前台，家庭成員管理（/#19）及效期通知中心（/#18）可用於本機驗收。首頁用餐人數改由真實家庭設定取得。通知是開啟頁面或查詢 API 時產生，非背景排程、郵件或手機推播。已保存的飲食限制已在 Batch 04 接入 AI 料理推薦；過敏比對有限，不能保證安全。


## Batch 04 AI 設定（非必要；不設定也可啟動其他功能）
本版沿用原 Flask 檔案的 OpenAI-compatible Chat Completions 介面。**未設定時辨識與推薦回 HTTP 503，不會生成假資料、不會向外部服務發送任何內容。** 若已經有相容服務，在既有 .env 最後補上（不要覆蓋原密碼/JWT）：

```dotenv
AI_ENABLED=0
AI_BASE_URL=
AI_API_KEY=
AI_TEXT_MODEL=
AI_VISION_MODEL=
```

先確認供應商支援文字 JSON 及（辨識需要）image_url/base64 多模態輸入、費用、地區與資料處理政策。AI_BASE_URL 是你使用的相容 API 根 URL（例如相容服務的 /v1，不包含 /chat/completions）；外部服務只接受 HTTPS，本機 loopback 可使用 HTTP。AI_TEXT_MODEL / AI_VISION_MODEL 填該服務實際可用模型名稱、必要時填 AI_API_KEY，確認後把 AI_ENABLED 改 1，再重啟 Uvicorn。不同供應商不一定完全相容；本次未真實呼叫任何模型或驗證供應商。未指定或錯誤配置會回 503。請勿將 API key 放在前端、GitHub、截圖、Postman 集合或分享 .env。若只配置文字模型，圖片辨識仍會回 503。

辨識入口 /#5/recognize；智慧推薦 /#8；料理日記 /#21。需登入會員，先登記有效食材、廚具及家庭限制。頁面有模型資料處理告知；直接用 API 的開發者也須自行確認使用者授權。僅傳選定食材名稱、急迫性、廚具及飲食限制（無家人姓名、會員帳密、備註或 JWT），圖片會去除 EXIF 等 metadata，但照片本身可能含個資，須先裁切。模型自評信心、日期、食材/過敏比對、份量和料理步驟都需人工核對。模型生成食譜非營養或醫療建議。圖片只回候選、食譜保存不扣庫存，料理完成時才依確認寫入庫存與歷史。缺料採買已於 Batch 05 接線；料理圖片仍未完成。詳細說明見 [Batch 04 驗收](docs/archive/migration-history/BATCH04_ACCEPTANCE.md)。


## Batch 05 採買、缺料與賣場比價
- 採買清單：/#12。新增獨立項目、修改、勾選、刪除與待買篩選。資料保存在本人 PostgreSQL 清單，勾選已買或刪除都不會修改冰箱庫存。
- 食譜詳細：/#10/食譜ID。依推薦當時已保存的缺料選擇項目、核對數量並加入採買；待買同名同單位只取最大需求，重送不累加；不同單位及已買資料獨立保留。
- 賣場比價：/#13；商品詳細：/#14/URL編碼商品名。不必設定 AI 即可手動採買及搜尋既有報價。由採買項目進入詳細會帶入需求與單位；不自動換算。整包費用 = 向上取整(需求量 / 每包量) × 包價。依 demo/verified 分組，排除觀測缺貨及非 TWD；未知供貨僅供參考。
- seed 的 80 筆報價皆為合成展示資料，**不是目前真實價格**。未接入任何零售商即時價格服務；有來源報價區有資料才顯示。正式賣場資料仍需人工核對；Batch 07 管理者展示報價維護及 Batch 09 維運 CSV 匯入已實作。
- 原 YAML、PostgreSQL 表、Compose、Alembic 及 seed 沒有改動；升級不用重新建立資料庫。
- 上述功能在 Batch 06 延伸至營養資訊與七天晚餐。

## Batch 06 營養查詢及七天晚餐
- 健康專區 /#15：依原契約查樣品名稱或俗名，官方來源依 [原契約指定資料集](https://data.gov.tw/dataset/8543)，每 100 公克基準、完全相符優先、最多 50 筆；無相符回空陣列、缺值回 null。商品詳細及食材詳細也有入口。
- 本包沒有官方營養 CSV，沒有匯入真實數值；新 DB 的 food_nutrition 可為空，查詢將回 503，而非用合成值。先從原契約指定來源手動取得 CSV 或含單一 CSV 的 ZIP，核對檔案與下載版本，再執行下列指令（把路徑及版本替換成實際值）。原契約格式要求整合編號、樣品名稱、分析項、含量單位、每100克含量等；本批只測過人工測試格式，未實測官方檔案。
```powershell
uv run python scripts/import_nutrition.py "C:\你的資料夾\nutrition.csv" --source-version "實際下載日期或版本" --dry-run
uv run python scripts/import_nutrition.py "C:\你的資料夾\nutrition.csv" --source-version "實際下載日期或版本"
```
- /#16 一週晚餐：先於「我的廚具」標記炒鍋／電鍋，並設定真實家庭限制；輸入 1～1000000 元預算、1～12 人。使用既有固定七種晚餐候選（不是 LLM 自由生成），套用限制，先最大化菜色種類，再最小化整包採買成本；無可行方案回 422，不縮減每人份量、不扣庫存。
- /#17/計畫ID：從已保存報價快照確認需求與單位後加入採買清單；不修改已存快照。勾選、重送、庫存隔離沿用 Batch 05 規則。
- 首頁週曆顯示當前分頁選定的計畫、估價差額及採買入口；原契約不提供日期欄位或歷史列表，週別只保留在前端當次分頁記憶，重新整理後以本人計畫 ID 讀取並重新選週。
- 比價計畫每項可能使用展示或有來源觀測價；原版最小總包價規則保留，每筆顯示來源。只要含 demo，計畫總額與差額都視為展示估算，不是實際節省或即時售價。七餐只規劃晚餐，不提供全日飲食、個人熱量或減重計畫。
- 依 [Batch 06 驗收](docs/archive/migration-history/BATCH06_ACCEPTANCE.md) 操作。管理者展示報價維護已在 Batch 07 接線，修改後不重寫已存週計畫快照；仍需實機總驗收。


## Batch 07 管理者展示報價
- 後台登入後選「展示報價」：http://127.0.0.1:5173/admin.html#prices。API-062 讀取全部 demo／verified；API-063 只能整批替換 demo，正式有來源觀測報價唯讀，不提供新增正式來源的功能。
- 原本的合成 seed 資料可直接讀取。新增、編輯、移除、清空都先在本機草稿操作。核對**全部希望保留的列**後輸入 REPLACE 並再次確認才會送出 PUT；未包含的 demo 將被刪除，空陣列會清除全部 demo。請先備份清單，勿在真實操作資料庫測試清空。
- 每次最多 500 筆，十欄完整、指定五家賣場、TWD、包價及包裝量精度、複合唯一鍵；只接受 demo、source_url/observed_at 為 null。寫入、刪除及稽核在單一 PostgreSQL 交易內，並以表鎖序列化不同管理者的寫入。
- 操作稽核可看到 list_price_offers 與 replace_demo_price_offers，後者保存前後筆數及 SHA256 摘要，不包含整份清單或密碼。摘要不是備份；舊資料不可由摘要還原。
- 前端保存前重新查詢展示資料；若與草稿基線不同，需重新載入，送出結果不明也須重新載入。原契約沒有版本／ETag 鎖，因此兩個管理者在預檢後仍可能同時儲存，最後成功提交的完整清單生效。建議單人維護。
- 更新後重新整理前台比價會讀取新資料；已存的週晚餐計畫快照不變。展示報價非即時真實價格。正式來源匯入與驗證、外部 AI、實際官方營養 CSV、SMTP、E2E、部署均尚待實測或確認。
- 詳見 [Batch 07 驗收](docs/archive/migration-history/BATCH07_ACCEPTANCE.md)。**下一階段為完整整合驗收、安全加固、資料移轉與部署，而非新增 V1.3.5 API 契約。**

## Batch 08 整合準備
本次新增 HTTP 回應安全標頭與 Windows 驗收腳本。請參考 [Batch 08 驗收報告](docs/archive/migration-history/BATCH08_ACCEPTANCE.md)，其中區分本次實測與尚未通過的環境前置條件。原資料庫與契約未變更。正式部署尚未完成。


## Batch 09 AI、資料來源與 SMTP
**不重建資料庫、不新增 API/TABLE，不擴充拍照辨識表（保留 V1.3.6）。** 既有 .env 可沿用，新增設定有預設值；不要覆蓋原密碼及 JWT。依 [Batch 09 服務設定與驗收](docs/operations/external-services.md) 操作。
- `uv run python scripts/check_services.py`：無外部請求的本機設定檢查。真實探測需要另給 --probe-ai 或 --send-test-email，僅使用操作者指定服務，不附金鑰。
- AI 相容介面可設定請求逾時、輸出 token 上限、token 欄位及選配 JSON mode。沒有假資料模式，不自動重試、轉址或送到其他供應商。
- 官方營養匯入新增 --inspect、--expected-sha256 及七營養素覆蓋數；未含官方 CSV/ZIP。先預檢再人工核對來源，缺資料保持 null。
- 維運者以 `scripts/import_verified_prices.py` 離線匯入人工核對來源的 verified CSV；預設只預檢，寫入需 --apply --confirm-source。與既有 PUT demo 交易隔離，不刪除資料、不自動爬取、不修改舊週計畫。
- SMTP 支援 STARTTLS 或隱式 TLS（SMTP_SECURITY=starttls 或 ssl），未設定時原密碼重設 API 的錯誤處理保持不變。真正收信尚未驗證。
- 下一批：GitHub 單一 Repository 整理及可重現依賴版本；正式部署與全系統實機驗收仍待完成。

## Batch 16 雲端部署
請閱讀 [GitHub Pages 與雲端部署](docs/operations/cloud-deploy.md)。尚未發布；本機開發方式不變。

### M5 偏好記憶更新（2026-12-22；已整合 M4 開關）
本版本以原 FreshChef-M1- 為主，附上使用者提供的 1,723 道食譜 JSON，新增會員五星評價、料理日記、智慧推薦及一週食譜的個人化偏好。
升級：`uv run --locked alembic upgrade head` → `uv run --locked python scripts/import_freshchef_catalog.py --apply`。
智慧推薦需勾選「套用偏好」才會以評價排序、排除 1–2 星；一週食譜仍使用偏好。詳見 [M5 偏好記憶安裝與驗收手冊](docs/features/archive/preference/preference-memory.md)。不需重新訓練 LLM、刪除資料庫或更換原 .env。
