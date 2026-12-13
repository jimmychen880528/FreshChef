# 技術遷移說明、風險與後續路線

## 1. 遷移批次（按 API_MIGRATION_STATUS.md 逐支跟進）
1. 基礎 29 張 PostgreSQL 表、Alembic 0001、TypeScript/Vite、13 支會員/管理者身分 API。
2. 首頁、庫存、食材主檔與效期查詢、會員廚具、後台分類及廚具主檔（34/60）。
3. 家庭、通知（43/60）。
4. AI 料理推薦、辨識及料理流程（48/60）。
5. 採買、比價（54/60）。
6. 營養、七天晚餐預算（58/60）。
7. 展示報價、管理後台整合（60/60）。
8. 全面 E2E、安全加固、資料移轉、部署。UI-022 無契約仍暫緩。

批次是實作順序，不代表 API 需求、優先級或編號改變。採買/料理的依賴在各批匯合時驗收。原始 60 操作依 YAML 保留，使用 /openapi.yaml 查看全部。

## 2. PostgreSQL 與 MySQL 差異
- MySQL AUTO_INCREMENT 改 PostgreSQL BIGINT IDENTITY；原 UNSIGNED 限制改 CHECK。BIGINT PostgreSQL 是有號，最高 2^63-1；移轉舊數值前檢查上限（不可截斷）。
- DATETIME 改 TIMESTAMPTZ，應按 UTC 導入；updated_at 以 trigger 取代 ON UPDATE（任何 UPDATE 都觸發，與 MySQL no-op 更新行為可能不同）。
- ENUM 改 VARCHAR + CHECK，JSON 改 JSONB；七天及 purchases 陣列判斷先檢查 JSON 類型再檢查長度；數值用 NUMERIC。
- 原實體 INT、布林、索引、表與欄位名稱對照，顯式 FK / 複合唯一鍵保留。citext 用於 email、username、分類／廚具名稱，以維持不分大小寫的唯一性；其餘文字及重音、排序規則與 MySQL 0900_ai_ci 不完全相同。必須實測搜尋、排序與衝突，不能視為完全等價。
- PostgreSQL Alembic 另有版本表；此 0001 migration 不提供刪表 downgrade；僅在備份或獨立空 DB 驗證。未完成全部 ORM mappings 前，使用明確手寫 revision，不可 autogenerate（可能誤判尚未映射的資料表）。
- Docker 開發資料庫使用初始化帳號；正式環境應區分 migration DDL 角色與應用最小權限角色。尚未正式部署。

## 3. 既有資料遷移（尚未執行）
保留舊 MySQL 容器、volume 及 Flask ZIP。先備份 SQL 結構＋資料與 instance/avatars；在隔離 PostgreSQL 驗證全新安裝。若要移轉實際會員、庫存、採買與歷史，需有來源備份及授權；制定依 FK 順序匯出/匯入、檢查 collation 衝突、JSON/日期、保留 ID、校正 identity sequence、逐表筆數＋抽樣一致性，以及重新驗證業務規則（不可將真實資料放在 repo）。Werkzeug hash 技術保留以利未來相容，但現階段未證實原帳密實際搬移；舊 JWT/重設憑證不搬移，須重新登入。原頭像 URL 及路徑須另訂媒體遷移。不要直接將舊 .env 或 volume 套到 PostgreSQL。

## 4. 獨立 PostgreSQL 驗收（Windows PowerShell）
先完成 README 正式開發 DB 啟動。另開 PowerShell，在新專案根目錄建立測試用密碼、只使用 5434/freshchef_test：
 
```powershell
$env:FRESHCHEF_TEST_PASSWORD = Read-Host "設定測試專用密碼（不要與開發 DB 相同）"
docker compose -f compose.test.yaml up -d
docker compose -f compose.test.yaml ps
$env:POSTGRES_HOST = "127.0.0.1"
$env:POSTGRES_PORT = "5434"
$env:POSTGRES_DB = "freshchef_test"
$env:POSTGRES_USER = "freshchef_test"
$env:POSTGRES_PASSWORD = $env:FRESHCHEF_TEST_PASSWORD
$env:FRESHCHEF_PG_TEST = "1"
uv run alembic upgrade head
uv run python scripts/seed.py
uv run python scripts/check_db.py
uv run pytest -q
docker compose -f compose.test.yaml stop
```

只允許此指定 host/port/DB/帳號才啟用寫入 workflow。測試建立隨機帳號，結束後清理自己的資料；Batch 07 會暫時整批替換測試 DB 的 demo 並於 finally 還原原列（序號不回捲），不得平行執行測試或同時操作此 DB。不要用開發或正式 DB 執行資料寫入驗收。關閉此 PowerShell，以免環境變數留在開發環境。不能刪除舊 volume。如果以前已建立 test 容器，沿用當初測試專用密碼，初始化環境變數不會修改既存 DB 密碼。
 
## 5. Batch 02 驗收結果及限制（2026-12-12）
- 使用者 Windows 畫面已確認 Batch 01：PostgreSQL 16.16、5433 對 5432、Alembic 初始化、seed、29 業務表 + 版本表；前後台可開啟。**這不代表全部 API 已通過。**
- 本批靜態檢查 4/4 PASS：原三份參考檔 SHA256、29 表對照、34/60 路由/operationId 對照、TS 入口；與 Batch 01 的 compose、PG schema、seed、migration、.env.example 位元相同。
- Pydantic + 效期規則 unittest 17/17 PASS；新增的輸入驗證、PATCH、效期邊界、主檔與布林值測試。
- Python compileall、全部 TS 檔 Node 語法檢查 PASS；Node 前端純邏輯 6/6 PASS（測試用 mock fetch，不是實際 UI 或 DB）。
- 交付執行環境缺 SQLAlchemy、Psycopg、Alembic、PostgreSQL、TypeScript、Vite 和瀏覽器執行檔，且 uv/npm 離線快取不足。**未執行真正 PostgreSQL CRUD、FastAPI TestClient、tsc 完整型別檢查、Vite build、瀏覽器端到端；**已附獨立 DB 測試、CI 及手動驗收步驟。CI 未在 GitHub 執行。
- 原版整合 ZIP 日系 HTML 版型、CSS、色彩和貓咪來源保留；已遷移頁面用 TypeScript 重新接線，其餘只顯示待遷移，不呼叫未完成 API。與原版逐像素比較、RWD 瀏覽器實測待驗。
- 效期估算無核准來源時符合契約回 null，不猜日期。品種字典依實際 DB 內容，可為空。原契約食材庫存只有 remaining/depleted，暫不增加數量欄位。
- SMTP、AI、營養資料、採買、比價、週晚餐、通知和正式部署仍待驗／遷移。資料移轉尚未執行。
- 搜尋大小寫使用 lower/strpos；PostgreSQL 與 MySQL 文字重音及排序規則可能不同。原 YAML 保留不變。


## 6. Batch 03 驗收結果及限制（2026-12-12）
- 新增 API-026～029、034～035、042～044；累計 43/60。家庭成員、用餐人數、飲食限制、效期通知中心及首頁人數接線。原版暫緩的 API-043、044 一併移植，但原 YAML 的優先級與狀態逐位元保留。
- PostgreSQL schema、seed、compose、Alembic revision 0001 及原 MySQL 參考檔不變，只增加 ORM 映射與應用邏輯；不必重建資料庫或重複 seed。
- 靜態 5/5 PASS（增加 Postman 43 項核對）；Pydantic/日期規則 26/26 PASS；前端純邏輯 10/10 PASS（mock fetch、非瀏覽器）；Python 與 TS 語法檢查。
- 新增獨立 PG 工作流 tests/test_pg_household.py。交付環境仍缺 SQLAlchemy、Psycopg、Alembic、PostgreSQL、TypeScript/Vite 工具鏈及下載快取；FastAPI 真實路由與 CRUD、Postman 實際執行、完整 tsc/Vite build、瀏覽器及 PostgreSQL CI 皆未實機驗證，勿視為正式驗收。
- 通知讀取時依台灣日期生成，同食材同類型同效期不重複新增、已讀狀態保留；歷史通知留在資料庫，畫面只顯示當前符合範圍的通知，不提供背景推播。
- 已保存家庭限制資料，下一批才與 AI 料理推薦、食材辨識、料理流程整合；不宣稱 AI 安全過濾已實作。舊 MySQL 實際資料尚未遷移。


## 7. Batch 04 驗收結果及限制（2026-12-12）
- 新增 API-021、036～039，累計 48/60；UI-005 圖片候選、UI-008～011 料理流程、UI-021 日記。復用原版 AI provider 介面、提示及過敏匹配規則，採 Pydantic 候選、SQLAlchemy ORM 與 PostgreSQL 交易；未變更原 29 表、Alembic migration、原始 YAML 或 seed。.env.example 只增加可選 AI 欄位。
- 模型請求在 DB 交易外執行，回傳後重新檢查會員憑證、選定食材、廚具與家庭限制。文字和圖片模型不啟用則回 503，不使用展示假資料。結果驗證會重新計算庫存可用性，過敏比對僅字串及有限別名，仍需人工核對。未知效期不納入可用庫存；未指定成員使用全部，而料理完成再檢查全部家庭過敏（沿用原版行為）。
- 完成交易先確認全部資料；以使用者＋request_id 唯一鍵及標準化 hash 防止同內容重送，依原契約保留「有剩餘／已用完」，不增加扣數量欄位。前端保留待確認請求，重送同 UUID，只在確認已成功或明確失敗時解除。
- 靜態 5/5 PASS、Python/Pydantic 規則 43/43 PASS、Node 前端純邏輯 14/14 PASS，Python 及 TS 語法 PASS；獨立 PostgreSQL + FastAPI 測試 workflow 已附，AI 使用測試替身、無對外呼叫。當前環境缺完整 PostgreSQL、SQLAlchemy/Psycopg/Alembic、TypeScript/Vite 編譯器及下載快取（uv/npm 離線安裝失敗），實際 PG、FastAPI TestClient、Postman、Vite build、RWD/瀏覽器及外部 AI 皆尚未驗證。
- 日記只回 Recipe，不增完成時間及歷史 ID；未完成推薦結果保存在 DB，可由已知食譜 ID 查詢，當次瀏覽器列表在重新整理後不保留（契約無推薦列表 API）。AI 料理圖片及缺料轉採買未串接。實際 MySQL 遷移及正式部署未執行。

## 8. Batch 05 驗收結果及限制（2026-12-12）
- 新增 API-030～033、040～041，累計 54/60；UI-012～014 及 UI-010 缺料轉採買。原 API 方法、路徑、編號、operationId、資料欄位均保留。
- 採買以會員交易序列化：本人隔離、非本人 404、PATCH 差異、精度限制、手動新增獨立、缺料整批驗證與最大值合併。勾選及刪除不動庫存。
- 比價公開唯讀，保留 PriceOffer 十欄。只依完全同名同單位、TWD、完整包裝估價，展示與有來源報價分列；不抓取零售商、不保證現價與現貨、不同產品/單位不硬比。
- 靜態 5/5 PASS（原三份參考檔、29 表、54 路由、TS 入口、54 Postman）；Python 純規則 52/52 PASS；Node 前端純邏輯 20/20 PASS；全部 Python/TS 語法檢查 PASS。與 Batch 04 的 DB schema、seed、Alembic、Compose、.env.example、原 YAML 位元相同。
- 新增 tests/test_pg_shopping.py 隔離 DB 實際交易驗收，但當前交付環境缺 SQLAlchemy/Psycopg/Alembic、PostgreSQL、TypeScript/Vite、完整下載快取。因此未執行 FastAPI TestClient、PG workflow、Postman、tsc/vite build、瀏覽器/RWD 及外部 AI；未部署、不含既有資料遷移。
- 既有 PG 報價列按原 schema 讀取；開發基線只有 80 筆合成 seed。搜尋大小寫依 lower/strpos，並未證實與 MySQL collation 完全一致。後續依原契約新增營養和週晚餐預算，管理價格維護不在本批。

## 9. Batch 06 驗收結果及限制（2026-12-12）
- 新增 API-053、059～061；累計 58/60。UI-015～017、UI-003 週曆、UI-006/014 營養入口。使用 FoodNutrition/WeeklyMealPlan ORM，沒有更動 29 張表、Alembic baseline、seed、Compose、.env.example 或原契約。
- 契約規定的官方資料來源、每 100g、null、50 筆、503 等功能已實作；提供 scripts/import_nutrition.py，手動來源檔案、欄位驗證、SHA256、同來源 ID 更新、跨來源衝突整批回滾。尚未取得實際官方 CSV 或匯入；使用人工測試 CSV 字串，不把數字加入 seed/專案。
- 保留原 Flask 7 種固定候選與枚舉七餐方法，套用全家庭忌口、過敏與已擁有啟用廚具；先最大化多樣性再最低完整整包成本；不進行單位換算、不扣庫存、無方案 422。計畫採最便宜同品同單位 TWD 觀測或合成報價（可能混用，原契約未提供來源選擇參數），含展示報價的總額僅為展示估價；逐筆來源保留。正式價格來源未確認。
- PG 規劃只保存當次快照、依本人 ID 讀取；原契約無週日期及歷史列表，前端週映射只暫存於本次分頁，不新增 API。新家庭限制與價格改動不改寫舊快照；查看／採買前須重新核對。
- 靜態 5/5 PASS，Python 純規則 65/65、前端純邏輯 24/24、Python/TS 語法 PASS。以既有 seed 離線演算：兩人、預算 1500、擁有炒鍋和電鍋且無限制時，七種晚餐、整包估算 1220.64（合成展示價）；不是實機結果。
- 交付環境 uv sync --offline 缺 Alembic 等下載快取；npm install --offline 缺 @types/node 等快取。PG、FastAPI TestClient、真正 Postman、Vite/tsc、瀏覽器/RWD、真實官方檔案與外部 AI 仍待實測。兩份獨立 PG workflow 測試與 CI 已附，未在本環境執行。原資料移轉及正式部署未做。


## 10. Batch 07 驗收結果及限制（2026-12-12）
- 新增 API-062、063，累計 60/60 原契約操作程式碼。UI-023 展示報價草稿、完整替換、唯讀 verified、確認及稽核已接線。原 API 編號、方法及路徑不變。
- Pydantic 完整 body 及複合鍵驗證；表鎖 SHARE ROW EXCLUSIVE 序列化不同管理者的替換。刪除、寫入 demo 及稽核同一交易，verified 不動；前端預檢不等於版本鎖（最後成功提交者生效），建議單一維護人員。空陣列具有清除全部展示報價之效果。
- 靜態 5/5 PASS，Python 純規則 72/72、Node 前端純邏輯 28/28、Python/TS 語法 PASS；原 YAML、PG schema、seed、Compose、Alembic 0001 及 .env.example 保留。
- 新增 tests/test_pg_prices.py：匿名/會員禁止、無效輸入不異動、正式報價唯讀、稽核前後摘要、故障回滾、清空、並行完整替換、還原測試原資料。已撰寫，未在交付環境實際執行。
- 因依賴及快取缺少，FastAPI TestClient、PostgreSQL 全套、Postman、tsc/Vite build、瀏覽器 E2E、CI 仍未驗證。正式價格來源、SMTP、真實營養 CSV、外部 AI、舊資料遷移及部署仍待確認/實測；UI-022 仍無契約。
- 下一步為全系統 E2E、權限與安全加固、正式資料接入、版本鎖定與 GitHub 部署；不將本次程式碼覆蓋率當作正式驗收率。


## 11. Batch 08／09 服務與交付準備（2026-12-12）
- Batch 08 回應標頭、Windows 驗收保留。Batch 09 不改 60 支契約、29 張業務表、migration 或 seed；拍照辨識擴充及 UI-022 留待另外版本。
- 新增 AI 設定檢查、輸出上限、相容 JSON mode、拒絕轉址及無自動重試；SMTP STARTTLS/SSL；官方營養匯入覆蓋率與 hash 預檢；維運者正式來源報價 CSV（不透過 admin demo PUT）。
- 官方資料集 8543 的網頁欄位已核對；實際 CSV/ZIP 未下載、未匯入。未設定模型、信箱或人工核對的賣場報價；無真實外部請求。
- 靜態 5/5、Python 93/93（含本機模擬 HTTP 與 SMTP 替身）、前端規則 28/28、Python/TS 語法通過。完整 PG、FastAPI、Vite、瀏覽器、CI 待驗；新增隔離 PG 測試未執行。
- 詳見 BATCH09_SERVICES.md。
