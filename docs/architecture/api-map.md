# FreshChef API 對照圖（端點 -> 後端函式 -> 前端呼叫者）

> 本文件由 `@router.*` decorator、`backend/main.py`、`frontend/src/*.ts` 實際讀碼整理，分支為 `refactor/architecture-restructure`。後端已拆成 bounded context 套件，根目錄只剩 `main.py` 與 `models.py`。行號為函式 `def` 所在行，程式碼異動後可能位移，以函式名為準。

## 1. 怎麼讀這份文件

- 第 1 節講請求如何穿過各層；第 2 節按 router 逐端點列「誰處理、誰呼叫、碰哪些表」；第 3 節是前端頁面反查；第 4 節是改功能要動的檔案；第 5 節是端點總數核對。
- 「Handler」欄寫 `檔案:行號 函式`，路徑相對 `backend/`。「前端」欄寫 `檔案:行號 函式`，路徑相對 `frontend/src/`。
- 「DB 表」只列業務表。所有 user/admin 端點另外隱含讀 `users`（或 `admins`）與 `user_sessions`（或 `admin_sessions`），由 `identity/service.py: authorized()` 完成，下表不重複寫。
- 「主要 helper」裡寫 `xxx.api` 的是跨 context 呼叫：context 之間只能經對方的 `api.py`，規則與地圖見 [data-flow.md](data-flow.md#42-bounded-context-地圖) 的「Bounded context 地圖」。
- 其他文件：[codebase-map.md](codebase-map.md)、[data-flow.md](data-flow.md)、[class-diagrams.md](class-diagrams.md)、[system-design.md](system-design.md)。

### 1.1 請求路徑

```text
瀏覽器 (frontend/src/api.ts: api())
  -> fetch(apiOrigin + '/api/v1' + path)            頭像圖片另走 /media/avatars/<48hex>.jpg
  -> 開發: Vite proxy (frontend/vite.config.ts: /api, /media -> 127.0.0.1:8000)
     部署: nginx (deploy/nginx.conf: ^/(api/|media/|docs|redoc|openapi.(json|yaml)) -> api:8000，body 上限 8m，read timeout 150s)
  -> FastAPI app (backend/main.py: create_app() :47)，middleware 由外到內:
       1. CORSMiddleware            僅在環境變數 FRESHCHEF_PAGES_ORIGIN 設定時，於模組層級 app 後加 (main.py:149-150)；create_app() 工廠不含
       2. ObservabilityMiddleware   產生 X-Request-ID、記錄 Monitor 統計 (kernel/observability.py:135)
       3. ResponseSafetyMiddleware  8 MiB 請求上限、安全 headers (kernel/http_safety.py:16)
       4. 例外處理器 (main.py:73-98) 與 router
  -> router 函式 (backend/<context>/router.py 或 backend/<context>/interface/router.py)
  -> 依賴 Member / Admin (kernel/deps.py) = Depends(kernel/security.py: require("user" | "admin"))
       驗 JWT (HS256, iss=freshchef-api, aud=freshchef-<role>)，role 不符回 403 FORBIDDEN，缺憑證回 401
  -> with authorized(claims) as (session, row, active):   (identity/service.py:25，其他 context 經 identity/api.py 取得)
       開 kernel/db.py: transaction()，SELECT ... FOR UPDATE 鎖定本人 users/admins 列，再核對 *_sessions.token_hash 未撤銷且未過期
  -> 該 context 的 application / domain 函式 (inventory/application/use_cases.py、recipes/domain/rules.py、
       meal_planning/domain/planner.py、shopping/rules.py、notifications/rules.py ...)，需要外部服務時走 integrations/ 或 pricing/infrastructure/
  -> 各 context 的 models.py / infrastructure/models.py (SQLAlchemy ORM；少數 raw SQL)，由 backend/models.py 統一登記 -> PostgreSQL
```

Router 註冊順序（`main.py:57-71`）：`ops` -> `auth`（identity/router.py）-> `avatar` -> `recognition`（intake/interface/router.py）-> `ingredients`（inventory/interface/router.py）-> `kitchenware`（household/kitchenware.py）-> `food_categories`（food_knowledge/interface/admin_router.py）-> `family` -> `notifications` -> `recipes` -> `shopping` -> `shopping_actions` -> `prices`（pricing/interface/router.py）-> `nutrition` -> `meal_plan`（meal_planning/interface/router.py，檔尾 `router.include_router(weekly_router)` :141 再掛上 `draft_router.py` 的 router）。固定字串路由必須先於 `/{id}` 註冊：`/ingredients/photo-intake`、`/ingredients/recognize` 在 intake router，早於 inventory 的 `/ingredients/{id}`；inventory 內 `/ingredients/expiring|categories|catalog|estimate-expiry` 寫在 `/{id}` 之前；`/recipes/history` 在 `/recipes/{id}` 之前；`/meal-plans/preference-preview` 在 `/meal-plans/{id}` 之前。

### 1.2 約定

| 項目 | 內容 | 來源 |
|---|---|---|
| Base path | `/api/v1`；多數 router 以 `APIRouter(prefix="/api/v1")` 宣告。例外：`identity/avatar.py`（無 prefix，decorator 內寫完整 `/api/v1/users/me/avatar`）、`meal_planning/interface/draft_router.py`（`APIRouter()` 無 prefix，掛進 meal_plan router 後繼承 `/api/v1`） | 各 router 檔頭 |
| 成功信封 | `{"success":true,"data":...}`；刪除/標記類回 `{"data":{"message":"操作成功"}}` | `kernel/envelope.py: ok(), message()` |
| 錯誤信封 | `{"success":false,"error":{"code":"...","message":"..."}}`，不含堆疊或原始輸入 | `main.py:36 failure()` |
| 常見狀態碼 | 400 `VALIDATION_ERROR`（含 Pydantic 驗證，不用 422）、401 `UNAUTHORIZED`、403 `FORBIDDEN`、404 `NOT_FOUND`、409 `CONFLICT`、413 `FILE_TOO_LARGE`、415、422（`NO_FEASIBLE_PLAN`、`LOW_BUDGET`、`PLAN_CHANGED`、`NO_SWAP`）、429 `RATE_LIMITED`/`M2_QUOTA_EXCEEDED`、500 `INTERNAL_ERROR`、503 | `kernel/errors.py`（`APIError`、`DomainError`、`fail()`）、`main.py:73-98` |
| 認證 header | `Authorization: Bearer <JWT>`；TTL 3600 秒；會員與管理者 token 以 `aud` 分離，且每次請求都查 `user_sessions`/`admin_sessions` 是否撤銷 | `kernel/security.py`（JWT 與 `require`）、`identity/service.py`（`issue`、`authorized`） |
| 查詢參數慣例 | `days` 只接受 1/3/5；布林查詢只接受字串 `true`/`false`；路徑 `id` 為 1 至 2^63-1 | `kernel/deps.py` |
| Request ID | 回應 header `X-Request-ID`（32 hex），前端錯誤物件 `ApiError.requestId` 會帶上 | `kernel/observability.py`、`api.ts` |
| 契約檔 | `docs/FreshChef_API_V1.3.5.yaml`（SHA256 鎖定，不可改），`/openapi.json` 由 `main.py:105 openapi()` 以此檔為底再合併 W2 YAML | `main.py:105-145` |

### 1.3 前端 `api()` 怎麼組請求（`frontend/src/api.ts`）

| 行為 | 實作 |
|---|---|
| 簽名 | `api<T>(role: 'member'\|'admin', path, {method, data, auth})` |
| URL | `apiOrigin + '/api/v1' + path`。`apiOrigin` 預設空字串（走同源 proxy），只有 `VITE_API_ORIGIN` 設為 HTTPS origin 才啟用跨站 |
| 路徑檢查 | path 必須以 `/` 開頭、不可 `//`；`role==='admin'` 若且唯若 path 以 `/admin/` 開頭，否則直接 throw `API 路徑與身分不相符`。所以會員前台無法誤呼叫 admin 端點 |
| Token | `sessionStorage['freshchef-modern.<role>.token']`；`auth:false` 時不帶 Authorization（登入、註冊、忘記/重設密碼、公開報價 `/shopping/prices`） |
| Body | `FormData` 原樣送出（頭像、辨識影像）；其他物件 `JSON.stringify` 並加 `Content-Type: application/json`；`cache:'no-store'` |
| 回應 | 解析信封，`success:true` 回 `data`；否則 throw `ApiError(message, status, requestId?)`；網路失敗 `status=0` |
| 401/403 | 若送出的 token 仍是目前 token：清除 token 並呼叫 `onUnauthorized(role)` 註冊的 handler（member.ts / admin.ts 回登入頁） |
| 包裝 | `inventory.ts:21` 以 `api = (path, opts) => request('member', path, opts)` 省略 role；`meal_plans.ts:11` 包一層把 `ApiError` 轉成純 `Error`（不顯示 request id） |

---

## 2. 各 router 端點表

欄位：Method | Path（不含 `/api/v1`）| operation_id | Handler | 主要 helper | DB 表 | 權限 | 前端呼叫者。權限 `公開`=無 token、`會員`=`Member`、`管理者`=`Admin`。

### 2.1 帳號與管理員（`backend/identity/router.py`，12 支，皆原契約）

共用：`identity/schemas.py`（Register/Login/...）、`kernel/ratelimit.py:27 rate()`（每 IP 5 倍額度、每身分 10 次/60 秒，admin 登入超限回 403）、`identity/service.py: audit()`（:38）、`issue()`（:15，簽 JWT 並寫 session）、`integrations/mail/smtp.py`（重設密碼寄信）。`household.api.create_default_settings` 是註冊時建預設家庭設定的唯一入口。

| Method | Path | operation_id | Handler | 主要 helper | DB 表 | 權限 | 前端 |
|---|---|---|---|---|---|---|---|
| POST | /auth/register | post_auth_register | identity/router.py:30 register | `generate_password_hash`；同交易呼叫 `household.api.create_default_settings` 建 `FamilySettings` | users, family_settings | 公開 | member.ts:118 authPage（#2） |
| POST | /auth/login | post_auth_login | identity/router.py:45 login | `rate()`、`check_hash()`（含 DUMMY_HASH 防時序）、`issue()` | users, user_sessions | 公開 | member.ts:112 authPage（#1） |
| POST | /auth/logout | post_auth_logout | identity/router.py:56 logout | 設 `active.revoked_at` | user_sessions | 會員 | member.ts:136 logout.onclick |
| POST | /auth/forgot-password | post_auth_forgot_password | identity/router.py:62 forgot_password | `rate(...,5)`、`smtp.smtp_config/send_reset`；回應文字固定，不洩漏信箱是否存在 | users, password_resets | 公開 | member.ts:121 authPage（#forgot） |
| POST | /auth/reset-password | post_auth_reset_password | identity/router.py:85 reset_password | `digest(token)` 比對；成功後 `revoke_all` 撤銷該會員所有 session 與重設 token | users, password_resets, user_sessions | 公開 | member.ts:123 authPage（#reset） |
| GET | /users/me | get_users_me | identity/router.py:102 me | `user_data()` | users | 會員 | member.ts:49 bootstrap、member.ts:114 登入後 |
| PATCH | /users/me | patch_users_me | identity/router.py:108 update_me | 僅改 `display_name` | users | 會員 | member.ts:133 profile |
| PATCH | /users/me/password | patch_users_me_password | identity/router.py:116 change_password | `check_hash()`，成功後 `revoke_all` 撤銷全部 session | users, user_sessions | 會員 | member.ts:135 profile |
| POST | /admin/login | post_admin_login | identity/router.py:125 admin_login | `rate(...,status=403)`、`audit()` 記成功/失敗 | admins, admin_sessions, admin_logs | 公開 | admin.ts:27 login |
| POST | /admin/logout | post_admin_logout | identity/router.py:144 admin_logout | `audit()` | admin_sessions, admin_logs | 管理者 | admin.ts:71 logout.onclick |
| GET | /admin/members | get_admin_members | identity/router.py:151 admin_members | `audit("members.list")` | users, admin_logs | 管理者 | admin.ts:33 readOnly（#members） |
| GET | /admin/logs | get_admin_logs | identity/router.py:160 admin_logs | 最近 500 筆；查詢本身也寫稽核 | admin_logs | 管理者 | admin.ts:34 readOnly（#logs） |

### 2.2 頭像（`backend/identity/avatar.py`）

此 router 沒有 prefix，路徑完整寫在 decorator。

| Method | Path | operation_id | Handler | 主要 helper | DB 表 | 權限 | 前端 |
|---|---|---|---|---|---|---|---|
| POST | /users/me/avatar | post_users_me_avatar | identity/avatar.py:63 upload | `encode_image()`（Pillow 重新編碼為 JPEG、最長邊 512、去 metadata、5 MiB、2000 萬像素上限）、`image_url()`（`AVATAR_PUBLIC_BASE_URL`）；檔案寫入 `AVATAR_DIRECTORY`（預設 `instance/avatars`） | users（avatar_url）+ 磁碟 | 會員 | member.ts:134 profile（FormData） |
| GET | /media/avatars/{filename} | （不在 schema） | identity/avatar.py:81 media | 檔名須符合 `[0-9a-f]{48}\.jpg`，且 DB 中必須有使用者指向該 URL；拒絕 symlink/reparse point；`no-store` | users | 公開 | 無 fetch；member.ts:128 以 `<img src>` 載入 |

### 2.3 庫存（`backend/inventory/interface/router.py`，11 支，皆原契約）

Router 只做授權、驗證與包裝回應，其餘分層：`application/use_cases.py`（`add_batch`、`estimate`、`consume`、`patch_batch`、`delete_batch`；呼叫者持有交易，use case 只 flush）-> `domain/`（`stock_batch.py: StockBatch` 聚合、`factory.py: register`、`expiry.py: expiry_status/estimate_expiry`、`ports.py`、`errors.py`、`events.py`）-> `infrastructure/`（`repository.py: SqlStockBatchRepository`、`mapper.py`、`models.py: Ingredient/IngredientCategory`、`read_queries.py: list_rows/cat_map/pending_shopping_count`、`food_knowledge_adapter.py`、`wiring.py: services(session)`）。回應由 `interface/presenters.py`（`serialize`、`single`、`many`、`sort_rows`）組出，schema 在 `interface/schemas.py`。同義詞與保存規則經 `food_knowledge.api` 取得，不直接碰 food_knowledge 內部。庫存狀態變更（`StockStatusChanged` event）在 `repository.save` 寫 `ingredient_usage_logs`。其他 context 要碰庫存只能走 `inventory/api.py`（`add_batch`、`remaining_batches`、`expiring_batches`、`labelled_batches`、`names_expiring_between`、`lock_batch`、`record_cooking_use`、`present`、`estimate_expiry`）。

| Method | Path | operation_id | Handler | 主要 helper | DB 表 | 權限 | 前端 |
|---|---|---|---|---|---|---|---|
| GET | /dashboard | get_dashboard | inventory/interface/router.py:23 dashboard | `list_rows`、`expiry_status`、`cat_map`、`presenters.serialize`；`pending_shopping_count` 以 raw SQL 數待買項目（程式內標註待改走 shopping.api） | ingredients, ingredient_categories, food_categories, shopping_items | 會員 | dashboard.ts:37 show |
| GET | /ingredients | get_ingredients | inventory/interface/router.py:38 ingredients | `list_rows`、`presenters.serialize`、`presenters.sort_rows`；query: days/status/category_id/keyword/storage/sort_by/order/include_depleted | ingredients, ingredient_categories, food_categories | 會員 | inventory.ts:67 list（`listQuery`）、dashboard.ts:44、recipes.ts:226/378/420 |
| POST | /ingredients | post_ingredients | inventory/interface/router.py:54 create | `use_cases.add_batch` -> `factory.register`（別名合併、預設購買日與保存方式、`estimate_expiry`、`check_references`）-> `repo.add` | ingredients, ingredient_categories；讀 food_catalog, food_categories | 會員 | inventory.ts:260 editor 表單送出 |
| GET | /ingredients/expiring | get_ingredients_expiring | inventory/interface/router.py:63 expiring | `expiry_status` 過濾 | ingredients, ingredient_categories | 會員 | inventory.ts:67 list（`expiring` 模式，#4/expiring） |
| GET | /ingredients/categories | get_ingredients_categories | inventory/interface/router.py:73 categories | `food_knowledge.api.list_categories`；`scope=recognition` 時只回 `OFFICIAL_CATEGORIES`（food_knowledge/domain/reference_lists.py）五類 | food_categories | 會員 | inventory.ts:53 `categoriesFor`、photo-intake.ts:119 openPhotoIntake |
| GET | /ingredients/catalog | get_ingredients_catalog | inventory/interface/router.py:79 catalog | `food_knowledge.api.search_catalog`（`canonical` 正規化關鍵字） | food_catalog, food_catalog_categories, food_categories | 會員 | inventory.ts:163 editor 名稱搜尋 |
| POST | /ingredients/estimate-expiry | post_ingredients_estimate_expiry | inventory/interface/router.py:87 estimate | `use_cases.estimate` -> `domain/expiry.py: estimate_expiry`（規則資料 `backend/data/storage_rules.json` 由 food_knowledge 載入，不查 DB） | 無 | 會員 | inventory.ts:194、photo-intake.ts:76 fetchEstimate、shopping_actions.ts:54 |
| GET | /ingredients/{id} | get_ingredients_id | inventory/interface/router.py:97 detail | `services(s).repo.get`（找不到丟 `BatchNotFound` -> 404）、`presenters.single` | ingredients, ingredient_categories | 會員 | inventory.ts:85 editor、inventory.ts:270 detail |
| PATCH | /ingredients/{id} | patch_ingredients_id | inventory/interface/router.py:106 patch | `use_cases.patch_batch`：`repo.get(for_update)`、`check_references`、`StockBatch.change_status/edit/replace_categories`（已用完不可復原）、`repo.save` | ingredients, ingredient_categories, ingredient_usage_logs；讀 food_catalog, food_categories | 會員 | inventory.ts:260 editor |
| DELETE | /ingredients/{id} | delete_ingredients_id | inventory/interface/router.py:114 remove | `use_cases.delete_batch` -> `StockBatch.discard`（軟刪除 `deleted_at`） | ingredients | 會員 | inventory.ts:281 detail |
| POST | /ingredients/{id}/consume | post_ingredients_id_consume | inventory/interface/router.py:121 consume | `use_cases.consume` -> `StockBatch.change_status`；event 轉成 `ingredient_usage_logs` | ingredients, ingredient_usage_logs | 會員 | inventory.ts:276 detail |

### 2.4 照片辨識與入庫（`backend/intake/interface/router.py`，2 支）

`POST /ingredients/recognize` 的 operation_id 與原契約相同，但 OpenAPI 描述由 `W2_M2_API.yaml` 在 `main.py:105 openapi()` 覆寫。`POST /ingredients/photo-intake` 是契約之後新增的擴充端點，原本屬於庫存 router，現在歸 intake（辨識確認後才入庫），入庫仍呼叫 `inventory.api.add_batch`。`backend/m2/team_recognition.py: create_router()` 是 M2 團隊獨立宿主的 router 工廠，**主程式不使用**（只有 `m2/tests/mock_host.py:43` 引用），不計入本文端點。

| Method | Path | operation_id | Handler | 主要 helper | DB 表 | 權限 | 前端 |
|---|---|---|---|---|---|---|---|
| POST | /ingredients/recognize?mode=food\|receipt | post_ingredients_recognize | intake/interface/router.py:62 recognize（async） -> `process()` :45 | 先限制 multipart 大小 (`infrastructure/image_rules.py: MAX_FILE`)；`m2/team_recognition.process_food()` 驗影像；服務為 `app.state.m2_food`（`infrastructure/m2_acl.py: build_service()` 組出，呼叫 `m2/gemini_e_core.infer()` 打 Gemini）；只有 `consent=1` 且服務可計費時才經 `within_quota()` :39 -> `infrastructure/quota.py: reserve()` 扣每日額度（每會員 20、全站 500，可由 `M2_DAILY_*_LIMIT` 改）；`category_projection.project_recognition()` 投影成五類；`save_food_evidence()` :29 寫 `ocr_records`；結果只是候選，不自動入庫 | gemini_usage, ocr_records；讀 food_catalog, food_catalog_categories, food_categories（`food_knowledge.api.find_catalog_entry`） | 會員 | recognition.ts:239 results（`#5/recognize`） |
| POST | /ingredients/photo-intake | post_ingredients_photo_intake | intake/interface/router.py:93 photo_intake | 逐筆 `inventory.api.add_batch(estimate_missing=...)`，`review_pending=True`；`inventory.api.present` 組回應；整頁同一交易 | ingredients, ingredient_categories；讀 food_catalog, food_categories | 會員 | photo-intake.ts:157 render |

### 2.5 家庭與廚具

#### 家庭（`backend/household/router.py`，6 支）

共用：`household/schemas.py`（`KINDS`：allergens/avoid_foods/dislikes -> `member_food_restrictions.kind`）、`owned_member()` :15、`member_rows()` :21、`replace_lists()` :35。其他 context 讀家庭資料經 `household/api.py`（`restrictions_for`、`active_tools`、`owned_tool_ids`、`owned_tool_names`、`tool_names`、`create_default_settings`）。

| Method | Path | operation_id | Handler | 主要 helper | DB 表 | 權限 | 前端 |
|---|---|---|---|---|---|---|---|
| GET | /family/members | get_family_members | household/router.py:49 list_members | `member_rows` | family_members, member_food_restrictions | 會員 | household.ts:47 show、recipes.ts:227 setup |
| POST | /family/members | post_family_members | household/router.py:54 create_member | `replace_lists` | family_members, member_food_restrictions | 會員 | household.ts:66 |
| PATCH | /family/members/{id} | patch_family_members_id | household/router.py:63 patch_member | `owned_member`、`replace_lists`（未提供欄位不動，`[]` 清空） | 同上 | 會員 | household.ts:66 |
| DELETE | /family/members/{id} | delete_family_members_id | household/router.py:74 delete_member | `owned_member` | 同上 | 會員 | household.ts:77 |
| GET | /family/settings | get_family_settings | household/router.py:83 get_settings | 預設 servings=2 | family_settings | 會員 | household.ts:46 show、dashboard.ts:38、recipes.ts:227 |
| PUT | /family/settings | put_family_settings | household/router.py:89 put_settings | | family_settings | 會員 | household.ts:57 show |

#### 廚具（`backend/household/kitchenware.py`，會員 2 支，管理者見 2.7）

| Method | Path | operation_id | Handler | 主要 helper | DB 表 | 權限 | 前端 |
|---|---|---|---|---|---|---|---|
| GET | /kitchenware | operation_API_022 | household/kitchenware.py:29 tools | outer join 標出 `owned`；query: q/owned | kitchenware_catalog, user_kitchenware | 會員 | member.ts:143 toolsPage、recipes.ts:226 setup |
| PUT | /kitchenware/{id}/ownership | operation_API_054 | household/kitchenware.py:39 ownership | `find(active=True)`；`ON CONFLICT DO NOTHING` / delete | user_kitchenware, kitchenware_catalog | 會員 | member.ts:147 toolsPage |

### 2.6 通知（`backend/notifications/router.py`，3 支）

通知在讀取時生成：`GET /notifications` 經 `inventory.api.expiring_batches` 取得到期批次，以 `ON CONFLICT DO NOTHING` 寫入 `notifications`，再查出仍有效者。規則在 `notifications/rules.py`，schema 在 `notifications/schemas.py`。

| Method | Path | operation_id | Handler | 主要 helper | DB 表 | 權限 | 前端 |
|---|---|---|---|---|---|---|---|
| GET | /notifications | get_notifications | notifications/router.py:24 list_notifications | `inventory.api.expiring_batches`、`rules.notification_type/notification_message`、`kernel/clock.today_tw`；query: days/unread_only | ingredients（經 inventory.api）、notifications | 會員 | notifications.ts:16 show（`notificationQuery`） |
| PATCH | /notifications/{id} | patch_notifications_id | notifications/router.py:50 mark_read | | notifications | 會員 | notifications.ts:42 show |
| POST | /notifications/read-all | post_notifications_read_all | notifications/router.py:58 read_all | | notifications | 會員 | notifications.ts:41 show |

### 2.7 主檔（後台維護：食材分類 `backend/food_knowledge/interface/admin_router.py` 4 支 + 廚具 `backend/household/kitchenware.py` 4 支；報價見 2.10）

兩個檔案各自有一份 `find()`/`list_master()`/`mutate()`/`master_data()`（程式註解：刻意重複，不為了二十行共用而耦合兩個 context），共用 `kernel/schemas.py: MasterCreate/MasterPatch`。皆寫 `admin_logs`（經 `identity.api.audit`，含 before/after JSON）；停用是 `active=false`，不刪列；名稱唯一衝突回 409。前端 `admin.ts` 用 `'/admin/'+page` 動態組路徑（page 為 `categories` 或 `tools`），故同一行對應 admin.ts:43/51/60。

| Method | Path | operation_id | Handler | 主要 helper | DB 表 | 權限 | 前端 |
|---|---|---|---|---|---|---|---|
| GET | /admin/categories | get_admin_categories | food_knowledge/interface/admin_router.py:50 list_categories | `list_master` | food_categories, admin_logs | 管理者 | admin.ts:43 master（#categories） |
| POST | /admin/categories | post_admin_categories | food_knowledge/interface/admin_router.py:53 create_category | `mutate` | food_categories, admin_logs | 管理者 | admin.ts:60 master |
| PATCH | /admin/categories/{id} | patch_admin_categories_id | food_knowledge/interface/admin_router.py:56 patch_category | `mutate` | 同上 | 管理者 | admin.ts:60 master、admin.ts:51（重新啟用） |
| DELETE | /admin/categories/{id} | delete_admin_categories_id | food_knowledge/interface/admin_router.py:59 disable_category | `mutate(active=False)`；回 message | 同上 | 管理者 | admin.ts:51 master |
| GET | /admin/tools | operation_API_055 | household/kitchenware.py:72 list_tools | `list_master` | kitchenware_catalog, admin_logs | 管理者 | admin.ts:43 master（#tools） |
| POST | /admin/tools | operation_API_056 | household/kitchenware.py:75 create_tool | `mutate` | 同上 | 管理者 | admin.ts:60 master |
| PATCH | /admin/tools/{id} | operation_API_057 | household/kitchenware.py:78 patch_tool | `mutate` | 同上 | 管理者 | admin.ts:60、admin.ts:51 |
| DELETE | /admin/tools/{id} | operation_API_058 | household/kitchenware.py:81 disable_tool | `mutate(active=False)`；回完整主檔而非 message | 同上 | 管理者 | admin.ts:51 master |

### 2.8 食譜（`backend/recipes/interface/router.py`，8 支）

分層：`interface/router.py`（handler 與編排）、`interface/schemas.py`、`application/`（`rules.py` 純規則、`chat.py` 對話解析、`rerank.py` LLM 重排、`translate.py`、`preferences.py` 偏好、`chat_settings.py`）、`infrastructure/`（`models.py`、`rating_store.py` 評價讀寫、`mealdb_source.py`、`web_recipes.py`、`library.py`）。其他 context 只能走 `recipes/api.py`（`missing_ingredients`、`catalog_entries`、`catalog_entry`、`rating_rows`、`catalog_rows`、`snapshot`、`save_recipe`、`owned_recipe`、`profile_for`、`rating_for`、`save_rating` 等）。

核心 helper（同檔）：`snapshot()` :50（讀庫存/廚具/限制，庫存經 `inventory.api.remaining_batches`、廚具與限制經 `household.api`）、`candidates_for()` :95（`rules.catalog_recipes` 篩候選 + `finish()` :451 內呼叫 `rank_recipes` 排序）、`run()` :265（候選 -> `rerank.choose` -> `translate` -> `refresh()` :210 重新驗證 -> `store_rows()` :478）、`save_recipe()` :61、`details()` :532、`owned_recipe()` :484；LLM 由 `integrations/llm/client.py: get_llm_client()`（先 Gemini 再本機 Ollama/Qwen）注入；外部食譜來源 `infrastructure/mealdb_source.py`（TheMealDB）、`infrastructure/web_recipes.py`（AI 上網找）、`infrastructure/library.py: save_web_recipes()`（寫回 `recipe_catalog`）。外部查詢與 LLM 呼叫都不佔住 DB 交易（`run()` 內分兩段 `authorized`）。

| Method | Path | operation_id | Handler | 主要 helper | DB 表 | 權限 | 前端 |
|---|---|---|---|---|---|---|---|
| POST | /recipes/recommendations | post_recipes_recommendations | recipes/interface/router.py recommend | `request_data`、`general_external`、`run`、`rerank.choose`、`rules.rank_recipes`、`food_knowledge.api.diets`、`save_web_recipes` | ingredients, kitchenware_catalog, user_kitchenware, family_members, member_food_restrictions, recipe_catalog, recipe_ratings；寫 recipe_recommendations, recipes, recipe_ingredients, recipe_steps, recipe_kitchenware | 會員 | recipes.ts:295 setup 表單、recipes.ts:365 more（「換一批」，用 `last.path`） |
| POST | /recipes/chat | post_recipes_chat | recipes/interface/router.py chat | `chat.parse/rule_wish/chooser`、`chat_settings.settings/describe`、`diets.resolve`、`run`；解析失敗退回規則 | 同上 | 會員 | recipes.ts:263 send |
| GET | /recipe-catalog | get_recipe_catalog | recipes/interface/router.py catalog | `rating_store.profile_for`、`preferences.catalog_key`；query: cuisine/limit/offset/q | recipe_catalog, recipe_ratings | 會員 | recipes.ts:332 catalog（#8/catalog） |
| PUT | /recipe-catalog/{id}/rating | put_recipe_catalog_rating | recipes/interface/router.py rate_catalog | 首次評價先 `save_recipe` 建快照，再 `rating_store.save_rating` | recipe_catalog, recipes*, recipe_ratings | 會員 | ratings.ts:34（`ratingWidget`，recipes.ts:328、meal_plans.ts:116） |
| GET | /recipes/history | get_recipes_history | recipes/interface/router.py history | `details`；評價與已完成紀錄合併為料理日記 | recipe_ratings, recipes*, cooking_history | 會員 | recipes.ts:435 history（#21） |
| PUT | /recipes/{id}/rating | put_recipe_rating | recipes/interface/router.py rate_recipe | `save_rating` | recipes*, recipe_ratings | 會員 | ratings.ts:34（recipes.ts:357、383） |
| GET | /recipes/{id} | get_recipes_id | recipes/interface/router.py detail | `details`（含 `missing_kitchenware`、`preference_key`） | recipes, recipe_ingredients, recipe_steps, recipe_kitchenware, recipe_recommendations | 會員 | recipes.ts:376 detail、recipes.ts:396 finish |
| POST | /recipes/{id}/complete | post_recipes_id_complete | recipes/interface/router.py complete | `rules.completion_hash`（`request_id` 冪等，內容不同回 409）、`rules.conflict`（過敏檢查）、`inventory.api.lock_batch` 與 `record_cooking_use`（改庫存狀態並寫 `ingredient_usage_logs`）、`inventory.api.present` | cooking_history, ingredients, ingredient_usage_logs | 會員 | recipes.ts:407 finish |

### 2.9 週菜單（`backend/meal_planning/interface/router.py` 5 支 + `backend/meal_planning/interface/draft_router.py` 5 支）

兩個檔案掛在同一個 router：`router.py` 為舊式「預算計畫」與評價；`draft_router.py`（`router = APIRouter()`，路徑經 `router.py:141 include_router(weekly_router)` 繼承 `/api/v1`）為 W2「草稿 -> 簽章 -> 確認」流程，**沒有 operation_id**，也不在 `check_structure.py` 與 `api_extensions.md` 登記。**週菜單草稿相關端點（`/meal-plans/draft|swap|confirm`、`/meal-plans/week/{start}`、`GET /meal-plans`）全部在 `draft_router.py`。**

草稿流程：`/meal-plans/draft` 不寫 DB，回 `snapshot`（JSON，30 分鐘有效）+ `signature`（`signature()` :61 = `HMAC-SHA256(JWT_SECRET_KEY, "m6-draft:"+snapshot)`）；`swap`/`confirm` 以 `verified()` :173 驗章、驗 `user_id` 與過期。規則在 `application/planner.py: build_plan()` :92（預算、庫存抵扣、報價；`legacy_catalog` 有值時走 `build_legacy_plan` :232）、`application/catalog.py`（食譜庫與份量換算，`load_catalog` :103）、`application/stock.py: fridge()` :11、`application/preferences.py: weekly_profile()` :16、`application/search.py`（七餐搜尋）；報價來源 `draft_router.py: price_inputs()` :104（`M6_MARKET_CACHE` 啟用時改讀 `pricing.api.live_prices` 賣場快取）。跨 context 只用 `inventory.api`、`household.api`、`recipes.api`、`pricing.api`、`shopping.api`。

| Method | Path | operation_id | Handler | 主要 helper | DB 表 | 權限 | 前端 |
|---|---|---|---|---|---|---|---|
| POST | /meal-plans | post_meal_plans | meal_planning/interface/router.py:57 create | `build_plan(舊流程)`、`pricing.api.get_offers`、`recipes.api.catalog_rows`、`draft_router.trim_plan_history`；報價完整複製進 JSONB | weekly_meal_plans；讀 price_comparisons, recipe_catalog, user_kitchenware, recipe_ratings | 會員 | 無（前端已改走 draft/confirm；僅 tests、e2e、Postman 使用） |
| POST | /meal-plans/preference-preview | post_meal_plan_preference_preview | meal_planning/interface/router.py:94 preference_preview | `build_preference_preview`（純規則，不估價、不建立計畫） | recipe_catalog, ingredients, user_kitchenware, family_members, member_food_restrictions, recipe_ratings | 會員 | meal_plans.ts:167 planning |
| GET | /meal-plans/{id} | get_meal_plans_id_ | meal_planning/interface/router.py:105 get | `owned`、`serialize`、`rated_day`（補 `preference_key`，舊快照會讀 recipe_catalog） | weekly_meal_plans, recipe_ratings | 會員 | meal_plans.ts:153/180 planning、meal_plans.ts:243 weeklyShopping |
| POST | /meal-plans/{id}/shopping | post_meal_plans_id_shopping | meal_planning/interface/router.py:109 to_shopping | 只接受計畫內 `purchases` 的 (name, unit)；`shopping.api.merge_pending` | weekly_meal_plans, shopping_items | 會員 | meal_plans.ts:250 weeklyShopping（#17/&lt;id&gt;） |
| PUT | /meal-plans/{id}/days/{day}/rating | put_meal_plan_day_rating | meal_planning/interface/router.py:119 rate_day | `rated_day`、`recipes.api.save_recipe`、`recipes.api.save_rating` | weekly_meal_plans, recipes*, recipe_ratings | 會員 | ratings.ts:34（meal_plans.ts:128 `ratingWidget`） |
| POST | /meal-plans/draft | （無） | meal_planning/interface/draft_router.py:115 draft | `price_inputs`、`fridge`、`weekly_profile`、`build_plan`、`arrange` :70（可選 LLM 排順序，`integrations/llm/client.get_llm_client`）、`preview()` :166 簽章；預算不足回 422 `LOW_BUDGET` | 只讀 user_kitchenware, ingredients, price_comparisons, recipe_catalog, recipe_ratings | 會員 | meal_plans.ts:200 planning |
| POST | /meal-plans/swap | （無） | meal_planning/interface/draft_router.py:187 swap | `verified`、`build_plan(swap_day=...)`；失敗保留原草稿（422 `NO_SWAP`） | 只讀，同 draft | 會員 | meal_plans.ts:215 |
| POST | /meal-plans/confirm | （無） | meal_planning/interface/draft_router.py:230 confirm | `verified`；以 `draft_signature` 冪等；`blocked()`/`saved_day_conflicts()` 再驗；`trim_plan_history` :218（每人最多 30 筆） | weekly_meal_plans, weekly_meal_plan_days | 會員 | meal_plans.ts:227 |
| GET | /meal-plans/week/{start} | （無） | meal_planning/interface/draft_router.py:254 by_week | 回該週最新計畫 id | weekly_meal_plans | 會員 | 無 |
| GET | /meal-plans | （無） | meal_planning/interface/draft_router.py:262 history | 最近 30 筆摘要 | weekly_meal_plans | 會員 | meal_plans.ts:149 planning |

### 2.10 採買（`shopping/router.py` 5 支 + `shopping/actions.py` 4 支）與報價比價（`pricing/interface/router.py` 3 支）

`shopping/router.py: merge_pending()` :51：以 `food_knowledge.api.canonical` 名稱 + 單位為 key，取最大需求，不累加、不動已勾選項目（被 `from-recipe`、`meal-plans/{id}/shopping`、`repurchase` 共用；其他 context 經 `shopping/api.py` 取得）。`pricing/infrastructure/live_markets.py: compare_cached()` :410 為 15 分鐘行程內快取（上限 200 筆），只有 cache miss 才經 `before_fetch` 呼叫 `rate()`（每會員 20 次/分，`shopping/actions.py: limited_compare()` :22），並實際爬五家賣場（含 Playwright/Chromium 渲染 Costco）；此端點不寫 DB。

| Method | Path | operation_id | Handler | 主要 helper | DB 表 | 權限 | 前端 |
|---|---|---|---|---|---|---|---|
| GET | /shopping/items | get_shopping_items | shopping/router.py:28 list_items | `shopping_list` | shopping_items | 會員 | shopping.ts:48 show、market.ts:146 loadItems |
| POST | /shopping/items | post_shopping_items | shopping/router.py:32 create_item | `shopping/schemas.py: ShoppingInput` | shopping_items | 會員 | shopping.ts:62 show |
| PATCH | /shopping/items/{id} | patch_shopping_items_id | shopping/router.py:38 patch_item | `owned`（鎖列） | shopping_items | 會員 | shopping.ts:61、shopping.ts:95（勾選） |
| DELETE | /shopping/items/{id} | delete_shopping_items_id | shopping/router.py:47 delete_item | `owned` | shopping_items | 會員 | shopping.ts:101 |
| POST | /shopping/from-recipe | post_shopping_from_recipe | shopping/router.py:71 from_recipe | 只接受該食譜 `available=false` 的 (name, unit)（`recipes.api.missing_ingredients`）；`merge_pending` | recipes, recipe_ingredients, shopping_items | 會員 | recipes.ts:387 detail |
| POST | /shopping/repurchase | m7_repurchase | shopping/actions.py:28 repurchase | `merge_pending`（`checked` 必須 false） | shopping_items | 會員 | shopping_actions.ts:21 |
| GET | /shopping/live-prices?keyword= | m7_price_search | shopping/actions.py:37 search_prices | `limited_compare` -> `pricing.api.compare_cached`；`Cache-Control: no-store` | 無（只驗 session） | 會員 | market.ts:109 show |
| GET | /shopping/items/{id}/live-prices | m7_live_prices | shopping/actions.py:45 live_prices | 同上，關鍵字取自採買項目名稱；外部 I/O 前先釋放 DB 交易 | shopping_items | 會員 | 無 |
| POST | /shopping/restock | m7_restock | shopping/actions.py:55 restock | 驗項目全為本人且已勾選；`inventory.api.add_batch(source="shopping_restock")`；刪除已入庫的採買列 | shopping_items, ingredients, ingredient_categories | 會員 | shopping_actions.ts:85 |
| GET | /shopping/prices | get_shopping_prices | pricing/interface/router.py:21 public_prices | `pricing/domain/quotes.py: filter_values`、`infrastructure/repository.py: get_offers`；**公開無需 token**；DB 連線失敗回 503 | price_comparisons | 公開 | market.ts:171 product（`priceQuery()`，`auth:false`） |
| GET | /admin/price-offers | get_admin_price_offers | pricing/interface/router.py:29 admin_list | `get_offers`、`audit` | price_comparisons, admin_logs | 管理者 | admin_prices.ts:95、:121 |
| PUT | /admin/price-offers | put_admin_price_offers | pricing/interface/router.py:36 admin_replace | `LOCK TABLE price_comparisons`（SHARE ROW EXCLUSIVE）、只整批覆蓋 `source_type='demo'`、`pricing/domain/admin_rules.py: replacement_detail` 寫稽核 | price_comparisons, admin_logs | 管理者 | admin_prices.ts:99 |

### 2.11 營養（`backend/nutrition/router.py`，1 支）

| Method | Path | operation_id | Handler | 主要 helper | DB 表 | 權限 | 前端 |
|---|---|---|---|---|---|---|---|
| GET | /nutrition?q= | operation_API_053 | nutrition/router.py:16 lookup | `nutrition/rules.py: query_text/result_rows`；未匯入官方資料回 503 | food_nutrition | 會員 | nutrition.ts:21 show（`nutritionQuery()`，#15） |

### 2.12 營運端點（`backend/ops/router.py`，4 支，`include_in_schema=False`，不在 OpenAPI）

| Method | Path | operation_id | Handler | 主要 helper | DB 表 | 權限 | 前端 |
|---|---|---|---|---|---|---|---|
| GET | /health | （無） | ops/router.py:87 health | `ready_response` -> `DatabaseProbe.check()`（獨立連線、5 秒快取、只讀；確認 `alembic_version` 等於 `alembic/versions` head，`expected_revisions()` :28） | alembic_version | 公開 | 無（nginx/compose healthcheck、`deploy/docker_runtime.py health`） |
| GET | /health/live | （無） | ops/router.py:93 live | 只代表程序存活 | 無 | 公開 | 無 |
| GET | /health/ready | （無） | ops/router.py:99 ready | 同 /health | alembic_version | 公開 | 無 |
| GET | /admin/system-status | （無） | ops/router.py:125 system_status | `app.state.monitor.snapshot()`、`DatabaseProbe`、`service_config()`（只檢查 `integrations/llm/openai_compat` 與 `integrations/mail/smtp` 的設定，不寄信、不呼叫 AI） | alembic_version | 管理者 | admin_status.ts:32 show（#status） |

### 2.13 非 API 路由（`backend/main.py` 與框架預設）

| Method | Path | Handler | 說明 | 前端 |
|---|---|---|---|---|
| GET | /openapi.yaml | main.py:100 original_contract | 回傳原始 `docs/FreshChef_API_V1.3.5.yaml`（`FileResponse`） | 無 |
| GET | /openapi.json | `app.openapi` 被 `main.py:105 openapi()` 取代 | 以原 YAML 為底，只保留「程式已實作」的 path/method，並合併 `W2_M2_API.yaml`、`W2_PHOTO_INTAKE_API.yaml` | 無 |
| GET | /docs、/docs/oauth2-redirect、/redoc | FastAPI 預設 | Swagger UI / ReDoc | 無 |
| GET | /media/avatars/{filename} | identity/avatar.py:81 | 見 2.2 | `<img>` |

---

## 3. 前端頁面 -> 後端 反查表

會員前台入口 `frontend/index.html` -> `src/member.ts`，路由為 `location.hash`（`#<頁碼>[/<子路徑>]`，`member.ts:62-89` 分派；`titles` 定義於 `member.ts:17`）。管理後台入口 `admin.html` -> `src/admin.ts`，hash 為 `members|categories|tools|prices|logs|status|login`。

### 3.1 會員前台

| Hash | 頁面 | 前端模組 | 呼叫的端點 |
|---|---|---|---|
| #1 | 登入 | member.ts authPage | POST /auth/login、GET /users/me |
| #2 | 註冊 | member.ts authPage | POST /auth/register |
| #forgot / #reset | 忘記/重設密碼 | member.ts authPage | POST /auth/forgot-password、POST /auth/reset-password |
| #3 | 首頁總覽 | dashboard.ts show | GET /dashboard、GET /family/settings、GET /ingredients |
| #4、#4/expiring | 我的冰箱 | inventory.ts list | GET /ingredients/categories、GET /ingredients（篩選）、GET /ingredients/expiring |
| #5、#5/&lt;id&gt; | 食材登記/編輯 | inventory.ts editor | GET /ingredients/categories、GET /ingredients/{id}、GET /ingredients/catalog、POST /ingredients/estimate-expiry、POST /ingredients、PATCH /ingredients/{id} |
| #5/recognize | 照片辨識 | recognition.ts + photo-intake.ts | POST /ingredients/recognize、GET /ingredients/categories?scope=recognition、POST /ingredients/estimate-expiry、POST /ingredients/photo-intake |
| #6/&lt;id&gt; | 食材詳細 | inventory.ts detail | GET /ingredients/categories、GET /ingredients/{id}、POST /ingredients/{id}/consume、DELETE /ingredients/{id} |
| #7 | 我的廚具 | member.ts toolsPage | GET /kitchenware、PUT /kitchenware/{id}/ownership |
| #8 | 智慧料理推薦 | recipes.ts setup | GET /ingredients、GET /kitchenware、GET /family/members、GET /family/settings、POST /recipes/chat、POST /recipes/recommendations |
| #8/catalog | 食譜資料庫 | recipes.ts catalog | GET /recipe-catalog、PUT /recipe-catalog/{id}/rating |
| #9 | 推薦結果 | recipes.ts setup(toResults) / more | POST /recipes/recommendations（`last.path` 可為 /recipes/chat）、PUT /recipes/{id}/rating |
| #10/&lt;id&gt; | 料理詳細 | recipes.ts detail | GET /recipes/{id}、GET /ingredients、POST /shopping/from-recipe、PUT /recipes/{id}/rating |
| #11/&lt;id&gt; | 料理完成確認 | recipes.ts finish | GET /recipes/{id}、GET /ingredients、POST /recipes/{id}/complete |
| #12 | 採買清單 | shopping.ts show + shopping_actions.ts | GET/POST /shopping/items、PATCH/DELETE /shopping/items/{id}、POST /shopping/repurchase、POST /shopping/restock、POST /ingredients/estimate-expiry |
| #13 | 賣場比價 | market.ts show | GET /shopping/live-prices、GET /shopping/items |
| #14/&lt;name&gt; | 商品詳細 | market.ts product | GET /shopping/prices（無 token） |
| #15 | 健康專區 | nutrition.ts show | GET /nutrition |
| #16、#16/&lt;id&gt; | 一週食譜規劃 | meal_plans.ts planning | GET /meal-plans、GET /meal-plans/{id}、POST /meal-plans/preference-preview、POST /meal-plans/draft、POST /meal-plans/swap、POST /meal-plans/confirm、PUT /meal-plans/{id}/days/{day}/rating、PUT /recipe-catalog/{id}/rating |
| #17/&lt;id&gt; | 一週食材採買 | meal_plans.ts weeklyShopping | GET /meal-plans/{id}、POST /meal-plans/{id}/shopping |
| #18 | 效期通知 | notifications.ts show | GET /notifications、PATCH /notifications/{id}、POST /notifications/read-all |
| #19 | 家庭成員 | household.ts show | GET/PUT /family/settings、GET/POST /family/members、PATCH/DELETE /family/members/{id} |
| #20 | 個人資料 | member.ts profile | PATCH /users/me、POST /users/me/avatar、PATCH /users/me/password、POST /auth/logout |
| #21 | 料理日記 | recipes.ts history | GET /recipes/history、PUT /recipes/{id}/rating |
| #22、#23 | 尚未遷移 | member.ts（顯示「此模組尚未遷移」） | 無 |

### 3.2 管理後台

| Hash | 頁面 | 前端模組 | 呼叫的端點 |
|---|---|---|---|
| #login | 管理者登入 | admin.ts login | POST /admin/login |
| #members | 註冊會員 | admin.ts readOnly | GET /admin/members |
| #logs | 操作稽核 | admin.ts readOnly | GET /admin/logs |
| #categories | 食材分類 | admin.ts master | GET/POST /admin/categories、PATCH/DELETE /admin/categories/{id} |
| #tools | 廚具主檔 | admin.ts master | GET/POST /admin/tools、PATCH/DELETE /admin/tools/{id} |
| #prices | 展示報價 | admin_prices.ts | GET /admin/price-offers、PUT /admin/price-offers |
| #status | 系統運行狀態 | admin_status.ts | GET /admin/system-status |
| 登出鈕 | | admin.ts:71 | POST /admin/logout |

---

## 4. 改一個功能要動哪些檔（依序）

固定規則：`docs/FreshChef_API_V1.3.5.yaml` 與 `database/mysql_*_reference.sql` 的 SHA256 被 `scripts/check_structure.py` 鎖定，**不可修改**；契約之外的變更一律寫進 `docs/api_extensions.md`。後端依賴方向由 `tests/test_layering.py` 把關：`kernel` 不依賴任何 context、`integrations` 只依賴 `kernel`、`domain/` 不 import fastapi/sqlalchemy/pydantic、context 之間只能經對方的 `api.py`、根目錄只准有 `main.py` 與 `models.py`。

### 4.1 食材（ingredient）新增一個欄位

先例：`0010_inventory_review.py`（`review_pending`）。欄位會沿著 ORM -> mapper -> 聚合 -> schema -> presenter 走一圈，漏一站就會「存得進去、讀不出來」。

1. `alembic/versions/00NN_<name>.py`：新 migration，`down_revision` 指向目前 head（現為 `0013`）；手寫 SQL，不要 autogenerate（`alembic/env.py` 註明 ORM 只涵蓋部分表）。
2. `backend/inventory/infrastructure/models.py: Ingredient`（:9）加欄位；`backend/models.py` 已匯入該類別，不用改。
3. `backend/inventory/infrastructure/mapper.py: FIELDS`（:6）加欄位名，ORM 列與聚合之間才會互相複製。
4. `backend/inventory/domain/stock_batch.py: StockBatch`（:27）加欄位（dataclass，需有預設值）；若允許 PATCH 修改，再加進 `EDITABLE`（:22）。有預設值、推算或不變條件，改 `domain/factory.py: register` 或 `StockBatch` 的方法。
5. `backend/inventory/interface/schemas.py: IngredientFields`（:15，`IngredientCreate`/`IngredientPatch` 繼承）加欄位與驗證；照片入庫的單筆資料另在 `backend/intake/interface/schemas.py: PhotoIntakeItem`。
6. `backend/inventory/interface/presenters.py: COLUMNS`（:8）加欄位名，`serialize()` 才會輸出。若 PATCH 有特殊處理，改 `application/use_cases.py: patch_batch`。
7. `backend/main.py: openapi()`（:105）：契約 YAML 不能改，所以新欄位要像 `shelf_life`、`review_pending` 一樣在這裡補進 `Ingredient`/`IngredientCreate`/`IngredientUpdate` schema。
8. `scripts/check_structure.py: FIELD_EXTENSIONS` 已涵蓋 `/ingredients` 系列；`docs/api_extensions.md` 補欄位說明。
9. 前端：`frontend/src/inventory.ts`（`Ingredient` 型別、editor 表單、detail 顯示）；若照片入庫也要填，再改 `photo-intake.ts`。
10. 測試：`tests/test_inventory_schemas.py`、`tests/test_inventory_domain.py`、`tests/test_pg_inventory.py`；不要改 `database/001_schema.sql`：`check_structure.py` 斷言它的 29 張表欄位與 `mysql_schema_reference.sql` 完全一致，欄位變更只走 alembic migration。其他 context 若要讀新欄位，經 `backend/inventory/api.py` 暴露，不可直接 import ORM。

### 4.2 新增一個端點

1. 決定歸屬 context（地圖見 [data-flow.md](data-flow.md#42-bounded-context-地圖) 的「Bounded context 地圖」）。有 domain/application 分層的 context（inventory、recipes、meal_planning、pricing、food_knowledge、intake）放 `backend/<context>/interface/router.py`；平鋪的 context（identity、household、shopping、nutrition、notifications、ops）放 `backend/<context>/router.py`。新 context 則建含 `__init__.py` 的套件，並在 `backend/main.py` import 後 `app.include_router(...)`（`:57-71`）。固定字串路徑須在 `/{id}` 之前註冊。
2. Pydantic schema：`backend/<context>/schemas.py`（或 `interface/schemas.py`）；共用基底與會員查詢參數用 `kernel/schemas.py`（`StrictBody`）與 `kernel/deps.py`（`Member`/`Admin`/`Ident`/`days_value`）。
3. 業務規則放該 context 的 `domain/`、`application/` 或 `rules.py`（純函式、可離線測試），handler 只做 `authorized()` + 呼叫 + `ok()`。要讀別的 context 的資料，import 對方的 `api.py`；對方沒有就在對方 `api.py` 補一個函式，不要伸手拿它的 ORM。
4. 若動 DB：該 context 的 `models.py`（或 `infrastructure/models.py`）+ 在 `backend/models.py` 登記 + 新 migration（見 4.6）。
5. 加 `operation_id`；不是原 60 項，必須登記進 `scripts/check_structure.py: EXTENSION_ROUTES`（含 operation_id，且不可與原契約重名），並在 `docs/api_extensions.md` 寫 `METHOD /api/v1/<path>`；否則 `check_structure.py` 會報「未登記的擴充端點」（它掃描整個 `backend/**/*.py` 裡名為 `router` 的 decorator，router 放在哪個子套件都會被找到）。營運端點（`include_in_schema=False`、無 operation_id）不需登記。
6. 前端：在對應 `frontend/src/<page>.ts` 呼叫 `api('member', '/path')`（admin 路徑須以 `/admin/` 開頭並用 `'admin'` role，`api.ts` 會檢查）。
7. 測試：`tests/test_api.py`（端點清單與 openapi）、`tests/test_layering.py`（跨 context 匯入規則）、對應 `tests/test_pg_*.py`；Postman 集合只涵蓋原 60 項。

### 4.3 改推薦排序

1. 規則排序：`backend/recipes/domain/rules.py`（`rank_recipes` :410、`rank_group` :400、`spread` :429、`catalog_recipes` :297 的候選過濾）。
2. 偏好加權：`backend/recipes/application/preferences.py`（`PreferenceProfile` :79、`annotate` :100）與 `backend/recipes/infrastructure/rating_store.py`（評價讀寫）。
3. LLM 重排與理由：`backend/recipes/application/rerank.py`（`choose` :95、`build_context` :62、`rule_reason` :44）；提示詞版本 `PROMPT_VERSION`（:18）要一併更新；模型選擇在 `backend/integrations/llm/client.py`（`get_llm_client` :187）。
4. 候選池與外部補食譜：`backend/recipes/interface/router.py: candidates_for`（:95）、`CANDIDATE_LIMIT`（:75）、`finish`（:451）；對話式推薦另看 `backend/recipes/application/chat.py`、`chat_settings.py`。
5. 週菜單的排序獨立：`backend/meal_planning/domain/planner.py: build_plan`（:92）、`search.py: weekly_paths`（:54）、`backend/meal_planning/interface/draft_router.py: arrange`（:70）。
6. 測試：`tests/test_catalog_recommend.py`、`test_llm_recommend.py`、`test_recipe_preferences.py`、`test_pg_recipes.py`。前端通常不用動（回傳欄位不變時）。

### 4.4 換報價來源

三條互相獨立的路徑，先確認要改哪一條：

| 路徑 | 資料從哪來 | 要動的檔 |
|---|---|---|
| 資料庫報價（`/shopping/prices`、週菜單預設） | `price_comparisons` 表 | `backend/pricing/infrastructure/repository.py: get_offers`（:14）、`backend/pricing/domain/verified_import.py` + `scripts/import_verified_prices.py`（匯入）、`backend/pricing/domain/quotes.py`（欄位 `FIELDS`/篩選）、`backend/pricing/infrastructure/models.py: PriceComparison`；前端 `frontend/src/market_rules.ts`（`PriceOffer` 型別、`marketStores`）、`market.ts` |
| 即時比價（`/shopping/live-prices`） | `pricing/infrastructure/live_markets.py` 爬五家賣場 | `backend/pricing/infrastructure/live_markets.py`（`fetch` :266、`parse` :120、`listing_url` :206、`compare` :361、`compare_cached` :410、快取常數）、`backend/pricing/api.py`（對外出口）、`backend/shopping/actions.py`（限流常數 `LIVE_FETCHES_PER_MINUTE`）；前端 `market.ts` |
| 週菜單賣場快取（`M6_MARKET_CACHE`） | `pricing/infrastructure/price_cache.py: live_prices()` 背景刷新 | `backend/pricing/infrastructure/price_cache.py`（`live_prices` :174、`read_cache` :100）、`amis.py`（蔬菜行情）、`backend/meal_planning/interface/draft_router.py: price_inputs`（:104）；`backend/meal_planning/application/catalog.py`（品項與包裝對照） |

後台維護展示報價：`backend/pricing/interface/router.py: admin_replace`、`pricing/interface/schemas.py`、`pricing/domain/admin_rules.py`、前端 `admin_prices.ts`。測試：`test_pg_prices.py`、`test_verified_price_rules.py`、`test_shopping_live.py`、`test_live_price_guard.py`、`test_m6_cache.py`。

### 4.5 新增一個後台頁面

1. 後端端點：依 4.2，路徑必須是 `/admin/...`，依賴用 `Admin`，並以 `identity.api.audit()` 寫稽核（參考 `backend/household/kitchenware.py: list_master/mutate`）。若端點不屬原契約，登記 `EXTENSION_ROUTES`（營運類可用 `ops/router.py` 的 `include_in_schema=False` 模式）。
2. 前端新模組 `frontend/src/admin_<name>.ts`（參考 `admin_status.ts`：`createAdminX({root, active, go})` 回傳 `show(n)`）。
3. `frontend/src/admin.ts`：`names`（:9）加 `<hash>: 標題`（左側導覽由它產生），並在 `render()`（:69 附近的分派鏈）加一個分支呼叫新模組；`api()` 的 role 必須是 `'admin'`。
4. `frontend/admin.html` 通常不用改（導覽由 JS 產生）；`frontend/vite.config.ts` 的 `/api` proxy 已涵蓋。
5. 測試：`tests/test_api.py` 權限（會員 token 呼叫 admin 端點應 403）、`scripts/check_frontend.py` 靜態檢查。

### 4.6 新增一個 migration

1. 新增 `alembic/versions/00NN_<name>.py`：`revision = "00NN"`、`down_revision = "<目前 head>"`（現為 `"0013"`），`upgrade()`/`downgrade()` 用 `op.execute("...SQL...")` 手寫（參考 `0013_gemini_usage.py`）。
2. 同步 ORM：在擁有該表的 context 的 `models.py`（或 `infrastructure/models.py`）加類別，並在 `backend/models.py` 登記（`alembic/env.py` 不做 autogenerate，但腳本與測試靠 `import backend.models` 載入全部表）。
3. `backend/ops/router.py` 不用改：`expected_revisions()`（:28）自動讀 head，`/health/ready` 會在 DB 版本落後時回 503。
4. 部署：`deploy/docker_runtime.py migrate` 執行 `alembic upgrade head`；`scripts/schema_state.py`、`scripts/check_db.py` 驗證結構。
5. 若新表要匯出入或還原：`scripts/backup_restore.py`、`tests/test_backup_restore.py`；若有種子資料：`database/seed.sql` / `scripts/seed.py`。另外 `tests/test_models_equivalence.py` 比對 ORM 與 schema。
6. 測試用 PostgreSQL：`tests/test_pg_*.py` 與 `compose.test.yaml`。

---

## 5. 端點數量核對

### 5.1 以 router 統計（由 AST 讀 decorator 得出，與 `check_structure.py` 的掃描方式一致）

| Router 檔 | API 端點 | 原 60 項 | 已登記擴充 | 其他（未計入原 60 與擴充登記） |
|---|---|---|---|---|
| identity/router.py | 12 | 12 | 0 | 0 |
| identity/avatar.py | 1（另有非 API 的 /media/avatars） | 1 | 0 | 0 |
| inventory/interface/router.py | 11 | 11 | 0 | 0 |
| intake/interface/router.py | 2 | 1（recognize） | 1（photo-intake） | 0 |
| household/router.py | 6 | 6 | 0 | 0 |
| household/kitchenware.py | 6（會員 2 + 後台 4） | 6 | 0 | 0 |
| food_knowledge/interface/admin_router.py | 4（後台食材分類） | 4 | 0 | 0 |
| notifications/router.py | 3 | 3 | 0 | 0 |
| recipes/interface/router.py | 8 | 4 | 4（chat、GET /recipe-catalog、PUT /recipe-catalog/{id}/rating、PUT /recipes/{id}/rating） | 0 |
| meal_planning/interface/router.py | 5 | 3 | 2（preference-preview、day rating） | 0 |
| meal_planning/interface/draft_router.py（掛在 meal_plan router） | 5 | 0 | 0 | 5（無 operation_id） |
| shopping/router.py | 5 | 5 | 0 | 0 |
| shopping/actions.py | 4 | 0 | 4（repurchase、live-prices、items/{id}/live-prices、restock） | 0 |
| pricing/interface/router.py | 3 | 3 | 0 | 0 |
| nutrition/router.py | 1 | 1 | 0 | 0 |
| ops/router.py | 4 | 0 | 0 | 4（營運，不入契約） |
| **合計** | **80** | **60** | **11** | **9** |

和重構前的差異：庫存 router 少了 `photo-intake`（改計入 intake，與 `recognize` 同檔）；舊 masters 模組的 10 支拆成 `household/kitchenware.py`（會員 2 + 後台廚具 4）與 `food_knowledge/interface/admin_router.py`（後台食材分類 4）；舊 weekly 模組的 5 支改名為 `meal_planning/interface/draft_router.py`。總數 80、原 60、擴充 11、其他 9 都沒變。

非 API 路由另有 6 條：`/media/avatars/{filename}`、`/openapi.yaml`、`/openapi.json`、`/docs`、`/docs/oauth2-redirect`、`/redoc`（`tests/test_docker_deployment.py:69-70` 亦以此清單驗 nginx 代理）。

### 5.2 與 `scripts/check_structure.py` 對帳

- 原契約 `FreshChef_API_V1.3.5.yaml` 共 60 個 operationId，程式中 60/60 皆有對應的 `(path, method, operation_id)`，缺漏集合為空（`python scripts/check_structure.py` 實測 PASS）。
- `EXTENSION_ROUTES` 共 11 項，逐一對應：`/recipe-catalog` GET、`/recipes/chat` POST、`/ingredients/photo-intake` POST、`/recipes/{id}/rating` PUT、`/recipe-catalog/{id}/rating` PUT、`/meal-plans/{id}/days/{day}/rating` PUT、`/meal-plans/preference-preview` POST、`/shopping/repurchase` POST、`/shopping/live-prices` GET、`/shopping/items/{id}/live-prices` GET、`/shopping/restock` POST。依 router 為 intake 1、recipes 4、meal_planning/interface/router.py 2、shopping/actions.py 4，共 11。
- `FIELD_EXTENSIONS`（9 項）都是原 60 項端點增加選填欄位，不增加端點數。
- 營運端點 4 條（`/health`、`/health/live`、`/health/ready`、`/admin/system-status`）無 operation_id，被 `check_structure.py` 略過（該腳本只收有 `operation_id` 的 `router.*` decorator）。
- 發現：`draft_router.py` 的 5 條端點（`/meal-plans/draft|swap|confirm`、`/meal-plans/week/{start}`、`GET /meal-plans`）同樣無 operation_id，所以**既不在 60 項、不在 `EXTENSION_ROUTES`，`docs/api_extensions.md` 也沒有記載**，且不會出現在 `/openapi.json`（`main.py:105 openapi()` 只輸出原 YAML 中已實作的 path）。目前前端的週菜單主流程就依賴其中 4 條，建議補登記或補 operation_id。

### 5.3 沒有前端呼叫者的端點

| 端點 | 狀況 |
|---|---|
| POST /meal-plans | 前端週菜單已改走 draft/confirm，僅 `tests/`、`e2e/`、Postman 使用 |
| GET /meal-plans/week/{start} | 只有 `e2e/browser_fixture.py` 模擬，前端 `meal_plans.ts` 無呼叫 |
| GET /shopping/items/{id}/live-prices | 前端只用 `/shopping/live-prices?keyword=` |
| GET /health、/health/live、/health/ready | 由 nginx/compose/`deploy/docker_runtime.py health` 使用，非前端 |
| GET /openapi.yaml、/openapi.json、/docs、/redoc | 文件用途 |
| GET /media/avatars/{filename} | 以 `<img src>` 載入，不經 `api()` |

上表 API 端點只有 6 條（POST /meal-plans、GET /meal-plans/week/{start}、GET /shopping/items/{id}/live-prices、3 條 /health*）；其餘 74 條 API 端點（含 `/admin/*`、`/admin/system-status`）皆有至少一個前端呼叫點，見第 2、3 節。

### 5.4 權限分布

公開（無 token）：`/auth/register|login|forgot-password|reset-password`、`/admin/login`、`GET /shopping/prices`、`/health*`、`/media/avatars/*`。管理者：`/admin/logout|members|logs`、`/admin/categories*`（4，food_knowledge）、`/admin/tools*`（4，household）、`/admin/price-offers`（2，pricing）、`/admin/system-status`（ops），共 14 條（不含 `/admin/login`）。其餘皆為會員。
