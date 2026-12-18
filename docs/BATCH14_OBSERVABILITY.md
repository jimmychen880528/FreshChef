# Batch 14｜系統日誌、運行監控與異常處理

FreshChef AI V1.3.5 Modern，沿用 Batch 13。維持 Python FastAPI / PostgreSQL / TypeScript Vite / Docker；原 60 項業務 API、API 編號、YAML、29 業務表與 Alembic 0001 不變。營運功能另列為非原契約端點（不增加 Swagger 60 項計數）。

## 1. 一般使用

完成原版本環境後，將本 ZIP 解壓到新資料夾，保留自己的 .env、原 Compose project name、PostgreSQL volume 與頭像檔。先停止舊版 Uvicorn/Vite，開啟 Docker Desktop，VS Code 開啟專案根目錄。

```powershell
docker compose -f compose.yaml -f compose.full.yaml up -d --build
docker compose -f compose.yaml -f compose.full.yaml ps -a
```

若原 project name 不是 freshchef-modern，沿用自己的 `-p 原名稱`；不可刪除或重建 volume。

- 前台：http://127.0.0.1:5173/
- 管理後台：http://127.0.0.1:5173/admin.html
- Swagger：http://127.0.0.1:5173/docs

用原管理者帳號登入，點選「系統運行狀態」，手動點重新整理。沒有預設 demo 帳號，不須重建原管理者。一般會員不能查看監控。

如果原本使用 uv + Vite（非全容器），保留原安裝方法；後端改使用以下啟動指令（從根目錄）：

```powershell
uv run --locked uvicorn backend.main:app --host 127.0.0.1 --port 8000 --no-access-log --log-config deploy/logging.json
```

另開 VS Code 終端機，從 frontend 執行 `npm.cmd run dev`（已經執行 npm.cmd ci 的情況）。Docker 全容器模式不用再開 Uvicorn 或 Vite。

## 2. 三個營運端點及相容原 health

| 路徑 GET | 權限 | 成功／失敗 |
|---|---|---|
| /api/v1/health/live | 不需登入 | 200 alive；僅 HTTP 程序是否回應 |
| /api/v1/health/ready | 不需登入 | 200 connected；503 DB 不可用或 revision 不符／probe 進行中 |
| /api/v1/admin/system-status | 管理者 JWT + DB session | 200 監控資料；401 未登入或撤銷、403 會員憑證、DB 無法驗證時不放行 |
| /api/v1/health | 不需登入（原有） | 相同 success/error 信封，Batch 14 改用 readiness probe |

公開 health 不揭露 PostgreSQL host、帳號、查詢、憑證、資料筆數、外部服務設定或例外原因。Readiness 做 SELECT 1 與 Alembic revision 0001 檢查；不代表 29 張表的所有資料、外鍵或讀寫權限均正常。使用專用 NullPool probe，不占用業務連線池；單一 probe 加上 5 秒快取，並行 probe 回傳 checking/503，不排隊再開大量連線。連線 2 秒 timeout、SQL 1.5 秒 statement_timeout（每 statement 而非整個 HTTP 強制 deadline），不保證 DNS 或 OS 所有異常有硬性總秒數。正常業務 DB 連線加 5 秒 connect_timeout、5 秒 pool_timeout、hide_parameters；未變更業務 SQL statement timeout。

```powershell
Invoke-RestMethod http://127.0.0.1:5173/api/v1/health/live
Invoke-RestMethod http://127.0.0.1:5173/api/v1/health/ready
```

若 DB 故障，liveness 仍可 200，但 readiness 503；因後台帳號/session 必須由 DB 驗證，後台監控也可能暫時無法顯示，不用為了監控繞過權限。

```powershell
docker compose -f compose.yaml -f compose.full.yaml ps -a
docker compose -f compose.yaml -f compose.full.yaml logs --tail 80 api
docker compose -f compose.yaml -f compose.full.yaml logs --tail 80 postgres
```

無須為驗收停止、刪除或破壞原資料庫。

## 3. 管理後台監控欄位

- 運行時間：該 API 程序建立後秒數。
- 請求總數與 2xx / 3xx / 4xx / 5xx / other：完成或終止的 /api/v1/ 與 /media/ 請求（包含未知路徑、401、413）。不計健康檢查、系統狀態端點、Swagger、靜態資源；Nginx 尚未轉送的失敗不列入 API 統計。
- 平均：自程序啟動累計平均；P95：最近 256 筆、nearest-rank 計算，沒有樣本時 null，非全歷史百分位。
- 最近請求：最多 20 筆，只含時間 UTC（前端轉台北）、路由範本、方法、HTTP 狀態、耗時、請求編號及串流中斷指標。未送 response start 記為內部 status 0（other），不是 HTTP 0。若 header 已送出後串流失敗，原 status 不變，另計 stream_failed。
- AI 文字 / 影像 / SMTP：本地設定檢查只回傳 configured、disabled、invalid，不主動對外呼叫；紀錄實際 provider 嘗試成功、不可用與異常次數。JSON 解析完成／SMTP 接受不代表 AI 結果正確或郵件已到達收件匣。SMTP 只記 send_reset 寄送嘗試，原忘記密碼防帳號枚舉回應保持相同；設定缺失之前置驗證可能尚未觸發 provider。AI 重試政策不變，未設定或失敗沿用原 503，不改用假資料。

監控在程序記憶體，程序重啟歸零，多 worker 各自統計；不是集中式監控、長期儲存、稽核追蹤或 SLA 證明。沒有自動輪詢或背景外部服務探測，無額外對外流量。已有管理者操作稽核維持自己的資料表及 API。

## 4. JSON 日誌及排錯

API middleware 由伺服器產生 32 位小寫 hex 的 X-Request-ID，不接受呼叫者指定的 ID。前端錯誤訊息可顯示此編號，搭配 Docker logs 查找。應用發生未預期例外，在尚未送出 response 時回傳原通用 500 envelope，不公開 trace 或 SQL 內容；資料驗證、JWT、APIError 仍使用既有邏輯。

```powershell
docker compose -f compose.yaml -f compose.full.yaml logs --tail 100 api
docker compose -f compose.yaml -f compose.full.yaml logs --tail 100 web
# 搜尋自己的 request id（例：先把錯誤畫面的實際編號代入）
$id = "請填入畫面的請求編號"
docker compose -f compose.yaml -f compose.full.yaml logs --tail 300 api | Select-String -SimpleMatch $id
```

下面是格式示例，不是實際使用者事件：

```json
{"event":"request","at":"2026-12-13T04:00:00.000+00:00","request_id":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa","method":"GET","route":"/api/v1/ingredients/{ingredient_id}","status":401,"duration_ms":1.2,"stream_failed":false}
```

- 以固定白名單欄位建構事件，而非嘗試事後 regex 遮蔽所有秘密。不記錄原始 URL/query、request/response body、IP、cookie、Authorization、email、密碼、個資、圖片、prompt、AI key、SMTP 帳密、例外文字或 traceback。
- Docker Uvicorn 使用 deploy/logging.json 及 --no-access-log；非應用 runtime log 只出固定 component/level/timestamp。若用舊版裸 uvicorn 指令，可能仍有原始 access log；應改用第 1 節指令。
- Nginx proxy access JSON 僅 status、耗時、回應 bytes、API request id（若未到 API 則沒有有效編號）；不輸出 raw path 或 IP。Nginx 的 crit runtime log、PostgreSQL 原廠日誌、migrate/命令列輸出並非本應用 JSON 管理範圍，仍須保護並核對，不保證所有基礎設施日誌均已遮蔽。
- 全容器 API、web、migrate 各 json-file max-size 10m、max-file 3；本機 Uvicorn stdout/stderr 不自動輪替。GitHub/聊天不可貼含敏感內容的真實 DB 或第三方 runtime 日誌。
- 代理在 API 前發生 413/502 等可能不會帶 API request id；查看 web log 而不是假設應用已收到。

## 5. 驗收與後續

```powershell
uv run --locked pytest -q -rs
uv run --locked python scripts/check_structure.py
uv run --locked python scripts/check_observability_runtime.py
uv run --locked python scripts/check_frontend.py
uv run --locked python scripts/check_repository.py --require-locks
```

已有 CI 中的 PostgreSQL 身分整合與 Docker smoke 增加監控端點測試；沿用原 10 項 PG 測試及 15 個 browser E2E（E2E-13 追加監控頁、刷新、角色隔離與撤銷測試）。沒有修改原 OpenAPI、schema、seed、migration 或依賴鎖。實際 PostgreSQL、Docker/Nginx 與真瀏覽器未在本次開發環境運行；不等於已通過。單元測試涵蓋權限、白名單與 request ID、錯誤安全回應、服務模擬測試、統計邊界與 probe。實際 provider 仍需使用者在自己環境授權設定後測試。

後續若需正式上線：加上集中式 metrics 與告警（Prometheus/Grafana 或其他服務）、HTTPS、真正日誌匯集及 retention、SLO/錯誤預算與敏感資料稽核；無須本階段就新增 Redis、資料表或付費服務。
