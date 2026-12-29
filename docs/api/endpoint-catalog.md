# 05｜API 契約與 60 項端點清單
原始 docs/FreshChef_API_V1.3.5.yaml 為不可擅改的契約（保留原 Flask server URL 歷史字樣）。Modern URL 為 http://127.0.0.1:8000/api/v1；/docs 使用原規格的已註冊端點並把 server 指到 /api/v1，/openapi.yaml 是原始 YAML。/api/v1/health 與頭像媒體路由是輔助路由，不計入 60。
全部端點方法、路徑、operationId 已做靜態核對；下表「有程式」不代表實際回應 body、狀態碼與權限通過。優先級 P0/P1/P2 按原 YAML，不自行改需求。

- 成功：success=true + data；失敗：success=false + error.code/message。
- JWT 會員、管理者分離；未登入 401，角色不對 403，本人資源錯人通常 404，驗證失敗 400（業務不可行可 422），重複 409，選配服務不可用 503，詳見原 YAML。
- **原契約問題**：API-062、063 繼承 BearerAuth，但語意為管理者。實際 handler 的 Admin 依賴與 Postman 使用 admin_token。Swagger 需將真正管理者 token 放在此兩項所用的 BearerAuth 欄位（操作完取消授權，以免混用），不降低後端權限。後續經批准修正契約或展示層（見 10）。

## 60 項（原路徑前均加 /api/v1）
|編號|方法與路徑|功能|優先級|執行預期身分|對應 handler|YAML 狀態碼|驗收|
|---|---|---|---|---|---|---|---|
|API-001|`POST /auth/register`|註冊|P0|公開|`backend/identity/router.py:register`|201, 400, 409, 500|有程式／實機待驗|
|API-002|`POST /auth/login`|登入|P0|公開|`backend/identity/router.py:login`|200, 400, 401, 429, 500|有程式／實機待驗|
|API-003|`POST /auth/logout`|登出|P0|會員|`backend/identity/router.py:logout`|200, 400, 401, 403, 500|有程式／實機待驗|
|API-004|`POST /auth/forgot-password`|申請重設密碼|P0|公開|`backend/identity/router.py:forgot_password`|200, 400, 429, 500|有程式／實機待驗|
|API-005|`POST /auth/reset-password`|重設密碼|P0|公開|`backend/identity/router.py:reset_password`|200, 400, 500|有程式／實機待驗|
|API-006|`GET /users/me`|取得個人資料|P0|會員|`backend/identity/router.py:me`|200, 400, 401, 403, 500|有程式／實機待驗|
|API-007|`PATCH /users/me`|更新個人資料|P0|會員|`backend/identity/router.py:update_me`|200, 400, 401, 403, 500|有程式／實機待驗|
|API-008|`POST /users/me/avatar`|上傳頭像|P2|會員|`backend/identity/avatar.py:upload`|200, 400, 401, 403, 413, 415, 500|有程式／實機待驗|
|API-009|`PATCH /users/me/password`|修改密碼|P0|會員|`backend/identity/router.py:change_password`|200, 400, 401, 403, 500|有程式／實機待驗|
|API-010|`GET /dashboard`|取得儀表板|P0|會員|`backend/inventory/interface/router.py:dashboard`|200, 400, 401, 403, 500|有程式／實機待驗|
|API-011|`GET /ingredients`|取得食材清單|P0|會員|`backend/inventory/interface/router.py:ingredients`|200, 400, 401, 403, 500|有程式／實機待驗|
|API-012|`POST /ingredients`|新增食材|P0|會員|`backend/inventory/interface/router.py:create`|201, 400, 401, 403, 500|有程式／實機待驗|
|API-013|`GET /ingredients/{id}`|取得單筆食材|P0|會員|`backend/inventory/interface/router.py:detail`|200, 400, 401, 403, 404, 500|有程式／實機待驗|
|API-014|`PATCH /ingredients/{id}`|修改食材|P0|會員|`backend/inventory/interface/router.py:patch`|200, 400, 401, 403, 404, 500|有程式／實機待驗|
|API-015|`DELETE /ingredients/{id}`|刪除食材|P0|會員|`backend/inventory/interface/router.py:remove`|200, 400, 401, 403, 404, 500|有程式／實機待驗|
|API-016|`POST /ingredients/{id}/consume`|更新食材使用狀態|P0|會員|`backend/inventory/interface/router.py:consume`|200, 400, 401, 403, 404, 409, 500|有程式／實機待驗|
|API-017|`GET /ingredients/expiring`|查詢即將到期食材|P0|會員|`backend/inventory/interface/router.py:expiring`|200, 400, 401, 403, 500|有程式／實機待驗|
|API-018|`GET /ingredients/categories`|取得食材分類|P0|會員|`backend/inventory/interface/router.py:categories`|200, 400, 401, 403, 500|有程式／實機待驗|
|API-019|`GET /ingredients/catalog`|搜尋食材品種字典|P2|會員|`backend/inventory/interface/router.py:catalog`|200, 400, 401, 403, 500|有程式／實機待驗|
|API-020|`POST /ingredients/estimate-expiry`|估算保存期限|P1|會員|`backend/inventory/interface/router.py:estimate`|200, 400, 401, 403, 500|有程式／實機待驗|
|API-021|`POST /ingredients/recognize`|辨識食材或收據|P1|會員|`backend/intake/interface/router.py:recognize`|200, 400, 401, 403, 413, 415, 500, 503|有程式／實機待驗|
|API-022|`GET /kitchenware`|取得廚具清單|P0|會員|`backend/food_knowledge/interface/admin_router.py:tools`|200, 400, 401, 403, 500|有程式／實機待驗|
|API-026|`GET /family/members`|取得家庭成員清單|P0|會員|`backend/household/router.py:list_members`|200, 400, 401, 403, 500|有程式／實機待驗|
|API-027|`POST /family/members`|新增家庭成員|P0|會員|`backend/household/router.py:create_member`|201, 400, 401, 403, 500|有程式／實機待驗|
|API-028|`PATCH /family/members/{id}`|修改家庭成員|P0|會員|`backend/household/router.py:patch_member`|200, 400, 401, 403, 404, 500|有程式／實機待驗|
|API-029|`DELETE /family/members/{id}`|刪除家庭成員|P0|會員|`backend/household/router.py:delete_member`|200, 400, 401, 403, 404, 500|有程式／實機待驗|
|API-030|`GET /shopping/items`|取得採買項目清單|P0|會員|`backend/shopping/router.py:list_items`|200, 400, 401, 403, 500|有程式／實機待驗|
|API-031|`POST /shopping/items`|新增採買項目|P0|會員|`backend/shopping/router.py:create_item`|201, 400, 401, 403, 500|有程式／實機待驗|
|API-032|`PATCH /shopping/items/{id}`|修改採買項目|P0|會員|`backend/shopping/router.py:patch_item`|200, 400, 401, 403, 404, 500|有程式／實機待驗|
|API-033|`DELETE /shopping/items/{id}`|刪除採買項目|P0|會員|`backend/shopping/router.py:delete_item`|200, 400, 401, 403, 404, 500|有程式／實機待驗|
|API-034|`GET /family/settings`|取得家庭人數設定|P0|會員|`backend/household/router.py:get_settings`|200, 400, 401, 403, 500|有程式／實機待驗|
|API-035|`PUT /family/settings`|更新家庭人數設定|P0|會員|`backend/household/router.py:put_settings`|200, 400, 401, 403, 500|有程式／實機待驗|
|API-036|`POST /recipes/recommendations`|AI 料理推薦|P0|會員|`backend/recipes/interface/router.py:recommend`|200, 400, 401, 403, 422, 500, 503|有程式／實機待驗|
|API-037|`GET /recipes/{id}`|取得料理詳細步驟|P0|會員|`backend/recipes/interface/router.py:detail`|200, 400, 401, 403, 404, 500|有程式／實機待驗|
|API-038|`POST /recipes/{id}/complete`|完成料理並更新食材狀態|P0|會員|`backend/recipes/interface/router.py:complete`|200, 400, 401, 403, 404, 409, 500|有程式／實機待驗|
|API-039|`GET /recipes/history`|取得料理紀錄|P2|會員|`backend/recipes/interface/router.py:history`|200, 400, 401, 403, 500|有程式／實機待驗|
|API-040|`POST /shopping/from-recipe`|將缺少食材加入採買清單|P0|會員|`backend/shopping/router.py:from_recipe`|200, 400, 401, 403, 500, 404|有程式／實機待驗|
|API-041|`GET /shopping/prices`|查詢賣場價格|P0|公開|`backend/pricing/interface/router.py:public_prices`|200, 400, 500, 503|有程式／實機待驗|
|API-042|`GET /notifications`|取得到期提醒|P0|會員|`backend/notifications/router.py:list_notifications`|200, 400, 401, 403, 500|有程式／實機待驗|
|API-043|`PATCH /notifications/{id}`|更新通知已讀狀態|P2|會員|`backend/notifications/router.py:mark_read`|200, 400, 401, 403, 404, 500|有程式／實機待驗|
|API-044|`POST /notifications/read-all`|全部標記已讀|P2|會員|`backend/notifications/router.py:read_all`|200, 400, 401, 403, 500|有程式／實機待驗|
|API-045|`POST /admin/login`|管理者登入|P0|公開|`backend/identity/router.py:admin_login`|200, 400, 401, 403, 404, 409, 500|有程式／實機待驗|
|API-046|`POST /admin/logout`|管理者登出|P0|管理者|`backend/identity/router.py:admin_logout`|200, 400, 401, 403, 404, 409, 500|有程式／實機待驗|
|API-047|`GET /admin/members`|查詢註冊會員|P0|管理者|`backend/identity/router.py:admin_members`|200, 400, 401, 403, 404, 409, 500|有程式／實機待驗|
|API-048|`GET /admin/logs`|查詢管理者操作紀錄|P0|管理者|`backend/identity/router.py:admin_logs`|200, 400, 401, 403, 404, 409, 500|有程式／實機待驗|
|API-049|`GET /admin/categories`|查詢全部類別|P0|管理者|`backend/food_knowledge/interface/admin_router.py:list_categories`|200, 400, 401, 403, 404, 409, 500|有程式／實機待驗|
|API-050|`POST /admin/categories`|新增類別|P0|管理者|`backend/food_knowledge/interface/admin_router.py:create_category`|201, 400, 401, 403, 404, 409, 500|有程式／實機待驗|
|API-051|`PATCH /admin/categories/{id}`|修改或停用類別|P0|管理者|`backend/food_knowledge/interface/admin_router.py:patch_category`|200, 400, 401, 403, 404, 409, 500|有程式／實機待驗|
|API-052|`DELETE /admin/categories/{id}`|停用類別|P0|管理者|`backend/food_knowledge/interface/admin_router.py:disable_category`|200, 400, 401, 403, 404, 409, 500|有程式／實機待驗|
|API-053|`GET /nutrition`|查詢食材營養資訊|P1|會員|`backend/nutrition/router.py:lookup`|200, 400, 401, 403, 500, 503|有程式／實機待驗|
|API-054|`PUT /kitchenware/{id}/ownership`|前台勾選／取消擁有廚具|P0|會員|`backend/food_knowledge/interface/admin_router.py:ownership`|200, 400, 401, 403, 500, 404|有程式／實機待驗|
|API-055|`GET /admin/tools`|查詢廚具主檔|P0|管理者|`backend/food_knowledge/interface/admin_router.py:list_tools`|200, 400, 401, 403, 500|有程式／實機待驗|
|API-056|`POST /admin/tools`|新增廚具|P0|管理者|`backend/food_knowledge/interface/admin_router.py:create_tool`|201, 400, 401, 403, 500, 409|有程式／實機待驗|
|API-057|`PATCH /admin/tools/{id}`|修改廚具|P0|管理者|`backend/food_knowledge/interface/admin_router.py:patch_tool`|200, 400, 401, 403, 500, 404, 409|有程式／實機待驗|
|API-058|`DELETE /admin/tools/{id}`|停用廚具|P0|管理者|`backend/food_knowledge/interface/admin_router.py:disable_tool`|200, 400, 401, 403, 500, 404|有程式／實機待驗|
|API-059|`POST /meal-plans`|產生並保存一週預算晚餐食譜|P0|會員|`backend/meal_planning/interface/router.py:create`|201, 400, 401, 403, 500, 422|有程式／實機待驗|
|API-060|`GET /meal-plans/{id}`|取得已保存一週食譜|P0|會員|`backend/meal_planning/interface/router.py:get`|200, 400, 401, 403, 500, 404|有程式／實機待驗|
|API-061|`POST /meal-plans/{id}/shopping`|週食譜加入採買清單|P0|會員|`backend/meal_planning/interface/router.py:to_shopping`|200, 400, 401, 403, 500, 404|有程式／實機待驗|
|API-062|`GET /admin/price-offers`|管理者讀取報價|P0|管理者（YAML 標會員）|`backend/pricing/interface/router.py:admin_list`|200, 400, 401, 403, 500|有程式／實機待驗|
|API-063|`PUT /admin/price-offers`|管理者整批更新展示報價|P0|管理者（YAML 標會員）|`backend/pricing/interface/router.py:admin_replace`|200, 400, 401, 403, 500|有程式／實機待驗|


## Swagger 手動測試（先使用自己的測試 DB / 測試帳號）
1. /docs 展開 POST /auth/register，Try it out，填唯一 email、8～128 字元密碼、display_name，Execute，預期 201。相同 email 第二次預期 409 且 success=false。
2. POST /auth/login 填剛註冊的帳密，預期 200，複製 data.access_token（不要截圖分享）。
3. Authorize → BearerAuth，填原始 token（不要重複加 Bearer），GET /users/me 應為本人。GET /ingredients、POST /ingredients 等按 YAML 的範例填入；編輯只送修改欄位。
4. 建立會員 B，另記 B token，測 A 的 ID 應拒絕或找不到。無 token 呼叫受保護 API 應 401。不要同時把會員與管理者 token 混用。
5. 用 scripts/create_admin.py 建管理者 → POST /admin/login → AdminBearer 輸入管理者 token。管理者檢查 GET /admin/members、/admin/logs、/admin/categories；062/063 特例見上。最後登出並清除授權。

## Postman
匯入 postman/FreshChef_Modern_Batch07.postman_collection.json（保留歷史檔名；內有 60 項）。base_url=http://127.0.0.1:8000/api/v1；本機填 member_email、member_password、admin_username、admin_password，登入後依回應設定 member_token/admin_token。依請求回應填 id、request_id 等變數，不要把憑證存到共享 collection/export。

逐支驗證而非全選 Run：集合含刪除、改密碼、PUT 全量替換 demo（空陣列會清空）、料理完成等寫入。應在隔離測試 DB 記錄方法、URL、預期/實際 HTTP、是否符合原 schema、權限、結果；secret 脫敏。Postman 實際發送未於此次執行。
