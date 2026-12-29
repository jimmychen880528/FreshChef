# Batch 15 RC1｜本地交付驗收證據（2026-12-13，Asia/Taipei）

基線：FreshChef_AI_V1.3.5_Modern_Batch14.zip  
SHA-256：c2a7f594bd5cd73d983145cc30ed5bf70c5ac1f05b4a7c8ea798238a6551ed03

## 1. 本地實際執行結果

`scripts/release_acceptance.py --profile offline` 七項檢查均通過。第一次封裝前的實際機器可讀報告見 offline_candidate_prepack.json（該報告清單摘要指向第一次來源，最終交付重新生成並檢查清單，避免把報告本身的雜湊無限遞迴）。

| 檢查 | 結果 |
|---|---|
| Manifest | PASS，逐檔 SHA256 校驗 |
| Repository / lock | PASS，未初始化 Git（正常） |
| 原契約與 DB 結構 | 5/5 PASS（原 YAML/schema/seed、29 表、60 路由、前端入口、60 Postman；靜態） |
| pytest + JUnit | 260 passed、10 skipped、0 failures/errors；JUnit 共 270 testcase，十個 PG 全部跳過；新增 31 個 release 工具測試 |
| 真實本機 Uvicorn + HTTP / JSON log | PASS，合成資料，強制禁止 DB 及外部服務 |
| 前端純邏輯 | 29/29 PASS |
| tsc --noEmit + Vite production build | PASS |
| CI/Compose YAML 靜態解析 | PASS（7 jobs；demo 隔離配置單元測試） |
| 最終 ZIP | 使用清單驗證來源集合與 SHA256；非簽章 |

使用既有 Python 3.12 環境及安裝的鎖定依賴，Node 24.24.0/npm 11.21.3。沒有重新從 registry 下載全部依賴，沒有以實機測試結果取代未測內容。

## 2. 未執行／未宣稱通過

- PostgreSQL 16 真實十個整合測試：NOT_RUN。此執行環境無 Docker/PG CLI；獨立測試 profile 已提供。
- Docker full / demo stack、Nginx、頭像 named volume 權限、真實備份/還原：NOT_RUN；CI job 與本機指令已提供。
- 真實 Chromium 的 fixture / postgres E2E：NOT_RUN。現環境有啟動 wrapper，但實際 browser 二進位未提供。
- 外部 AI、SMTP、官方營養資料匯入、可信正式報價、正式資安稽核：NOT_RUN。
- 七位組員的實際 60 API 驗收、GitHub Actions、組長審查及發布簽核：NOT_RUN。沒有 push 或部署，未取得或操作使用者真實 DB、.env 或帳號資料。

本批範圍為 V1.3.5 收尾候選，不代表正式上線可用。原業務 API、29 表 schema、seed、Alembic migration、兩份鎖檔、十二份交接文件及 Postman 原始內容不改。新增的是交付/驗收、獨立 demo 配置及版本顯示。發布條件依 BATCH15_RELEASE_GATES.md。
