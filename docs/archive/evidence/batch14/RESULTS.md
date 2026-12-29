# Batch 14｜本地驗收結果（2026-12-13，Asia/Taipei）

基線：FreshChef_AI_V1.3.5_Modern_Batch13.zip  
SHA-256：bc72989365fe4b27a4d70d23f9a1a734bea6ad8e5b64d066dee615258e8f67a8

## 已執行

- pytest -q -rs：**229 passed、10 skipped、179 subtests passed、1 warning**。比 Batch 13 增加 19 個監控測試。既有警告為 Starlette/TestClient 的 httpx 相依棄用提示。
- 本批新增 E2E-13 監控操作及 fixture 自我驗收後，複測 test_e2e_support.py 與 test_repository_policy.py：**22 passed**（包含在原測試集合，非另加至 229）。
- scripts/check_observability_runtime.py：**PASS**，真實本機 Uvicorn + HTTP；強制禁止 DB 連線及外部服務，驗證 liveness 200、readiness 503、未知路由 404、無效註冊 400、未授權 401、伺服器關聯 ID及 JSON log；合成敏感字串未出現在完整子程序 stdout/stderr。這不是 Nginx、PostgreSQL 或外部服務整合驗收。
- scripts/check_structure.py：**5/5 PASS**，原 YAML/schema/seed SHA256、29 表、60/60 路由與 operationId、TS 入口、60 Postman。
- scripts/check_frontend.py：**29/29 PASS**（新增 request id 格式檢查）。
- npm run build：**PASS**，TypeScript tsc --noEmit 及 Vite v6.4.6 正式編譯；使用先前已安裝的鎖定依賴，並非重新下載。
- scripts/check_repository.py --require-locks：PASS，ZIP 沒初始化 Git repo（正常）。
- CI/Compose YAML 解析、E2E 與 runtime smoke Python 語法檢查：PASS。

## 邊界

- 10 個實際 PostgreSQL integration tests 未執行（無 Docker/PG）。其中原身分整合測試已增加真實管理者/會員/撤銷 session 與 readiness 測試，待 CI 執行。
- 15 個 Browser E2E 本批未實際執行；本機僅有 Chromium wrapper，無實際瀏覽器執行檔。E2E-13 已追加運行監控頁、手動刷新與角色隔離。
- Docker/Nginx 真實代理、CI hosted runner、日誌輪替、SMTP/LLM 外部服務及正式安全稽核待驗；本批未取得、讀取或修改使用者真實 DB 或 .env，未推送 GitHub。
- 監控統計限單程序、程序重啟歸零；不等同集中監控或歷史 SLA。Nginx crit runtime、DB 原廠、migration 及外部基礎設施日誌不保證內容皆遮蔽。
- 原 60 業務 API YAML、DB schema、seed、Alembic migration、Postman、依賴鎖檔及 12 份交接文件均保留原始位元組。舊版證據作為歷史紀錄，本批以此檔及 BATCH14_OBSERVABILITY.md 為準。
