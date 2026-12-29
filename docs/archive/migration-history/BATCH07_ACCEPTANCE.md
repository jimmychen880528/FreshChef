# FreshChef AI V1.3.5 Modern Batch 07｜管理者展示報價

本批新增兩支 API，原契約 60/60 程式碼遷移完成，實機完整驗收仍待執行。升級保留原 .env、instance、PostgreSQL volume，不重跑 seed、create_admin、不清除 volume。先參考根目錄 README 的升級步驟。

## 1. 管理者端點與契約

| 編號 | 方法、路徑（/api/v1） | 預期成功結果 |
|---|---|---|
| API-062 | GET /admin/price-offers | 200，完整 demo 與 verified 報價，寫入查詢稽核 |
| API-063 | PUT /admin/price-offers | 200，完整替換後的 demo 陣列，寫入替換稽核 |

匿名 401、會員憑證 403；輸入錯誤與重複鍵 400。原 YAML 不變。正式 verified 報價不能由 PUT 傳入，DB 內已存在的有來源觀測報價保留。資料源仍不是即時零售商價格。

## 2. 初學者前後台驗收（使用獨立測試 DB）

1. 先依 README 啟動 FastAPI 8000 與 Vite 5173。本機開發 DB 可用 GET 查詢；進行改價、清空等寫入驗收前，請依 MIGRATION_PLAN.md 第 4 節準備獨立測試 DB，並在設定好測試環境變數的終端機啟動 Uvicorn（不可與開發 DB API 同時使用 8000）。
2. 該測試 DB 若無管理者，從測試環境終端機執行 `uv run python scripts/create_admin.py`，使用只供測試的帳密。開啟 http://127.0.0.1:5173/admin.html#prices，登入並選「展示報價」。
3. 以 Swagger GET API-062 備份完整 demo JSON 至本機私有檔；確認 verified 列另行顯示、不可編輯。若未匯入正式報價，唯讀區可為空。
4. 在草稿修改任一既有展示價；測試新增、移除與重新讀取。未確認前，另一個視窗的前台（/#13）價格不變。核對全部保留列後輸入 REPLACE、再按確認。不是單筆 PATCH；缺漏的 demo 會刪除。
5. 重新讀取後台與前台比價，確認新展示價，前台不能將展示價當真實價格。舊週計畫（/#17/計畫ID）的快照不應變更。
6. 在「操作稽核」檢查 list_price_offers 及 replace_demo_price_offers。後者應記錄 before_count、after_count、before_sha256、after_sha256。摘要不含整份價格清單，不可用來還原。
7. 未送出／確認取消不能修改 DB。另開後台、改價後原草稿嘗試儲存，預期要求重新載入；沒有 API 層版本鎖，若同時通過預檢再提交，仍以最後完整替換為準。建議單人維護。
8. 只在測試 DB 嘗試清空，核對 verified 資料保留。用先前備份的全部 demo 陣列還原測試展示價；自動化測試則會保留原 ID，再還原資料（序號不回捲）。

## 3. Swagger、Postman

Swagger：http://127.0.0.1:8000/docs。原合約：http://127.0.0.1:8000/openapi.yaml。
Postman 匯入 `postman/FreshChef_Modern_Batch07.postman_collection.json`（60 項），先設定測試帳密及 admin_token，逐支 Send，不要使用 Collection Runner 批次提交。只在獨立測試 DB 操作 PUT。

PUT 必須傳完整陣列。以下是一筆**合成測試資料範例**；送出會使其他 demo 消失，切勿直接貼到開發或正式 DB。Postman 的 demo_offers_json 預設 null（無效）。須先 GET 備份並自行填入全部預期保留的 demo 列陣列，而非僅貼一個變更的項目。

```json
{"offers":[{"store":"全聯","product_name":"驗收用雞蛋","price":10.25,"currency":"TWD","package_quantity":2,"unit":"顆","source_type":"demo","source_url":null,"observed_at":null,"availability":"unknown"}]}
```

`{"offers":[]}` 會清除所有 demo。500 筆上限、價錢最高 999999 且最多兩位小數、包裝量最高 999999 且最多三位小數；皆須大於 0。各列來源必須為 demo、來源網址及觀測日期 null。指定五家賣場及 availability 枚舉。重複（賣場、品名、單位、每包量）拒絕整批；前後端均驗證，DB 仍保留原複合唯一鍵。

## 4. 自動驗收

先執行根目錄 README 的四項命令。獨立 DB 測試（MIGRATION_PLAN.md 第 4 節）啟用環境變數後執行：
```powershell
uv run pytest tests/test_pg_prices.py -v
uv run pytest -q
```
只允許 127.0.0.1:5434/freshchef_test、帳號 freshchef_test。測試會暫時清空及替換整張 demo 清單並還原；不得平行跑 pytest 或同步人工操作。測試程序被強制結束則 finally 可能無法還原，勿對其他 DB 使用。

驗收內容：匿名、會員拒絕；非法/重複/過量 body 交易不影響資料；GET 返回全部來源，PUT 只回 demo；verified 原列不變；公開比價可讀更新；稽核筆數與摘要一致；注入稽核失敗確認交易回滾；空清單；不同管理者並行替換只留下最後一份完整清單；清理測試帳號和資料。

## 5. 本包已驗證與待驗證

靜態 5/5、Python 純規則 72/72、Node 前端純邏輯 28/28、Python 與 TS 語法通過。實機 PostgreSQL／FastAPI TestClient、Postman 真正執行、完整 TypeScript 編譯與 Vite build、瀏覽器、GitHub CI 皆待驗。本版未執行真實資料搬移，不含正式價格來源、官方實際營養 CSV、外部 AI 或 SMTP 實測、正式部署；UI-022 無 API 契約，保留待確認。
