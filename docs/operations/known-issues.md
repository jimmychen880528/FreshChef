# 10｜已知問題與安全風險
截至 2026-12-12，此為交付候選版。P0/P1/P2 是建議維護級別，非原 API 優先級。「待驗」不代表已證實漏洞；未改應用程式與契約。

|ID／優先|已知問題／可能影響|風險處置與驗收|
|---|---|---|
|K01 P0|確認無 uv.lock、frontend/package-lock.json；離線安裝阻塞|有網路的組員安裝、生成真實 lockfiles、CI 切 locked/npm ci 並驗收|
|K02 P0|最新 PG/FastAPI/E2E 未執行，可能有遷移與編譯錯誤|08 隔離測試；失敗建 issue，不宣告上線|
|K03 P0|API-062/063 原 YAML BearerAuth，runtime Admin，Swagger 語意不一致|維持管理者權限和 Postman admin_token；測管理者 200／會員 403／未登入 401；批准後修正文件或展示層，保留原始 YAML|
|K04 P0|DB 初始化帳號權力高；未完成全服務 Docker、HTTPS、安全反代|loopback 開發；正式分 app/migration 角色，HTTPS、限流、持久化、備份還原|
|K05 P0 正式部署前|登入 limiter 單程序記憶體；sessionStorage 在同源 XSS 可讀|已有 JWT+DB session、角色隔離/標頭；評估共享限流、CSP、動態 HTML/URL、依賴掃描、反代信任|
|K06 P1|頭像公開 URL；舊檔可能未清理；upload 由框架先解析 multipart|檔名隨機、重編碼/上限；反代限制 body，評估可見性/保留期限、孤兒檔|
|K07 P1|AI 可能 503、幻覺/漏辨過敏；socket timeout 非整體硬期限|默認停用、候選人工確認；服務及資料授權、抽樣驗收，不宣稱準確率|
|K08 P1|無實際官方營養 CSV、verified 真實資料、SMTP 實寄|已有 inspect/dry-run、來源、TLS；取得授權、隔離驗證、缺值 null、demo 不當實價|
|K09 P1|多管理員 demo 全量替換即使表鎖仍最後成功提交生效|草稿預檢、REPLACE、單人維護、備份；若要 ETag/revision 另定契約|
|K10 P1|刷新推薦列表/週映射不保留；原契約無列表/日期|保留 DB ID 及快照，另定需求|
|K11 P1|舊 MySQL collation、日期、identity/JSON、帳密、媒體遷移未做|授權後備份、轉換、逐表比對及回復|
|K12 P2|UI-022 無契約；OCR 無原圖、失敗及修正專表|暫緩；V1.3.6 另案確認保存/刪除與權限|
|K13 P2|通知只在查詢生成；缺效期來源不估；七晚餐固定候選|屬契約範圍，不宣稱推播/真實期限/LLM 自由規劃|
|K14 P1|ORM 28/29、autogenerate 可能誤判實體表|使用 PG16，不用 SQLite 替代，不自動 drop；手寫 migration 和 constraint 測試|
|K15 P1|範例/CI 密碼僅測試；舊畫面可能顯示過憑證|ZIP 不含 .env 真實 token/會員資料；曾曝光的真實密碼應私下更新（DB 變更先備份及授權）|

## 交付安全核查
- 原 gitignore 排除私密設定、虛擬環境、node_modules、dist、instance、backups、test-results、dump、zip、pem/key；保留 .env.example。AI key、JWT、SMTP secret 欄位為空。
- Postman 帳密/token 變數皆空。seed 合成價格，CI local_ci_test_password_only 只用於臨時 DB，不可複用。
- 本包未含用戶本機 .env、DB dump、真實照片、帳密或套件產物。舊規格內歷史範例不代表真實帳戶。
- 本次為交付稽核（檔案、設定、測試與缺陷記錄），**非完整滲透測試、SBOM、CVE 掃描或合規審查**。
