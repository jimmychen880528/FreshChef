# FreshChef AI V1.3.5 Modern Batch 03｜家庭與通知驗收

本批新增 9 支 API（累計 43/60）。保留原 60 支 API YAML、29 業務表及 Alembic 0001；未改資料庫結構。沿用 Batch 02 日系生活風 UI。API-043、044 原本是 P2 暫緩功能，本次移植；未修改原契約狀態標籤。

## 1. 本機升級
依根目錄 README.md 升級方式，不要刪除資料庫、不用再次建立管理者或執行 seed。使用原帳號登入。若從 Batch 01 直接升級，也包含 Batch 02 庫存、廚具及主檔功能。

- FastAPI Swagger：http://127.0.0.1:8000/docs （43 支）
- 完整原始契約：http://127.0.0.1:8000/openapi.yaml （60 支）
- 家庭管理：http://127.0.0.1:5173/#19
- 通知中心：http://127.0.0.1:5173/#18

## 2. 手動測試（請使用測試會員與測試食材）
| 步驟 | 操作 | 預期結果 |
|---|---|---|
| 1 | 家庭成員管理，修改用餐人數為 4 | 儲存後重新整理仍為 4；首頁週曆及健康區人數同步 |
| 2 | 新增成員，過敏填牛奶、花生各一行，忌口填蝦，不喜歡填苦瓜 | 重新整理後完整保存，重複名稱去重 |
| 3 | 編輯該成員，清空過敏欄、不碰忌口 | 過敏清空，其他欄位維持；PATCH 只送差異 |
| 4 | 用另一個會員登入 | 看不到第一位會員的成員；人數設定獨立 |
| 5 | 刪除剛建立的測試成員 | 列表移除，子限制紀錄一併刪除（不能復原） |
| 6 | 庫存新增五筆測試食材：昨天到期、今天到期、明天到期、第四天到期、未知日期 | 日期使用台灣當天為基準 |
| 7 | 通知中心選 1 天 | 顯示昨天、今天、明天三筆提醒；未知日期不顯示 |
| 8 | 切換到 5 天 | 額外顯示第四天的提醒 |
| 9 | 標記一筆已讀，重新整理，切換只顯示未讀 | 該筆已讀狀態保留，不會重複增加；未讀篩選不顯示該筆 |
| 10 | 全部標記已讀 | 目前會員已生成的提醒全已讀，其他會員不受影響 |
| 11 | 把測試食材改為已用完或刪除 | 該食材提醒不再顯示；歷史通知不刪除 |
| 12 | 修改另一筆食材到期日 | 舊日期提醒不出現；符合範圍的新日期可生成新提醒 |

請勿使用真實個人健康資料做驗收。已有其他食材時，以上通知可能與其他提醒一併顯示。預設天數為 3 天，過期食材也會列入；未知效期、已用完及軟刪除食材不列入。

## 3. Swagger / Postman

| 編號 | 方法 | 路徑（/api/v1） | 成功 |
|---|---|---|---|
| API-026 | GET | /family/members | 200 |
| API-027 | POST | /family/members | 201 |
| API-028 | PATCH | /family/members/{id} | 200 |
| API-029 | DELETE | /family/members/{id} | 200 |
| API-034 | GET | /family/settings | 200 |
| API-035 | PUT | /family/settings | 200 |
| API-042 | GET | /notifications | 200 |
| API-043 | PATCH | /notifications/{id} | 200 |
| API-044 | POST | /notifications/read-all | 200 |

先登入取得會員 access_token，點 Authorize 貼上 token（不加 Bearer 前綴）。家庭人數 PUT 範例：`{"servings":4}`；新增成員範例：`{"name":"驗收成員","allergens":["牛奶"],"avoid_foods":["蝦"],"dislikes":["苦瓜"],"notes":"測試"}`。PATCH 清空過敏：`{"allergens":[]}`。通知 GET 查詢 days=1/3/5、unread_only=true/false；PATCH `{"read":true}`。不合法的數值、欄位、空 PATCH 應回 400，未登入 401，角色不符 403，使用他人 ID 應回 404。

Postman 匯入 `postman/FreshChef_Modern_Batch03.postman_collection.json（歷史集合；新版改用 FreshChef_Modern_Batch04.postman_collection.json）`，填測試會員帳密；登入會存 member_token。建立成員後自動設定 family_member_id；通知需先查詢本人通知再手動填 notification_id。集合包含刪除、停用及密碼變更，切勿整批執行；勿輸出含真實 token 或密碼的集合。

## 4. 自動驗收與限制
在根目錄執行：
```powershell
uv run python scripts/check_structure.py
uv run python -m unittest discover -s tests -p "test*schemas.py"
uv run python scripts/check_frontend.py
uv run pytest -q
```
若要執行寫入 PostgreSQL 的驗收，依 docs/archive/migration-history/MIGRATION_PLAN.md 第 4 節設定 **隔離測試 DB 5434/freshchef_test**，再執行 `uv run pytest -q tests/test_pg_household.py`。本測試包含會員隔離、人數上下限、PATCH、刪除子資料、效期範圍、歷史通知、去重與已讀狀態。測試只清理本次隨機帳號的資料，不使用開發 DB。

交付環境已通過靜態檢查 5/5、Pydantic/日期規則 26/26、Node 前端純邏輯 10/10，未安裝完整資料庫、SQLAlchemy/Psycopg/Alembic、TypeScript/Vite 工具鏈，FastAPI TestClient、PostgreSQL 工作流、Postman、Vite build、瀏覽器整合與實際 RWD 尚未驗證。GitHub CI 腳本已提供，未實際在 GitHub 執行。

站內通知由查詢觸發，沒有背景推播或信件通知。家庭飲食限制目前只保存與讀取，下一批才整合 AI 推薦；不可將此資料保存功能視為過敏食用安全保證。原 Flask/MySQL 等資料未自動遷移。

## 5. 下一批
Batch 04：食材影像辨識、智慧料理推薦、食譜詳細、料理完成與日記；預計新增 5 支，沿用 43 支已改寫操作及原有資料庫合約。
