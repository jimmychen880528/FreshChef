# FreshChef AI V1.3.5 Modern Batch 05｜採買清單與比價

歷史批次手冊；新版數量與 Postman 請依 README 及 Batch 07 驗收。

本批新增六支、累計 54/60（90% 原始碼遷移，非實機驗收率）。保留既有資料庫，請先依 README 升級；不要重建 volume、重複 seed 或建立管理者。原 Flask/MySQL 版保持獨立。

| 編號 | 方法及路徑（/api/v1） | 正常回應 |
|---|---|---|
| API-030 | GET /shopping/items | 200 全部本人項目 |
| API-031 | POST /shopping/items | 201 新項目 |
| API-032 | PATCH /shopping/items/{id} | 200 已修改 |
| API-033 | DELETE /shopping/items/{id} | 200 成功訊息 |
| API-040 | POST /shopping/from-recipe | 200 合併後完整清單 |
| API-041 | GET /shopping/prices | 200 報價陣列（公開） |

## 一、本機開啟（Windows VS Code）
沿用既有 .env（不要覆蓋密碼及 JWT）。兩個終端機：
```powershell
docker compose up -d
uv sync
uv run python scripts/check_db.py
uv run uvicorn backend.main:app --host 127.0.0.1 --port 8000
```
```powershell
cd frontend
npm.cmd install
npm.cmd run dev
```
前台 http://127.0.0.1:5173/ ，Swagger http://127.0.0.1:8000/docs 共 54 個操作，原始 YAML http://127.0.0.1:8000/openapi.yaml 共 60 個。登入既有測試會員即可。不要使用真實個資作測試。

## 二、前台操作（不需要 AI）
1. 採買清單：輸入雞蛋、11、顆，新增。再新增同名同單位另一筆，必須為獨立項目。
2. 編輯其中一筆數量 12；勾選已買後，依待買／已買篩選確認。首頁待買計數應同步。請保留一筆 11 顆的待買雞蛋供比價。
3. 由該待買項目開啟比價：商品詳細帶入 11 顆。以 seed 全聯 10 顆、展示價 65 為例，顯示需 2 包、NT$130.00。若你的 DB 曾修改資料，依當前實際資料計算。這不是全聯真實售價。
4. 賣場比價搜尋雞蛋、全聯；查詢結果僅符合條件。清除賣場篩選回全部。商品詳細各賣場同名同單位列出，展示與有來源報價分離；觀測缺貨不排序；未知供貨提示。沒有同單位報價不得換算。
5. 刪除自己的測試採買項目，重新整理應維持結果；冰箱庫存、料理紀錄不應受影響。
6. 用不同測試會員登入，確認看不到上一位會員的項目。Swagger 用第二位會員 token 查 PATCH/DELETE 第一位項目，應回 404。

## 三、食譜缺料加入（需已有本人食譜）
從智慧料理推薦開啟允許缺料選項（須配置 AI，請先閱 Batch04；也可用隔離 DB workflow 建立測試食譜，不必外部 AI）。
料理詳細的缺料區依食譜保存的 available=false 讀取；核對現有冰箱，確認項目、單位、數量後送出。非同名同單位或非缺料不能加入；全部輸入驗證完才寫入。對待買同名同單位取較大數量，不累加；已買與異單位不改。重送相同項目及數量（仍待買）不增筆數；若已標記購買或刪除，重新提出需求可新增。沒有缺料時不顯示加入表單。
Swagger API-040 範例（食譜 ID 與缺料需改成自己的實際值）：
```json
{"recipe_id":1,"items":[{"name":"雞蛋","quantity":3,"unit":"顆","checked":false}]}
```
數量正數、至多 999999，最多 3 位有效小數；禁止空陣列、checked=true 與非本人食譜。數量是確認需求，不是庫存差額。

## 四、Swagger／Postman
匯入 postman/FreshChef_Modern_Batch05.postman_collection.json。只對測試帳號逐支執行，不整批 Send；刪除為永久操作。依序登入取得 member_token，API-031 會保存 shopping_id。API-040 需已保存 recipe_id，shopping_missing_* 要填實際缺料；API-041 不需 Authorization。展示報價必須 source_type=demo，source_url 與 observed_at 為 null；verified 若已有資料，具有來源及觀測時間，仍不是即時價格保證。現階段沒有外部零售資料源或管理報價 UI。

## 五、自動驗收
```powershell
uv run python scripts/check_structure.py
uv run python scripts/check_frontend.py
uv run pytest -q
cd frontend
npm.cmd run build
```
PG 規則實測請依 MIGRATION_PLAN.md 使用隔離 5434 / freshchef_test，並開啟 FRESHCHEF_PG_TEST=1。不要在開發 DB 啟用測試。test_pg_shopping.py 建立兩位隨機測試會員及測試食譜，驗證會員隔離、重送、全有全無、價格來源、首頁計數、庫存不變，最後清除其資料。沒有呼叫外部 AI。其他批次驗收亦保留。

本批交付環境已通過靜態 5/5、Python 純邏輯 52/52、Node 純邏輯 20/20、Python/TS 語法。**實際 FastAPI TestClient、PG workflow、Postman、tsc/Vite build、瀏覽器操作、外部 AI、正式部署尚未驗證。** 原 60 項契約及 29 表/seed 不變；後續 Batch 06 為營養查詢與週晚餐四支，Batch 07 為管理報價兩支。UI-022 料理 Q 版生成仍無原 API 契約，暫緩。
