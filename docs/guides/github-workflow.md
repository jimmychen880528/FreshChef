# 11｜GitHub 協作及交付流程
單一 repository 放 backend/frontend/database/alembic/docs/tests。組員各自 DB/帳號，只推原始碼、規格與 lockfile，不互傳 .env。**未建立、修改或推送 GitHub repo**；以下由已取得 repo 權限的組長操作。

## A. 組長首次建立基線（只做一次）
若已有共同 repo，先 clone、建 handover branch、逐檔比對整合、保留歷史；不可 force push 或覆蓋組員提交。若全新空 repo，開解壓後的根目錄：
```powershell
git init -b main
git status --short
git add .
git diff --cached --stat
git diff --cached --name-only
git commit -m "chore: hand over FreshChef V1.3.5 Modern Batch09"
```
配置自己的 Git name/email。確認 staged 無 .env、instance、dump、金鑰、node_modules、.venv、個資後，由組長設定已建立的私人/團隊 repo 為 origin 並確認權限後 push。不猜測 URL、不公開分享；不提交 ZIP 本體。

## B. 生成可重現依賴
目前 manifest 僅版本範圍，缺 lockfile。有網路的組員安裝與驗收：
```powershell
uv lock
uv sync --locked --python 3.12
cd frontend
npm.cmd install
npm.cmd run build
cd ..
git status --short
git add uv.lock frontend/package-lock.json
git diff --cached --stat
```
跑完 08 後才 commit 鎖檔；後續 CI 改 uv sync --locked、npm ci 並實測，禁止製造假鎖檔。現有 .github/workflows/ci.yml 配 PostgreSQL service、seed 兩次、pytest 與 Vite build，使用 uv sync、npm install；尚未在 GitHub 執行。

## C. 組員日常流程
依組長提供的 repo URL clone、開根目錄；03 個人安裝，08 基線檢查。
```powershell
git switch main
git pull --ff-only
git switch -c feature/inventory-check
# 編輯與對應測試
git status --short
git diff
git add backend/inventory/interface/router.py tests/test_pg_inventory.py
git commit -m "test: verify inventory workflow"
git push -u origin HEAD
```
git add 為示範，依實際修改選檔。由組員開 PR、另一人 review、CI 綠燈才 merge。repo 支援時設分支保護，不直接推 main/force push。

## D. PR 必附
問題 ID、變更目的、原 API 編號與相關 UI/DB、測試結果/skip、migration 風險及回退、資料來源/授權（無 secret）、人工測試截圖（脫敏）。需求變更由組長批准，不視本交接為修改舊契約的授權。

## E. 建議團隊分工
|角色|主要目錄|共同檢核|
|---|---|---|
|整合/DevOps|根目錄、CI、scripts/docs|lockfile、驗收、安全|
|DB|database、alembic、models.py|FK、交易、備份|
|API|backend、tests、postman|YAML、權限、狀態碼/schema|
|前端|frontend|API body、RWD、XSS、loading/error|
|AI/資料|ai_provider、recognition、recipes、nutrition、報價 CLI|授權、費用、隱私、來源|
|QA|tests、docs/archive/handover-2026-12-12|隔離 DB、E2E、CI、issue|

由組長自行指定，不假設人數；每個 issue 一位負責人＋另一位驗收，組員不共用管理者或開發 DB。
