# 03｜環境安裝與啟動教學（Windows / VS Code）
## A. 必備工具
- VS Code、Git、Docker Desktop（Linux containers / WSL2 正常啟動）。
- Python 3.11+；建議跟現有 CI 選 3.12。uv 管理虛擬環境。
- Node.js 22.13+（CI 22）、npm。
- 建議把 ZIP 解壓到自己的 Documents 資料夾，勿用共享線上 DB。

### STEP 1 開啟專案
VS Code「檔案 → 開啟資料夾」選包含 README.md、compose.yaml、backend、frontend 的根目錄。終端機選 PowerShell，逐行驗證：
```powershell
docker version
docker compose version
uv --version
node -v
npm.cmd -v
git --version
Get-Location
```
若 npm.ps1 因執行原則被封鎖，使用 npm.cmd，不需要關閉 PowerShell 安全設定。Docker API 找不到 npipe 時先啟動 Docker Desktop 並等 Engine 就緒。

### STEP 2 建立本機設定
全新安裝才執行：
```powershell
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
uv python install 3.12
uv run --no-project --python 3.12 python -c "import secrets; print(secrets.token_hex(32))"
```
開啟 .env，將 POSTGRES_PASSWORD 換成自己的強密碼（不要 replace_me），將輸出填 JWT_SECRET_KEY，按 Ctrl+S。保留 POSTGRES_USER=freshchef_app、POSTGRES_DB=freshchef、POSTGRES_HOST=127.0.0.1、POSTGRES_PORT=5433。AI_ENABLED=0、SMTP 留空。各組員不共用 .env，嚴禁貼到 GitHub 或聊天室。不要在既有 DB 突然更換 .env 密碼。

### STEP 3 啟動 DB
```powershell
docker compose up -d
docker compose ps
docker compose port postgres 5432
```
預期 Healthy、127.0.0.1:5433（Docker 內 5432）。若 unhealthy 先查看 `docker compose logs postgres --tail 50`，勿刪 volume。
```powershell
uv sync --python 3.12
uv run alembic upgrade head
uv run python scripts/seed.py
uv run python scripts/check_db.py
uv run python scripts/check_services.py
```
check_db 預期 29 業務表與 alembic_version=0001。seed 僅新 DB 初始化；包含分類、廚具與合成展示報價，不合成營養資料或建立會員。check_services 在未配置時回報停用/未設定，不代表外部服務故障。

### STEP 4 建管理者與啟動 API
```powershell
uv run python scripts/create_admin.py
uv run uvicorn backend.main:app --host 127.0.0.1 --port 8000
```
建立唯一管理者帳號（密碼至少 12 字元），輸入密碼不會顯示。既有帳號切勿再建立；沒有 demo/demo。保持終端機 A 開啟。用瀏覽器開 http://127.0.0.1:8000/api/v1/health，預期 success:true、database:connected；http://127.0.0.1:8000/docs 是 Swagger。

### STEP 5 啟動前端
VS Code 終端機按 + 開 B（不關 A）：
```powershell
cd frontend
npm.cmd install
npm.cmd run dev
```
前台 http://127.0.0.1:5173/：註冊自己的測試會員後登入；後台 http://127.0.0.1:5173/admin.html：用 STEP 4 的管理者帳密。先使用人工測試資料，不帶真實家人或會員資訊。正式建置 `npm.cmd run build`（包含 tsc）；本機 preview 4173 仍需 API。

## B. 已有 Modern Batch 01～09 的同一位開發者（不重建資料）
1. Ctrl+C 停止原 API/Vite。解壓新 ZIP 到新資料夾；複製本人既有且私有的 .env，若有已上傳頭像則保留 instance 或 AVATAR_DIRECTORY 設定。
2. compose 專案名稱 freshchef-modern 與 pg_data 沿用。先備份再啟動，步驟為 docker compose up -d、uv sync、uv run alembic upgrade head、uv run python scripts/check_db.py，接著啟動 API 與 Vite。
3. 不重跑 seed（可能補回被移除的展示報價），不重建管理者、不下 docker compose down -v，不把舊 MySQL .env 搬到 PG。
4. 同一電腦跑兩位組員的獨立 DB 時，需各自有不同 Compose project 名稱（例如 -p freshchef-member-a）與不同 host port，勿誤用對方 volume；個人電腦可獨立沿用預設。隔離測試 DB 5434 專用。

## C. 常見故障
|訊息／情況|排查|
|---|---|
|Docker npipe not found|開啟 Docker Desktop，docker version 要見 Server|
|npm.ps1 UnauthorizedAccess|用 npm.cmd install / npm.cmd run dev|
|請設定 PostgreSQL 密碼|.env 是否已存檔、不是 replace_me|
|password authentication failed|既有 volume 首次初始化密碼與 .env 不一致：核對原本密碼，不刪資料；有授權且備份後由 DB 負責人處理|
|5432 或 5433 混淆|docker compose port postgres 5432 顯示主機實際 port|
|8080/8000/5173 已用|停止舊 Uvicorn/Vite，避免另一版本；Vite strictPort，不擅自改 proxy|
|/docs 404|確認用 8000 而非舊 Flask 5000；終端 A 正在執行 backend.main:app|
|登入 401 / 403|會員與管理者 token 分開，登入相應頁；檢查 JWT、DB session|
|管理者 duplicate|帳號已存在；不要 INSERT 同名或改 DB 原密碼|
|AI/Nutrition 503|選配服務/資料未配置，見 07；不虛構成功|
|安裝/編譯失敗|保留第一個 error，確認版本/網路；不要用 --force 亂裝或忽略型別檢查|

結束本機開發：先 Ctrl+C 停 API/Vite，再於根目錄 docker compose stop（保留 volume）。正式測試請看 08，先隔離 DB，切勿將測試寫入開發 DB。
