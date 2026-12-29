# Modern Batch 02｜驗收手冊
本批新增 21 支、累計 34 支（60 個有效操作；API-023～025 原本即取消）。保留原 YAML 與資料庫，不變更編號。
- API-010～020：首頁、庫存、分類/品種/估算（11）
- API-022、054：會員廚具查詢/擁有設定（2）
- API-049～052、055～058：管理類別/廚具（8）
提前移植主要庫存依賴的管理主檔，後續批次不需重做。

## 使用者介面
會員：[首頁](http://127.0.0.1:5173/)，登入後側欄：
1. 首頁總覽：查看 4 張指標卡（前三張是真實統計，週預估差額待遷移）、七天晚餐日曆（可切週，料理內容待遷移）、庫存預覽、1/3/5 天提醒範圍。
2. 我的冰箱：新增測試食材「驗收-雞蛋」，選冷藏、任選啟用分類、輸入有效日期為今天或明天；儲存後看詳細資料及首頁，應立即同步。
3. 搜尋/篩選：搜尋名稱、分類、冷藏/冷凍/常溫、狀態、排序、過期與已用完。到期日今天與第 N 天均包含。
4. 修改食材：只修改保存方式為冷凍，不應改有效日期；分類可多選。估算未知時回傳 null（不能自行捏造食用安全日期）。
5. 標記已用完：確認後預設清單不顯示；勾選「包含已用完食材」可看歷史。用完不可恢復有剩餘；刪除為軟刪除。
6. 我的廚具：勾選/取消擁有，重新整理後狀態保存；不同會員不共享。前台不可自行新增廚具主檔。
7. 個人設定：暱稱、頭像、改密碼、登出；忘記密碼需 SMTP。
8. 家庭、通知、採買、AI、週晚餐等保留入口但尚未遷移，點擊不會傳送未實作 API。

管理者：[後台](http://127.0.0.1:5173/admin.html)，登入後：
1. 查詢註冊會員及稽核紀錄。
2. 食材分類：新增「驗收分類」、改名、停用、重新啟用；重複名稱回 409。停用後會員分類不列出新選擇，歷史關聯保留。
3. 廚具主檔：新增「驗收鍋」、改名、停用、再啟用；會員擁有狀態不被改名/停用破壞。
4. 展示報價尚未遷移。

## Swagger 驗收
[Swagger](http://127.0.0.1:8000/docs) 只顯示 34 支已改寫端點。[原始 YAML](http://127.0.0.1:8000/openapi.yaml) 保留全 60 支。
會員 POST /auth/login、管理員 POST /admin/login 分別取得 access_token；Authorize 時依對應 BearerAuth / AdminBearer 貼上 token。會員不可呼叫管理者端點，管理者不可查會員庫存。
- POST /ingredients → 201；GET/PATCH/DELETE → 200；另一會員 GET/PATCH/DELETE 同筆 id → 404。
- PATCH 空物件或不合法欄位 → 400。已用完經 consume 恢復 → 409；透過 PATCH 恢復 → 400。
- GET /ingredients/expiring?days=1；GET /dashboard?days=1。不存在的日數 → 400。
- PUT /kitchenware/{id}/ownership 送 {"owned":true}，重送不得重複建立。
- 管理者為各主檔 POST、PATCH、DELETE，查看稽核。
- 未帶或失效 token → 401；角色錯誤 → 403。
不要指向正式資料庫自動測試。手動在開發 DB 請使用專用測試帳號與食材，停用測試主檔即可。
 
## 自動化驗收
已安裝依賴時，根目錄：
```powershell
uv run python scripts/check_structure.py
uv run pytest -q
uv run python scripts/check_frontend.py
cd frontend
npm.cmd run build
```
真正 PostgreSQL 寫入驗收請先依 MIGRATION_PLAN.md 第 4 節另建 5434/freshchef_test；測試驗證跨帳號隔離、分類停用、效期、庫存消耗、防止重複使用紀錄、廚具關聯、稽核及清理。不得將開發 5433 啟用為測試資料庫。
 
本批本地交付檢查：靜態 4/4、Pydantic/日期 17/17、前端純邏輯 6/6 通過；Python/TS 語法通過。FastAPI 真實路由、PG CRUD、完整 tsc/Vite、瀏覽器 E2E 與 SMTP 待本機驗收。Node 純邏輯測試需要 Node 22.13+ 且使用 mock fetch，並非 UI 實測。

## Postman（34 支）
Batch 02 歷史版本原集合為 postman/FreshChef_Modern_Batch02.postman_collection.json；在 Batch 03 及之後請匯入新版集合（本批為 postman/FreshChef_Modern_Batch03.postman_collection.json（歷史集合；新版改用 FreshChef_Modern_Batch04.postman_collection.json）），設定集合變數 member_email、member_password、admin_username、admin_password、purchase_date（自行選定日期），依序個別 Send。登入與新增操作成功時會設定對應 token/id 變數。不要整批執行：含登出、密碼修改、資料軟刪除及主檔停用，忘記密碼依賴 SMTP，頭像需手動選檔。未實際以 Postman 執行，成功測試腳本待本機驗證。勿儲存或分享填有真實帳密/token 的集合。
