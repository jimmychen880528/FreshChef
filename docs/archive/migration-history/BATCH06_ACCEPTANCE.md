# FreshChef AI V1.3.5 Modern Batch 06｜食材營養與七天晚餐

歷史批次手冊；新版操作數量及 Postman 請依 README 與 Batch 07 驗收。

本批新增四支，累計 58/60（96.7% 原始碼遷移，不代表實機驗收率）。由 Modern Batch 05 升級時保留 .env、instance、PostgreSQL volume；不用重建、重複 seed 或 create_admin。詳情見 README。

| API | 方法與路徑（/api/v1） | 正常結果 |
|---|---|---|
| API-053 | GET /nutrition?q=品名 | 200 樣品、每100g、來源 |
| API-059 | POST /meal-plans | 201 計畫快照 |
| API-060 | GET /meal-plans/{id} | 200 既有快照 |
| API-061 | POST /meal-plans/{id}/shopping | 200 本人採買清單 |

## 1. 啟動
VS Code 開新專案根目錄、Docker Desktop 啟動，沿用原 .env。
```powershell
docker compose up -d
uv sync
uv run python scripts/check_db.py
uv run uvicorn backend.main:app --host 127.0.0.1 --port 8000
```
另一終端機：
```powershell
cd frontend
npm.cmd install
npm.cmd run dev
```
前台 http://127.0.0.1:5173/ 、管理後台 /admin.html、Swagger http://127.0.0.1:8000/docs 有 58 操作。原始 YAML /openapi.yaml 保持 60 操作。

## 2. 營養來源匯入（獨立選配，未取得實際檔案）
原 V1.3.5 契約指定資料集為 https://data.gov.tw/dataset/8543 。本包未附官方 CSV 或 ZIP，不會將展示或測試數字寫入開發表。請先自行確認來源、資料版本、授權及取得官方 CSV（或含一個 CSV 的 ZIP）。支援 UTF-8/BOM、CP950；最多 100 MiB。預期原契約欄位：整合編號、樣品名稱、分析項、含量單位、每100克含量；俗名及內容物描述可選。熱量 kcal、粗蛋白 g、總碳水化合物 g、粗脂肪 g、糖質總量 g、鈉 mg、膳食纖維 g；不同單位不自行換算。缺值、非有限值、無法解析值保留 null；同 ID/分析項衝突會拒絕匯入。非官方資料不得用本工具冒充正式來源。

在根目錄，把範例路徑、日期字樣改為實際值，先 dry-run：
```powershell
uv run python scripts/import_nutrition.py "C:\你的資料夾\nutrition.csv" --source-version "實際版本" --dry-run
```
若有效樣品、格式都正常，才執行（會寫入資料庫）：
```powershell
uv run python scripts/import_nutrition.py "C:\你的資料夾\nutrition.csv" --source-version "實際版本"
```
同 ID 同來源更新，保留未出現的舊紀錄；其他來源同 ID 衝突整批回滾。SHA256 識別檔案但不能證實官方來源。重大資料更新前先備份。若官方原始欄位改版，先核對格式，不擅自猜測映射。

登入後前台「健康專區」/#15，或由食材／商品詳細進入，搜尋雞蛋（實際名稱以匯入檔為準）。未匯入回 503；有資料但查無樣品應回 200 空 items；完全相符樣品/俗名優先，最多50筆。缺值顯示未提供，零保留為零。沒有個人熱量目標與減重建議。

## 3. 七天晚餐及首頁日曆
1. 登入測試會員，至我的廚具（/#7）標記炒鍋及電鍋。家庭限制照實設定，不應為了取得計畫而取消過敏限制。
2. 首頁選周，點「規劃一週食譜」或 /#16，輸入預算、人數。七餐純規則式固定候選，不需配置 AI 或匯入營養檔。
3. 預算 1500、人數 2、上述兩件廚具、無飲食限制且沿用完整 seed 時，離線規則測得七種晚餐，展示估算 NT$1220.64。若 DB 內容不同，實際輸出不同。這不是實際零售或食用安全保證。
4. 確認七天、每人份量、預算差額與所有包裝數量。包含 demo 時總額為合成展示估算。比價可用不同賣場與來源，按每項整包最低價（未知供貨可參考，排除觀測缺貨），不含交通、運費、其他餐次。
5. 確認顯示的計畫 ID。首頁可見已選定週的食譜、差額、採買入口，切換週不刪除 DB 原計畫。重新整理後，週別對應不保留，輸入原 ID 取回後重新選週。原契約不提供週日期、計畫歷史清單或刪除，勿盲目重送產生請求。
6. 有預算不足、無廚具、家庭限制或缺完整報價等情況，應回 422；不縮份量、不冒稱產生成功。

## 4. 一週採買
在 /#16 計畫頁開啟 /#17/計畫ID，核對品名、整包報價、確認需求數量；至少選一筆。送出後回採買清單 /#12。手動修改確認量不重算已存計畫，既有待買同名同單位取最大值，重送不累加；不改已買及不同單位、不增加或扣減冰箱庫存。別的會員 GET/POST 計畫 ID 應回 404；非計畫品名及單位回 400，整批不寫入。舊計畫快照不受之後的家庭限制及價格調整影響，使用前重新核對。

## 5. 驗收
```powershell
uv run python scripts/check_structure.py
uv run python scripts/check_frontend.py
uv run pytest -q
cd frontend
npm.cmd run build
```
另依 MIGRATION_PLAN.md 在獨立 PG 5434/freshchef_test 啟用 FRESHCHEF_PG_TEST=1。test_pg_meal_plans.py、test_pg_nutrition.py 驗證兩會員隔離、快照、合併回滾、無可行方案、來源過濾、null、重複匯入；營養測試使用 example.invalid 的獨立測試來源，並清除隨機測試資料。不需外部模型或正式來源資料。

Postman 匯入 postman/FreshChef_Modern_Batch06.postman_collection.json；逐支執行。API-053 需已匯入資料；API-059 需有效廚具與報價，成功自動存 meal_plan_id 及第一個確認項目變數；API-060/061 使用本人 ID，務必先核對數量。

本批靜態 5/5、Python 純規則 65/65、Node 純邏輯 24/24 與語法檢查通過。**實機 PostgreSQL、FastAPI TestClient、Postman、完整 tsc/Vite build、瀏覽器/RWD、官方實際資料、外部 AI、部署尚未驗證。** uv/npm 離線安裝缺下載快取。原 29 表、YAML、Compose、Alembic 及 seed 不變。下一批 API-062、063 管理展示報價維護；UI-022 無 API 契約，仍待需求確認。
