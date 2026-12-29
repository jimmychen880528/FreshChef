# FreshChef AI V1.3.5 Modern — Batch 10｜單一 GitHub Repository、依賴鎖定及 CI

截至 2026-12-12（台灣）。以 Team Handover（Batch 09）為基線，沒有新增或改寫 60 項 API、29 張業務表、seed、Alembic baseline、前端程式、Postman 及應用程式。README 新增本批操作入口，原 12 份交接文件、原 9 份歷史規格與前批證據完整保存。**舊文件中「缺鎖檔、不能進行 tsc/Vite build、FastAPI 未能測試」屬當時狀態，依本文件更新；不把歷史測試紀錄改成新測試結果。**

## 1. 已實作及基線

|檔案／位置|用途|
|---|---|
|uv.lock|由 uv 0.13.13 真實解析，37 個套件條目（含專案）；附來源及發行檔 hash|
|frontend/package-lock.json|npm 真實解析，lockfileVersion 3、68 個 packages 條目（含根專案/跨平台 optional dependency）|
|.python-version、.nvmrc|一致的 Python 3.12、Node 22 主版本；Node 22.13+ 或相容較新版本|
|pyproject.toml|只新增 pytest 收集位置與 pythonpath，依賴範圍未改|
|scripts/setup_dependencies.py|鎖定既有兩份 lockfile 安裝、可選 build，缺鎖檔即停止，不重解/覆寫|
|scripts/check_repository.py|路徑、lock 基本一致性、公開 registry/hash、Git 追蹤/暫存路徑政策；非完整 secret scan|
|scripts/check_junit.py|CI 拒絕零測試、fail、error、skip 及少於 10 個 PG 成功測試|
|tests/test_repository_policy.py|11 個新測試：虛假鎖檔、manifest 漂移、Git 暫存私密、中文路徑、JUnit 檢查|
|.github/workflows/ci.yml|三 job：repository-policy、backend、frontend；鎖定安裝、隔離 PG、正式 build|
|.github/PULL_REQUEST_TEMPLATE.md、ISSUE_TEMPLATE/|團隊工作回報／PR 驗收範本|
|.gitignore/.gitattributes|忽略環境、IDE、私有資料；跨平台來源 LF，舊契約/SQL 原始位元不變|
|scripts/acceptance.ps1|用鎖定依賴跑非 DB 驗收（PG 明確 skip），正式 PG 另跑|

所有鎖檔由正式工具產生，而非手寫。本次 uv 第一次請求 timeout，重試成功；npm 第一次生成成功。依賴版本範圍仍由原 pyproject/package.json 管理，實際選定版本見鎖檔。工具版本：Python 3.12.16、uv 0.13.13、Node 24.24.0/npm 11.21.3（此次實測）、Git 2.56.1。CI 設定 Python 3.12 / Node 22 / uv 0.13.13；CI 版本與實際 Windows 需測試。uv=0.13.13 的正式 release 已核對。

## 2. Windows VS Code 安裝／從 Batch 09 升級
### 已有 Modern DB 的同一位使用者
1. 停止舊 Uvicorn/Vite（Ctrl+C）；Docker Desktop 及原 PostgreSQL volume 保留。
2. 新 ZIP 解壓到新資料夾，VS Code 開啟 FreshChef_AI_V1.3.5_Modern 根目錄。
3. 複製你自己舊 Modern 的 .env（勿分享其他人），保留 instance/avatars 或原 AVATAR_DIRECTORY。**不可覆寫現有密碼與 JWT，不下 docker compose down -v。**
4. 先確認終端機有 uv、Node/npm.cmd、Git，且 Docker Desktop Engine ready：
```powershell
uv --version
node -v
npm.cmd -v
git --version
docker compose ps
uv run --no-project --python 3.12 python scripts/check_repository.py --require-locks
uv run --no-project --python 3.12 python scripts/setup_dependencies.py --build
docker compose up -d
docker compose ps
uv run --locked alembic upgrade head
uv run --locked python scripts/check_db.py
uv run --locked uvicorn backend.main:app --host 127.0.0.1 --port 8000
```
先確認 Docker healthy 才執行 migration。舊資料庫不再 seed 或 create_admin；不直接套舊 MySQL 的 env。

第二個 PowerShell：
```powershell
cd frontend
npm.cmd run dev
```
前台 http://127.0.0.1:5173/ ，後台 http://127.0.0.1:5173/admin.html ，Swagger http://127.0.0.1:8000/docs 。既有會員／管理者照原帳密登入。

### 新組員無 DB
先準備 Docker Desktop、uv、Node.js 22.13+、Git。
```powershell
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
uv python install 3.12
uv run --no-project --python 3.12 python -c "import secrets; print(secrets.token_hex(32))"
```
在 .env 填自己強 PostgreSQL 密碼及上面生成 JWT；保留 5433，AI 預設停用、SMTP 留空。只在**全新 DB** 執行：
```powershell
uv run --no-project --python 3.12 python scripts/setup_dependencies.py --build
docker compose up -d
docker compose ps
uv run --locked alembic upgrade head
uv run --locked python scripts/seed.py
uv run --locked python scripts/check_db.py
uv run --locked python scripts/create_admin.py
uv run --locked uvicorn backend.main:app --host 127.0.0.1 --port 8000
```
等 healthy 再 migration。create_admin 密碼至少 12 字元且不顯示；不是 demo/demo。另開終端跑 frontend 的 npm.cmd run dev。詳細疑難排解沿用交接 03，**依賴安裝改用本批鎖定指令**。PowerShell 阻擋 npm.ps1 時使用 npm.cmd，不需變更全域執行原則。

## 3. 依賴維護規則
組員正常開發用 uv sync --locked、uv run --locked、npm ci，不執行 uv lock --upgrade 或 npm update。npm ci 會重建 node_modules，不改 package-lock.json。uv lock --check 比對 manifest，--locked 不自動改 uv.lock。安裝失敗先核對網路、工具及鎖檔，勿刪除鎖檔或用 --force；依賴更新由整合負責人另外建 branch，紀錄影響版本、執行全套測試後同時提交 manifest 與真正的 lockfile。

本 repo 使用官方 PyPI 及 npm registry，前置檢查不接受含私有 URL、帳密或本機 file: 的鎖檔來源。若團隊未來需私有 registry，先建立安全政策與測試再修改。GitHub Actions 工具版本固定 uv 0.13.13、其他工具為指定主版本，Action 引用為既有穩定主版本標籤；未做到 action SHA / Docker image digest / OS image 完全固定，並非位元級建置承諾。未執行完整 CVE 或 SBOM 稽核。

## 4. 單一 Repository（七人組員適用）
組長先確認正式團隊 remote。已有團隊 repo：clone 到新資料夾、git switch -c chore/batch10-integration，再以檔案差異整合本包（不覆蓋組員提交或 .git）。空 repo 才可：
```powershell
git init -b main
git add .
git status --short
git diff --cached --stat
uv run --no-project --python 3.12 python scripts/check_repository.py --require-locks --require-git
git commit -m "chore: integrate FreshChef Modern Batch 10"
```
首次 commit 前確認 Git 自己的 user.name/email。核對 staged 檔案內容，確定無 .env/真實資料/憑證，才由組長設定真實 origin，取得權限後 push。未在此交付中建立或推送遠端 repo。
組員 clone，git switch -c feature/任務名；小修改、commit、push 自己 branch，PR 指定 review，CI 的 repository-policy/backend/frontend 綠燈後 merge。組長建議設 main 分支保護、Required status checks，但實際平台可用權限/設定未驗；禁止 force push。原 12 份交接文件 11 分工和任務仍適用。

## 5. CI 與驗收
CI workflow：push / pull_request / workflow_dispatch；最小 contents:read，checkout 不保留憑證，concurrency 取消同 ref 舊 run。沒有部署、外部 AI/SMTP 或 production secret。
- repository-policy：檢查 lock / git 追蹤名單與 11 項政策測試。
- backend：固定 uv 安裝、uv lock --check/uv sync --locked、靜態核對、隔離 PG16（127.0.0.1:5434/freshchef_test）、Alembic、seed 兩次、check_db、全部 pytest，JUnit 檢查至少 10 個 PG 測試成功且無 skip/error/fail，確認 lock 沒變。
- frontend：Node 22，Node 純邏輯、npm ci、tsc/Vite build，確認 lock 沒變。
- 三 jobs 皆需真實成功才採認；目前 workflow 語法及本機等價部分已檢查，未在 GitHub 實跑。

只做本機無 DB 的驗收（安裝、build 完後）：
```powershell
uv run --locked python scripts/check_structure.py
uv run --locked python scripts/check_frontend.py
$env:FRESHCHEF_PG_TEST = "0"
uv run --locked pytest -q -rs
```
已有 PostgreSQL 容器仍不使用開發 DB 跑 PG 測試。隔離 5434 按 docs/archive/migration-history/MIGRATION_PLAN.md 或交接 08（命令改 uv run --locked）；最後可用 uv run --locked pytest -q -rs --junitxml=test-results/pytest.xml 及 python scripts/check_junit.py test-results/pytest.xml --require-pg 10。此命令會故意拒絕任何 skip；測試 DB 需自己專用，不平行、不刪舊資料庫。不要提交 test-results。

## 6. Batch 10 驗收紀錄
|檢查|結果|
|---|---|
|正式 uv.lock 及 npm package-lock.json|兩份成功生成與實際 locked install，uv 37 條/npm 68 條|
|鎖定安裝腳本|實際執行 PASS（含 npm ci、tsc/Vite build）|
|第一次 pytest|23 個模組收集錯誤：根目錄不在 import path；修正 pyproject pytest 設定後通過|
|最終 pytest（含 FastAPI TestClient、前批規則及 11 個新政策測試）|162 passed、10 skipped（全為隔離 PostgreSQL）、179 subtests passed，1 deprecation warning|
|完整 PostgreSQL 門檻|用上述結果實測正確拒絕（exit 1，10 skipped，pg_passed=0）|
|原契約/結構|5/5 PASS，60/60 路由及 Postman、29 個表及欄位等靜態一致|
|前端純邏輯|28/28 PASS|
|正式 TypeScript/Vite|npm ci + tsc --noEmit + Vite 6.4.6 build，前台及後台雙入口成功|
|本機 Git 暫存與 clone|見 batch10_evidence/14_git_roundtrip.txt|
|Windows 原機、GitHub CI/PG CRUD、真正瀏覽器 E2E、部署、真實 AI/SMTP/官方資料|未驗；此處沒有 Docker 或 PG server；也未接觸真實使用者資料|

警告：目前 FastAPI TestClient 的 Starlette 對 httpx 有 deprecation warning；本次測試通過，下一次依賴更新時另測，不為消除 warning 擅自更改應用契約。npm 安裝產生 esbuild postinstall policy 提示，但正式建置成功；未修改全域脚本配置。成功結果不是正式 PostgreSQL API 實機全部通過。原 YAML 的 062/063 Admin 標註差異、UI-022、OCR DB 擴充仍保留原決定。

原始測試輸出在 docs/archive/evidence/batch10/。前批 docs/archive/handover-2026-12-12/evidence 的 SHA256SUMS 是舊版本快照，不可用來判定本版 README、CI、安裝設定是否正確；本批另附實際檔案 manifest。

## 7. 官方行為參考（2026-12-12 查核）
- uv GitHub Actions：https://docs.astral.sh/uv/guides/integration/github/
- uv lock/sync：https://docs.astral.sh/uv/concepts/projects/sync/
- npm ci：https://docs.npmjs.com/cli/commands/npm-ci/
- GitHub Actions workflow syntax：https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax
- uv release：https://github.com/astral-sh/uv/releases/tag/0.13.13

下一批建議 Batch 11：在保持契約下加入全服務 Docker 部署（API、前端靜態／proxy、持久化與健康檢查），並以實際 Docker 環境驗收。
