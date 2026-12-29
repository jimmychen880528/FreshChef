# FreshChef AI V1.3.5 Modern｜Batch 12 全系統 E2E 驗收

## 1. 範圍與安全界線

沿用 Batch 11 完整專案，原 60 項 API YAML、29 張業務資料表、FastAPI、TypeScript、前端設計、PostgreSQL migration、seed、原 Docker 部署及兩份鎖檔保持不變。本批新增驗收架構和案例，不改業務契約。十二份交接文件也保留。

**兩個獨立驗收 profile：**

| 模式 | 瀏覽器 | HTTP API | 資料 | 用途 |
|---|---|---|---|---|
| fixture（預設） | 真實 Chromium | 本機合成測試替身 | 記憶體／測試進程結束消失 | 快速檢查 SPA 操作、表單、串接路徑、錯誤呈現 |
| postgres | 真實 Chromium | 真實 FastAPI + SQLAlchemy + PostgreSQL | 專用 freshchef_e2e DB | 真實業務交易、權限、資料持久化與 UI 串接 |
| 既有測試 | 不需要 | FastAPI TestClient 等 | 測試替身或專用 freshchef_test | 單元、契約、真實 PG 業務測試 |
| Batch 11 容器 smoke | 不需要 | Docker Nginx / FastAPI | 原 Docker CI 隔離專案 | 真實容器啟動／代理／健康與基本身分流程 |

fixture **不是正式後端**，不測真實 PostgreSQL、JWT 加密、安全機制或真實 AI 模型，不能當作正式功能實機驗收。postgres profile 使用真實後端，但 AI 使用進程內明確標示的確定性替身、營養資料使用 example.invalid 的合成來源；不發外部 AI/SMTP、不花模型費用、不匯入真實營養資料。試驗用 HTTP server 僅聽本機隨機連接埠；不進正式映像、不提供給其他使用者。瀏覽器阻擋非本機資源請求。

## 2. 新增檔案

- `e2e/browser_workflow.py`：同一組 15 個瀏覽器案例，兩個 profile 共用。
- `e2e/browser_fixture.py`：合成 HTTP fixture，不讀取 .env、不連資料庫。
- `e2e/postgres_server.py`：獨立 PG guard、migration、合成資料、test-only FastAPI HTTP server。
- `scripts/run_browser_e2e.py`：CLI 啟動與 JSON 測試報告，失敗為非零 exit code。
- `compose.e2e.yaml`：獨立專案 freshchef-modern-e2e，專用 DB、角色、port 15434、volume。
- `requirements-e2e.txt`：額外固定 Playwright 及其依賴版本，不修改 uv.lock 或正式 image。
- `tests/test_e2e_support.py`：11 個驗收基礎設施測試（含 guard、模型候選驗證、實際合成 HTTP 流程）。
- `docs/archive/migration-history/BATCH12_ENDPOINT_CHECKLIST.md`：原 60 API 端點逐支驗收追蹤。
- `.github/workflows/ci.yml`：增加 browser-e2e job，兩個 profile、sanitized report；保留原四個 job。

## 3. 15 項自動化瀏覽器案例

| 案例 | 驗收流程 | 重要斷言 |
|---|---|---|
| E2E-01 | 註冊、登入、首頁 | 201/200、正確會員 ID、首頁統計 |
| E2E-02 | 圖片辨識、人工候選 | 確認前不入庫；選擇候選後預填 |
| E2E-03 | 新增、修改與查詢庫存 | 日期、備註保存及清單顯示 |
| E2E-04 | 效期通知 | 生成通知，全部標記已讀後畫面更新 |
| E2E-05 | 家庭人數、成員、廚具 | 真實資料操作或 fixture 同形回應 |
| E2E-06 | AI 推薦、缺料 | 有缺料的合成食譜，推薦不扣庫存 |
| E2E-07 | 缺料加入採買、已買 | 採買變更不自動入庫 |
| E2E-08 | 料理完成、日記 | 已用完、日記可見，預設庫存清單排除 |
| E2E-09 | 營養樣品 | 每 100g、缺值與零分開（合成數值） |
| E2E-10 | 賣場比價 | 合成展示價清楚標示、整包估價 |
| E2E-11 | 七天晚餐快照、週採買 | 七天、估價在預算內、依 ID 讀取、採買不入庫 |
| E2E-12 | 會員 A/B 資料隔離 | 他人食材、採買、食譜、計畫不可讀寫；角色錯誤 403 |
| E2E-13 | 管理後台 | 會員清單、主檔新增、稽核、管理者登出不影響會員 |
| E2E-14 | 會員登出 | 舊 token 回 401；B 不被 A 登出 |
| E2E-15 | 手機寬度、錯誤 | 390px 首頁、無水平溢出、未捕獲 JS 例外及非本機請求 |

順序具有依賴性：先註冊和建資料，再料理與跨帳號／登出驗收；失敗停止，尚未執行的案例不計入 PASS。不是 15 個獨立可任意排序的 pytest。原契約剩餘操作及外部服務的測試仍需各自驗收。未加新業務 API，也未擅自加入拍照歷史表或 Q 版生成。

## 4. Windows / VS Code 操作（不影響原系統）

若只使用網站，沿用 [Batch 11 Docker 部署指南](docker.md)，不是必須先跑 E2E。若驗收，另開 PowerShell，在此批新專案根目錄執行：

```powershell
uv sync --locked --python 3.12
uv pip install --python .venv/Scripts/python.exe --no-deps -r requirements-e2e.txt
uv pip check --python .venv/Scripts/python.exe
uv run --no-sync python -m playwright install chromium
cd frontend
npm.cmd ci --no-audit --no-fund
npm.cmd run build
cd ..
```

此為測試環境需 uv/Python、Node.js/npm、Playwright Chromium；下載需網路。Playwright 套件是額外測試依賴，使用 `--no-sync` 以免 uv sync 把額外依賴移除。正式容器仍只安裝既有 runtime 套件。

### A. 先跑不需要 DB 的瀏覽器 fixture

```powershell
uv run --no-sync python scripts/run_browser_e2e.py --profile fixture
```

預期（尚待實際瀏覽器執行）各案例 PASS，最後 15/15，JSON 報告在 `test-results/browser-fixture.json`。若失敗顯示 FAIL、失敗 case / error type，exit code 非零，不會把未執行案例算成功。若瀏覽器缺失，重新安裝 Playwright chromium。可以指定 `--chromium` 指向已安裝相容 Chromium。不要在這一步加入自己的會員帳密或真實圖片。

### B. 真實 FastAPI + PostgreSQL（獨立資料庫）

先啟動 Docker Desktop。在**同一個 PowerShell** 新增只使用於此 E2E DB 的獨立密碼（自行設定長且唯一的字串，不要沿用正式 .env 密碼）：

```powershell
$secure = Read-Host "請輸入獨立 E2E PostgreSQL 密碼" -AsSecureString
$env:FRESHCHEF_E2E_DB_PASSWORD = [System.Net.NetworkCredential]::new("", $secure).Password
Remove-Variable secure
docker compose -f compose.e2e.yaml config --quiet
docker compose -f compose.e2e.yaml up -d
docker compose -f compose.e2e.yaml ps
```

確認 postgres healthy，再執行：
```powershell
uv run --no-sync python scripts/run_browser_e2e.py --profile postgres
```

程式硬性規定主機 127.0.0.1、port 15434、資料庫與使用者皆是 freshchef_e2e，並在連線後檢查實際 DB/role；禁讀原 .env，關閉 AI/SMTP 設定，先檢查目標再 upgrade/seed。每次合成資料帶隨機識別碼，測試資料留在獨立 DB 便於追查；不清除任何資料、不打開正式 5433。測試 server 及暫存頭像目錄結束即移除，JSON 不含帳密、token、DOM、個資。
```powershell
docker compose -f compose.e2e.yaml stop
Remove-Item Env:FRESHCHEF_E2E_DB_PASSWORD
```

此 stop 不刪 volume；**不要**將 compose.e2e.yaml 與原 compose.yaml/-f compose.full.yaml 合併使用，也不要設定相同的 project name。既有 5433 PostgreSQL 可以保持運作。不要刪除原資料庫 volume。如果反覆跑同一專用 E2E DB，合成記錄會累積；CI 每次全新服務不受累積限制。

### C. 既有 10 項 PG 驗收、容器與手動驗收

原有 `compose.test.yaml` (5434) 及各 PG pytest 流程不變，詳見 Batch 10/11 文件。原 60 API 規格與追蹤表見 BATCH12_ENDPOINT_CHECKLIST.md；正式 AI／SMTP／官方營養來源、真實報價在獨立安全環境驗收，不用正式帳號測試。若要驗收 Batch 11 真實 Nginx/容器，先按 Batch 11 指南啟動後使用 check_docker.py（預設唯讀）。
GitHub CI 的新 job 同時測 fixture 和 postgres（預設依序，前者失敗則後者不執行）。真實 PostgreSQL job、Docker smoke job 仍各自執行原流程。CI 尚未上傳或實際跑過，不可將 workflow 存在視為成功。

## 5. 本批執行證據與限制

詳細執行輸出及 baseline 比對在 `docs/archive/evidence/batch12/`。**182 pytest passed、10 PG skipped、179 subtests passed**（新增 11 個支援測試包含在 182 內）；靜態契約 5/5、前端規則 28/28、TypeScript/Vite 編譯與 repo 鎖檔檢查通過。本環境的 Chromium 啟動 wrapper 存在，但實際 browser binary 缺失，Playwright 啟動失敗，**15 項 UI 尚未實跑**；沒有 Docker、PostgreSQL server，真實 PG transaction 及實機容器待驗。HTTP fixture 流程、模型輸出與 production candidate 驗證、環境 guard 等已執行；不可將 fixture HTTP PASS 視作真實 API、JWT 或 DB 安全性通過。依賴由 Batch 10 已鎖定的環境再使用，非這次全新依賴下載。

未覆蓋所有瀏覽器畫面、所有參數邊界、所有 HTTP status 組合；尚無全瀏覽器矩陣、真實 AI／SMTP 驗證、人工可用性、正式壓測、完整安全掃描、備份還原驗收。Batch 13 建議針對資安、PostgreSQL/頭像一致備份與還原演練（先使用獨立測試環境），不得自行放寬正式環境保護。
