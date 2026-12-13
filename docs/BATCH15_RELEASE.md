# Batch 15｜V1.3.5 Modern 交付候選 RC1

**日期：2026-12-13（台北）**。以 Batch 14 ZIP 為基線；V1.3.5 的需求凍結，收尾範圍限定交付、驗收、版本識別、獨立展示及發布準備，不加入 V1.4.0 Agentic RAG，也不新增拍照辨識資料表或修改已凍結的 60 項 API。

## 1. 本批交付

- 累積 Batch 01～15 完整 source ZIP（同時包含十二份原交接文件、歷史測試證據、原 60 API YAML、Postman、PostgreSQL migration、schema、seed、Python/Node 鎖檔）。
- `RELEASE_MANIFEST.sha256`：除清單本身之外所有交付檔案的 SHA256 清單。ZIP 驗證可檢查精確檔案集合，解壓後檢查列出的檔案；此為完整性校驗，非簽章或來源身分保證。
- `scripts/release_acceptance.py`：離線候選驗收、獨立 PG 驗收、本機 HTTP 唯讀 smoke，JSON 報告表明每項 PASS/FAIL/NOT_RUN，不能把「未執行」當通過。
- `compose.demo.yaml`：完全獨立的期末演示環境，不使用原會員資料、原 .env、原 volume、不提供 AI/SMTP 假成功。
- 本文件、[展示指南](BATCH15_DEMO.md)、[使用手冊](BATCH15_USER_GUIDE.md)、[發布門檻](BATCH15_RELEASE_GATES.md)、[本地驗收證據](batch15_evidence/RESULTS.md)。

**這是 V1.3.5 功能交付候選版（RC1），尚非正式上線發布。** 程式與靜態規格覆蓋不能證明全功能或真正第三方服務已驗收。

## 2. Windows／VS Code：已經使用 Batch 14

1. 停止舊版 Uvicorn/Vite，將新版 ZIP 解壓到新資料夾。開啟專案根目錄。
2. 真實資料模式沿用原 project name、PostgreSQL volume、原 .env、原 JWT 與頭像目錄。不要覆寫密碼、重新建帳號或刪除 volume；若升級前需要備份，參考 Batch 13，先安排冷備份再核對與演練。
3. Docker Desktop 開啟後執行下列指令。若你原先使用其他 `-p` 專案名稱，所有指令加原名稱，不要另開新 DB。

```powershell
docker compose -f compose.yaml -f compose.full.yaml up -d --build
docker compose -f compose.yaml -f compose.full.yaml ps -a
```

前台 http://127.0.0.1:5173/，後台 http://127.0.0.1:5173/admin.html，Swagger http://127.0.0.1:5173/docs。現有帳號照原密碼登入。全容器模式不用另外開 Uvicorn/Vite。**本次未修改原 DB migration，不需要手動重建。**

新組員第一次安裝請參考 [Batch 10](BATCH10_REPOSITORY.md) 及 [Batch 11](BATCH11_DOCKER.md)，先自訂私密 .env、初始化全新資料庫並建立管理者，不能沿用別人的密碼。若只是演示，優先使用獨立 demo stack。

## 3. 一次執行候選版本驗收

在新解壓目錄（不要放使用者真實資料、frontend/.env.*）安裝鎖定依賴：

```powershell
uv run --no-project --python 3.12 python scripts/setup_dependencies.py --build
uv run --locked python scripts/check_release_manifest.py
uv run --locked python scripts/release_acceptance.py --profile offline
```

驗收工具不會自動安裝依賴、不讀 Python .env、不啟用 DB/外部服務。對前端本機 .env 檔案會拒絕 build。七個檢查：清單、repo、原規格、pytest（只允許預期 10 個 PG skip）、Uvicorn HTTP、前端邏輯、正式編譯。每次寫出新的完整機器可讀摘要到 `test-results/release-offline-*.json`（忽略 Git）。未測項目記為 NOT_RUN，`release_ready:false` 是設計上的安全門檻。工具不保存 raw subprocess log；失敗時逐項執行對應指令自行排查，避免把含秘密的內容貼到團隊群組。

驗證收到的原始 ZIP，不需操作 DB：

```powershell
uv run --no-project --python 3.12 python scripts/check_release_manifest.py --zip "../FreshChef_AI_V1.3.5_Modern_Batch15.zip"
```

需在解壓根目錄執行，將上述 ZIP 路徑換成實際檔案位置。若修改原始碼，清單故意不再通過；不要手動改 hash 來掩蓋差異。日後團隊開發以 Git commit/tag/CI 追蹤，重新封裝時再由負責人產生新清單。

## 4. 實機 PostgreSQL 驗收（只有測試環境）

在原正式 DB 不同的 port、role、volume 執行獨立 `compose.test.yaml`。第一次使用設定私密測試密碼（範例如下；密碼保管於自己的安全位置）。不得將正式 DB 移到 5434 或使用正式角色。若已存在 test volume，使用該 volume 原測試密碼。

```powershell
$secure = Read-Host "輸入本次隔離測試資料庫密碼" -AsSecureString
$env:FRESHCHEF_TEST_PASSWORD = [System.Net.NetworkCredential]::new("", $secure).Password
Remove-Variable secure
docker compose -p freshchef-modern-test -f compose.test.yaml up -d --wait
uv run --locked python scripts/release_acceptance.py --profile postgres --confirm-isolated-test
docker compose -p freshchef-modern-test -f compose.test.yaml stop
Remove-Item Env:FRESHCHEF_TEST_PASSWORD
```

工具強制 127.0.0.1:5434 / freshchef_test role + DB / PostgreSQL 16 並查實際 identity，通過才能 migration、seed 及寫入合成測試資料。仍必須由操作者確認 port 真的是獨立 test 容器，且非正式資料。完成報告要求 pytest 全部通過、無 skip、至少十項 PG 測試通過。保留測試 volume，不執行 down -v。測試報告不能代替所有端點逐一驗收。

啟動完整正常或 demo stack 後可做唯讀 HTTP：

```powershell
uv run --locked python scripts/release_acceptance.py --profile live --base http://127.0.0.1:5173
```

若為 demo 改成 15174。僅 localhost，檢查健康、前後台 HTML、Swagger 契約、未授權及 404，不寫會員或 DB。真正 browser E2E 依 [Batch 12](BATCH12_E2E.md)，有合成 fixture 及真 PG（外部 AI/營養替身）兩 profile。

## 5. GitHub 準備（尚未上傳）

**ZIP ≠ GitHub push ≠ GitHub Actions 已成功。** 本批僅準備 source、CI、README、分支/PR 文件。由 repository 擁有者執行：

1. 決定既有 repo 的工作分支或新的私人 repo；不要覆蓋隊友未合併成果。
2. 在新解壓目錄確認不存在 .env、.local-data、instance、backups、test-results、node_modules、.venv 等實際資料，再 `git status`，逐檔確認預計 commit。
3. 既有 repo 請以分支／PR 整合而非重新 git init 後強推；新的空 repo 可執行：

```powershell
git init
git branch -M main
git add .
uv run --no-project --python 3.12 python scripts/check_repository.py --require-locks --require-git
git status
git diff --cached --stat
git commit -m "FreshChef V1.3.5 Modern Batch15 RC1"
```

上傳前，請組長確認 repository 目的地、成員及可見性，並依既有 GitHub 指引設定 remote；不在這份指令假定遠端網址或 push。Git 檢查是路徑與鎖檔規則，不是完整 secret scanner，仍需審查內容。禁止 commit 密碼、JWT、API key、資料庫備份或真實會員。CI 包含 repository/backend/frontend/docker-smoke/browser-e2e/backup-restore/demo-smoke 七 job 配置，推送 PR 後才可能運行。等所有發布門檻通過且負責人簽核，才能打候選 tag 或正式版本 tag；不要把 RC1 當已正式部署。V1.4.0 建立另行分支與版本/API/DB 變更計畫。
