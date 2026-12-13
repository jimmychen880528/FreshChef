# Batch 08｜整合與交付準備（第一輪）

保留 Batch 07 的 60 支契約、29 張業務表、seed、Alembic；拍照辨識擴充留待 V1.3.6。

## 本次變更
- FastAPI 回應加入 nosniff、DENY、no-referrer；API 和媒體回應禁止快取，未改 JSON 契約。
- 新增 HTTP 安全標頭兩項測試、Windows 非破壞性驗收入口 scripts/acceptance.ps1。
- .gitignore 增加私鑰及測試覆蓋率檔案。原 CI 保留。

## 本次實測
- 靜態契約、schema、seed、Postman：5/5 PASS。
- Python schema/rules 72 項及安全標頭 2 項：74 PASS。
- Node 前端純邏輯：28 PASS。
- Python compileall：PASS。
- 完整 pytest 收集失敗：環境缺 Werkzeug（亦缺 Psycopg）。
- TypeScript 完整檢查未通過環境前置：缺 node 與 vite/client 型別；未執行 Vite build。
- 無 PostgreSQL/Docker 執行環境，未執行 DB 交易、瀏覽器或 CI；不可視為正式驗收。

## Windows 驗收
保留原 .env、instance 與 PostgreSQL volume；不要重新 seed 開發 DB。從專案根目錄執行 `powershell -ExecutionPolicy Bypass -File scripts/acceptance.ps1`（只對此程序生效）。腳本停在第一個失敗步驟；預設不啟用 DB 寫入測試。依 MIGRATION_PLAN.md 建立獨立測試 DB，再執行完整 pytest。依 README 啟動前後端並逐頁驗收。

## 正式交付前關卡
1. 安裝依賴、產生並提交 uv.lock 與 package-lock.json；完整 pytest 和 Vite build 成功。
2. 獨立 PostgreSQL 驗收、會員隔離、報價交易回滾、料理重送、備份還原。
3. 瀏覽器前後台流程、手機版、Swagger/Postman 實測。
4. 確認 AI/SMTP、營養官方資料與報價來源；展示報價不能當即時價格。
5. 正式 HTTPS、反向代理、上傳請求大小限制、速率限制、密鑰輪替、依賴漏洞掃描；目前非正式安全認證。
6. UI-022 無契約，拍照辨識擴充保留；不新增表或 API。
