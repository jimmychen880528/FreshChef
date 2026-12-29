# FreshChef AI V1.3.5 Modern｜Batch 11 全容器部署

## 1. 本批範圍

以 Batch 10 ZIP 為基線。**保留原 60 項 API 契約、29 張 PostgreSQL 業務資料表、Alembic 0001、原 Git 單一 repo、前端版型及 12 份交接文件。** 未新增業務 API、未變更 schema、未搬移 MySQL 資料。原 `compose.yaml`／`compose.test.yaml` 完全不改；新增 `compose.full.yaml` 作為選用的部署疊加檔。

```mermaid
flowchart LR
    A["瀏覽器 127.0.0.1:5173"] --> W["web：Nginx / Vite 編譯檔 :8080"]
    W -->|"同源 /api、/media、/docs"| B["api：FastAPI / Uvicorn :8000"]
    B --> D[("postgres：PostgreSQL :5432")]
    M["migrate：Alembic one-shot"] --> D
    D --> P["既有 pg_data volume"]
    B --> F["既有 instance/avatars 掛載"]
    S["Swagger / Postman 127.0.0.1:8000"] --> B
```

| Service | 用途 | 完成條件 |
|---|---|---|
| postgres | 保留 PostgreSQL 16 與原具名 volume | healthy |
| migrate | upgrade head、檢查 29 表與 0001；不自動 seed | Exited (0) 是正常 |
| api | 非 root FastAPI，先驗證設定與 DB，再啟動 | healthy |
| web | Vite 正式產物與 Nginx 同源代理 | healthy |

預設僅發布至主機 loopback；非正式對外公開部署。API／web root filesystem 唯讀，tmpfs 可寫，API 的頭像 bind mount 可寫。外部 AI／SMTP 保留原設定，預設不啟用。啟動時不呼叫外部 AI 或寄信。

## 2. Windows：已安裝 Batch 10 的升級方法（保留資料）

1. 關閉原有 VS Code 中 Uvicorn/Vite 終端（Ctrl+C），**Docker Desktop 保持開啟**。
2. 將 ZIP 解壓縮到新資料夾，VS Code 開啟內部 `FreshChef_AI_V1.3.5_Modern`。
3. **複製自己原本 Modern 專案的 .env** 到新專案根目錄；不覆寫 PostgreSQL 密碼與 JWT。如果先前有上傳頭像，把自己舊版的 `instance/avatars` 搬到新版同路徑（先複製並保留舊檔），或在 .env 加上 `DOCKER_AVATAR_HOST_DIRECTORY=C:/你的實際目錄/avatars` 指向原資料夾。若舊 `AVATAR_DIRECTORY` 是自訂路徑，必須指定新掛載來源，不能只建立空資料夾。原 `AVATAR_PUBLIC_BASE_URL` 的值要保留，因為既有頭像網址也儲存於 DB。
4. 確認原來的專案名為 freshchef-modern。若原本你使用自訂 `-p` 或 `COMPOSE_PROJECT_NAME`，這次仍需沿用同一名稱。不確定時先執行 `docker compose ls` 及 `docker volume ls` 核對舊資料庫；不要刪除任何 volume。

VS Code 終端（PowerShell，根目錄）逐行：

```powershell
docker compose version
docker compose ls
docker compose ps
New-Item -ItemType Directory -Force instance/avatars
docker compose -f compose.yaml -f compose.full.yaml config --quiet
docker compose -f compose.yaml -f compose.full.yaml up -d --build
docker compose -f compose.yaml -f compose.full.yaml ps -a
```

若指定自訂頭像路徑，請在主機先確認該目錄存在，而非只建立預設路徑。首次建置需要 Docker 能下載 Docker Hub、GHCR、PyPI 和 npm 套件；可能花數分鐘。不要使用 `docker compose down -v`、`docker volume rm` 或重複建立原本的管理者／測試資料。

## 3. 全新安裝（原本沒有 Modern 資料庫）

只有 Docker Desktop + Docker Compose v2 即可建置啟動，不必在 Windows 另外安裝 Node.js/Python/uv；之後若使用本機自動化驗收腳本，才需要 Python 3。

```powershell
Copy-Item .env.example .env
New-Item -ItemType Directory -Force instance/avatars
$bytes = New-Object byte[] 48
$rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
$rng.GetBytes($bytes)
[Convert]::ToBase64String($bytes)
$rng.Dispose()
```

在 .env 設定新的 PostgreSQL 密碼（不可保留 replace_me），將最後生成的隨機字串貼入 JWT_SECRET_KEY。敏感設定只保留在自己電腦，不要截圖、提交 Git 或在聊天室分享。維持 POSTGRES_PORT=5433、AI_ENABLED=0、SMTP 留空，然後：

```powershell
docker compose -f compose.yaml -f compose.full.yaml config --quiet
docker compose -f compose.yaml -f compose.full.yaml up -d --build
docker compose -f compose.yaml -f compose.full.yaml ps -a
```

**全新且確認空的 DB**：手動匯入展示 seed（非真實最新價格）及建立管理者。

```powershell
docker compose -f compose.yaml -f compose.full.yaml exec api python scripts/seed.py
docker compose -f compose.yaml -f compose.full.yaml exec api python scripts/create_admin.py
```

既有 DB 不重跑 seed，不重建管理者。create_admin 要求至少 12 字元密碼；不能覆蓋已存在的名稱。

## 4. 開啟畫面、API 及驗收

| 項目 | 預設 URL |
|---|---|
| 會員前台 | http://127.0.0.1:5173/ |
| 管理者後台 | http://127.0.0.1:5173/admin.html |
| Swagger（同源代理） | http://127.0.0.1:5173/docs |
| Swagger（API 直連） | http://127.0.0.1:8000/docs |
| API health | http://127.0.0.1:5173/api/v1/health |
| 原始 YAML | http://127.0.0.1:5173/openapi.yaml |

Swagger UI 的前端資源仍依賴 FastAPI 預設 CDN，無外網時可能只能取 OpenAPI JSON/YAML。Postman 的既有 collection 使用 API 直連（照原設定）。

```powershell
docker compose -f compose.yaml -f compose.full.yaml ps -a
docker compose -f compose.yaml -f compose.full.yaml exec api python scripts/check_db.py
Invoke-RestMethod http://127.0.0.1:5173/api/v1/health
```

若主機有 uv（舊版使用者）：在根目錄執行以下純 Python 標準庫腳本；不需要安裝 FastAPI，也不會新增會員或修改 DB。

```powershell
uv run --no-project --python 3.12 python scripts/check_docker.py
```

或有 Python 時 `python scripts/check_docker.py`。修改了 DOCKER_WEB_PORT 時帶 `--base http://127.0.0.1:你指定的連接埠`。預設驗收 HTTP health、兩個編譯入口、Swagger、60 個契約端點、原始 YAML hash、401/404。會員／管理者原本的帳密可用來手動登入，不需要再註冊；前後端的完整業務驗收另做。

## 5. 啟停與故障排查

```powershell
docker compose -f compose.yaml -f compose.full.yaml logs --tail=100 migrate api web
docker compose -f compose.yaml -f compose.full.yaml stop web api
```

第二行保留 PostgreSQL 運作，方便切回 Batch 10 的本機 uv/Vite 開發模式（見原 Batch 10 文件）。要重新啟動容器模式，先停本機 uv/Vite 再執行同一個 up 指令。若要暫停 PostgreSQL，可用同一組 compose 參數的 stop，不刪 volume。

| 狀況 | 做法 |
|---|---|
| Docker 無法連線 | 開啟 Docker Desktop 等 Engine ready，再用 docker compose version / docker info |
| Port already allocated | 先停原本 uvicorn/Vite；或在 .env 改 DOCKER_API_PORT、DOCKER_WEB_PORT；以新主機 port 開頁。既有頭像公開網址不能任意更改；預設 port 最簡單。 |
| PostgreSQL auth failed | 沿用舊 PostgreSQL 使用者、密碼與 DB；`docker compose port postgres 5432` 顯示的是主機 port，容器內固定 postgres:5432。變更 .env 不會自動修改已存在的 DB 密碼。 |
| migrate Exited(1) 或 API unhealthy | 查 migrate 與 api logs；確認 .env 並執行 check_db；不刪 volume、不手動 stamp migration。 |
| migrate Exited(0) | 正常；它是一次性 migration service，不是常駐 API。 |
| 頭像目錄不存在 | 先建立／指定原資料夾，保留舊照片；檢查 DOCKER_AVATAR_HOST_DIRECTORY。 |
| 頭像目錄無法寫入 | 容器 UID/GID=10001。Windows Desktop 確認該資料夾可供 Docker 使用；Linux 管理者需為實際授權的專案資料夾授予該 UID 寫入權限（例如 ACL）。不要任意 chmod 777 或對其他資料夾遞迴改權限。 |
| 頭像路徑 404 | 檢查原 AVATAR_PUBLIC_BASE_URL 和原檔案是否保留，前端以 /media/avatars/ 同源讀取；原 URL 需一致。 |
| AI/SMTP 無法使用 | 確認容器網路、服務網址、外部憑證與費用；容器內 localhost 不代表 Windows 主機。不要直接改成公開位址、不要在日誌貼出 secret。 |

注意：`docker compose config` 無 --quiet 可能顯示機密；輸出 logs 分享前必須檢查是否含帳密／token／個資。若新安裝與既有 DB 同時存在，先核對 project name 和 volume；本案不自動搬移或清除資料。

## 6. 開發檔案／CI／驗收結果

| 路徑 | 功能 |
|---|---|
| compose.full.yaml | 延伸原 compose，migrate/api/web、healthcheck、環境及掛載 |
| deploy/api.Dockerfile | 鎖定 uv 依賴、Python 3.12 runtime、不含 dev 套件 |
| deploy/web.Dockerfile | Node 22 鎖定 npm ci / Vite build、Nginx runtime |
| deploy/nginx.conf | 保留前台、後台、原 API/Swagger/頭像路由，動態 Docker DNS |
| .dockerignore | 建置 context allowlist，排除 .env、私有資料、依賴及快取 |
| deploy/docker_runtime.py | migration 與跨容器 DB preflight、head/schema 檢查與 Uvicorn |
| scripts/check_docker.py | 一般唯讀 HTTP 冒煙驗收；另有 CI 隔離合成資料模式 |
| tests/test_docker_deployment.py | 9 項單元／靜態設定測試 |
| .github/workflows/ci.yml | 保留 3 個既有 job，新增 docker-smoke job |

本次環境確實執行：
- 171 passed、10 PG skipped、179 subtests passed（9 新增測試包含在 171 中）；沿用 Batch 10 實際安裝的鎖定環境。
- 5/5 後端/契約靜態檢查；28/28 前端邏輯檢查；repo 鎖檔政策通過。
- TypeScript/Vite build 成功；沿用 Batch 10 鎖定的 node_modules。此次獨立 offline fresh install 因快取不足未成功；鎖檔原始內容不變。
- Docker Compose 真實解析、映像下載/build、Nginx config test、容器網路與權限、實際 PostgreSQL CRUD、Windows 實機以及 GitHub Actions **尚未驗證**（本環境無 Docker 或 PostgreSQL server）。
- CI docker-smoke 設計為 hosted runner 隔離專案，會建置、測試真實 API/DB、合成會員 JWT/頭像/登出與容器重啟；未真正執行前不可標為通過。清理步驟僅限 CI 隔離專案，禁止複製到日常 DB 操作。
- 未實作 TLS、部署到雲端、安全掃描／SBOM、連線容量壓測、正式商業資料備份還原／異地備援。基礎映像使用版本標籤，未固定 digest。代理模式會使既有依 IP rate limit 共享代理 IP（不信任客戶偽造 header）；僅適合本機單人使用。公開部署需要重新規畫可信代理、TLS、最小權限角色、備份與安全驗收。

官方實作參考：
- Docker Compose startup order: https://docs.docker.com/compose/how-tos/startup-order/
- Docker Compose merge: https://docs.docker.com/compose/how-tos/multiple-compose-files/merge/
- uv Docker: https://docs.astral.sh/uv/guides/integration/docker/
- Nginx proxy: https://nginx.org/en/docs/http/ngx_http_proxy_module.html

## 7. 下一批建議
Batch 12：先完成 Windows Docker 真實驗收與 GitHub CI，然後以獨立測試資料執行端到端／跨會員隔離／管理員角色流程、備份還原與發佈清單。原 60 API 程式碼覆蓋不等同 60 API 實機驗收通過。
