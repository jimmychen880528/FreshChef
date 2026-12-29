# Batch 13｜本地交付驗收紀錄

基線：FreshChef_AI_V1.3.5_Modern_Batch12.zip  
SHA-256：1f7f1b6ab59a0ac3f599b2107851705dabe9b88845a3bb2047da38fea0a7c065

## 已實際執行（開發／單元及靜態檢查）

- pytest -q -rs：**210 passed、10 skipped、179 subtests passed**（比 Batch 12 新增 28 個通過的測試，1 個既有 Starlette/TestClient 相依棄用警告）。
- scripts/check_structure.py：**5/5 PASS**，含原 YAML/schema/seed SHA256、29 表對應、60 路由 operationId、HTML TS 入口、60 Postman。
- scripts/check_frontend.py：**28/28 PASS**。
- npm run build：TypeScript tsc --noEmit、Vite v6.4.6 正式打包 PASS。使用之前已安裝的鎖版依賴，不宣稱本批重新從 registry 安裝成功。
- scripts/check_repository.py --require-locks：PASS（ZIP 未初始化 git，正常）。
- CI YAML 可解析，包含原五個 job、新增 backup-restore；並未執行 GitHub Actions。
- 新的 backup_restore.py 編譯、CLI help 成功。
- 本地使用既有 Python 3.12 環境及 Node 24.24.0 / npm 11.21.3；無使用者 .env、真實資料庫及憑證。

## 未驗證（不可當作通過）

- Docker Desktop、真實 PostgreSQL 16 pg_dump、pg_restore、隔離容器與 session 撤銷 SQL 實際執行：當前環境無 Docker/PG CLI；CI job 已提供待運行。
- 10 項既有 PostgreSQL integration tests 按原規則跳過，15 個 Chromium E2E 未重跑；Nginx CSP 只有配置檢查，未在真正 Nginx/Chromium 測試。
- 本地備份測試採合成 PGDMP 檔與 FakeDB/模擬 Docker 回覆，只反映檔案流程及目標防護；不是 DB 還原證明。
- 真實外部 SMTP、LLM、價格資料、正式資安掃描、遠端部署、備份加密及實際災難復原切換尚待驗。
- 原使用者資料與 volume 沒有被操作，未推送 GitHub。

參閱 docs/operations/security-backup.md。舊批次證據和十二份交接文件保留原始內容，視為歷史基線，最新狀態以本批紀錄為準。
