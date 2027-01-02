# 4.9 後台管理與營運

> 文件控制：模組「後台」｜PRD 章節 §6.9（FR-AD-01 ～ FR-AD-08）、§5.2 US-AD-01、US-AD-02、§7 NFR｜來源：PRD 與程式碼（無原始功能筆記；營運端點設計見 `docs/operations/observability.md`）｜基準：分支 `docs/srs-features`，PRD 1.0 draft（2026-12-24）｜後端領域：`identity`（管理者帳號與稽核）、`food_knowledge`（食材分類主檔）、`household`（廚具主檔，PRD 歸 M1 通知／家庭，管理端點在此收錄）、`pricing`（展示報價）、`ops`（健康檢查與運行狀態）

## 4.9.1 說明與優先級

後台提供管理者維護系統的功能：獨立的管理者登入、查詢註冊會員、操作稽核、食材分類與廚具主檔維護、展示報價的整批維護，以及健康檢查與運行狀態。管理者與會員是完全分離的帳號與 session：會員 token 不能呼叫管理端點，管理者 token 也不能呼叫會員端點。管理者帳號沒有註冊端點，只能由維運人員以 `scripts/create_admin.py` 建立（PRD §4 Persona D、E）。

| 需求 | 優先級 | 狀態 |
|---|---|---|
| FR-AD-01 管理者登入與角色隔離 | P0 | 完成；管理者帳號由 `scripts/create_admin.py` 建立 |
| FR-AD-02 查詢註冊會員 | P0 | 完成 |
| FR-AD-03 管理者操作稽核 | P0 | 完成 |
| FR-AD-04 食材分類主檔 | P0 | 完成 |
| FR-AD-05 廚具主檔 | P0 | 完成 |
| FR-AD-06 展示報價維護 | P0 | 完成；原 YAML 標 BearerAuth、runtime 為管理者權限，Swagger 語意不一致（K03）；多管理員同時替換時最後提交生效（K09） |
| FR-AD-07 系統運行狀態 | P1 | 部分：統計在 process 內，重啟歸零，多副本不彙總 |
| FR-AD-08 健康檢查 | P0 | 完成 |

不在範圍：管理者停權、刪除或修改任意會員（原契約只提供會員查詢，PRD §3.2）；管理者帳號的建立、改密碼、刪除沒有 HTTP 端點。

## 4.9.2 使用情境與刺激／回應

| 編號 | 刺激 | 預期回應 | 關聯需求 |
|---|---|---|---|
| SC-AD-01 | 以正確管理者帳密登入 | 回 200 與 Bearer token（`expires_in` 3600）；寫入一筆 `login` `success` 稽核 | FR-AD-01、03 |
| SC-AD-02 | 以錯誤密碼或不存在的帳號登入 | 回 401 `UNAUTHORIZED`；寫入 `login` `failure` `invalid_credentials` | FR-AD-01、03 |
| SC-AD-03 | 同一管理者帳號名稱在 60 秒內嘗試登入超過 10 次 | 回 403 `FORBIDDEN`（不是 429）；寫入 `login` `failure` `rate_limited` | FR-AD-01、03 |
| SC-AD-04 | 會員 token 呼叫任一 `/admin/*` 端點 | 回 403 `FORBIDDEN` | FR-AD-01 |
| SC-AD-05 | 沒有 token 呼叫 `/admin/*` 端點 | 回 401 `UNAUTHORIZED` | FR-AD-01 |
| SC-AD-06 | 管理者 token 呼叫會員端點（如 `GET /users/me`） | 回 403 | FR-AD-01 |
| SC-AD-07 | 管理者登出後以同一 token 呼叫管理端點 | 回 401 | FR-AD-01 |
| SC-AD-08 | 管理者查詢註冊會員 | 回所有會員的 `id`、`name`、`email`、`created_at`、`last_login`，不含密碼雜湊 | FR-AD-02 |
| SC-AD-09 | 管理者查詢稽核紀錄 | 回最近 500 筆，最新在前；本次查詢也出現在其中 | FR-AD-03 |
| SC-AD-10 | 管理者新增已存在（含已停用、大小寫不同）的分類或廚具名稱 | 回 409 `CONFLICT` | FR-AD-04、05 |
| SC-AD-11 | 管理者更名分類或廚具 | 回 200，`id` 不變、`name` 為新名稱，稽核記錄前後內容 | FR-AD-04、05 |
| SC-AD-12 | 管理者停用一個已被會員勾選的廚具 | 該廚具不再出現在會員的廚具清單且不可勾選（404）；會員既有關聯保留；稽核有紀錄 | FR-AD-05 |
| SC-AD-13 | 管理者停用食材分類 | 會員的分類清單不再列出；既有食材仍保留該分類關聯 | FR-AD-04 |
| SC-AD-14 | 管理者以 PATCH 送空本文或 `name: null` | 回 400 | FR-AD-04、05 |
| SC-AD-15 | 管理者整批替換展示報價（合法 2 筆） | 回 200 與替換後的 demo 報價；正式（verified）報價不變；稽核記錄筆數與 SHA-256 | FR-AD-06 |
| SC-AD-16 | 展示報價本文含重複鍵、`verified` 來源、缺欄位、價格 1.001 或超過 500 筆 | 回 400，資料與稽核都不變 | FR-AD-06 |
| SC-AD-17 | 替換報價過程中稽核寫入失敗 | 回 500，報價整批回滾 | FR-AD-06 |
| SC-AD-18 | 管理者開啟系統運行狀態頁 | 回請求統計、資料庫狀態、外部服務設定與嘗試次數 | FR-AD-07 |
| SC-AD-19 | 會員 token 或無 token 讀取 `/admin/system-status` | 會員回 403、無 token 回 401 | FR-AD-07 |
| SC-AD-20 | 資料庫無法連線時呼叫 `/health/ready` | 回 503 `DATABASE_UNAVAILABLE`；`/health/live` 仍回 200 | FR-AD-08 |
| SC-AD-21 | 資料庫 Alembic 版本與程式 head 不符 | `/health/ready` 回 503 | FR-AD-08 |

## 4.9.3 功能需求

#### FR-AD-01　管理者獨立登入與角色隔離

| 屬性 | 內容 |
|---|---|
| 優先級 | P0 |
| 狀態 | 完成；管理者帳號由 `scripts/create_admin.py` 建立 |
| PRD | §6.9 |
| 介面 | API-045 `POST /admin/login`（`post_admin_login`）、API-046 `POST /admin/logout`（`post_admin_logout`） |
| 實作 | `backend/identity/router.py`（`admin_login`、`admin_logout`）、`backend/identity/service.py`（`issue`、`authorized`、`ROLES`）、`backend/kernel/security.py`（`require("admin")`）、`backend/identity/models.py`（`Admin`、`AdminSession`）、`scripts/create_admin.py`、`frontend/src/admin.ts`（`login`） |
| 驗證 | `tests/test_pg_workflow.py`、`tests/test_e2e_support.py`、`tests/test_api.py`（`test_no_token`）、`tests/test_pg_inventory.py`、`tests/test_pg_prices.py`、`e2e/browser_workflow.py`（E2E-13） |

**規格**
1. 系統應以獨立的 `admins` 與 `admin_sessions` 資料表保存管理者與其 session，不與會員共用。
2. 系統應在管理者帳號與密碼正確時回 200 與 `{access_token, token_type: "Bearer", expires_in: 3600}`；token 的 `aud` 為 `freshchef-admin`、`role` 為 `admin`。
3. 系統應在帳號不存在與密碼錯誤兩種情況回相同的 401 `UNAUTHORIZED`。
4. 系統應以管理者帳號名稱（不分大小寫）與來源 IP 限流，帳號名稱桶 60 秒內 10 次、IP 桶 50 次；超限時回 403 `FORBIDDEN`「嘗試次數過多，請稍後再試」。
5. 系統應對每個管理者端點（登入除外）驗證簽章、`aud`、到期與資料庫 session 未撤銷；缺少或無效 token 回 401。
6. 系統應在會員 token 呼叫管理者端點時回 403 `FORBIDDEN`，在管理者 token 呼叫會員端點時回 403。
7. 系統應在 `POST /admin/logout` 撤銷該 token 的 session 並回 200；之後同一 token 對管理端點回 401。
8. 系統應在管理者登入帳號名稱為 1～100 字元（去除前後空白）、密碼為 1～128 字元時才受理，不符回 400。
9. 系統不得提供 HTTP 端點建立、修改或刪除管理者帳號，也不得內建預設管理者帳密。
10. `scripts/create_admin.py` 應要求管理者名稱 1～100 字元、密碼 12～128 字元且二次輸入一致，在名稱重複時中止並保留原密碼，不覆寫既有管理者。

**驗收準則**
- Given 已建立的管理者；When `POST /admin/login` 帶正確帳密；Then 回 200，`data.access_token` 存在。
- Given 會員 token；When `GET /admin/members`；Then 回 403；Given 無 token；Then 回 401（US-AD-02）。
- Given 管理者 token；When `GET /users/me`；Then 回 403。
- Given 管理者登出；When 以舊 token `GET /admin/logs`；Then 回 401。
- Given 錯誤密碼；When 登入；Then 回 401，且 `admin_logs` 多一筆 `login`／`failure`／`invalid_credentials`。
- Given 同一帳號名稱已嘗試 10 次；When 第 11 次；Then 回 403，稽核有 `rate_limited`（依程式推導，無自動化測試）。
- Given `AdminLogin` 的 `username` 為 `" admin "`；When 驗證；Then 去除空白為 `admin`（`test_admin_trim`）。

**備註**：PRD 的 FR-M1-03 只描述會員登入與忘記密碼的限流；程式實際上管理者登入也限流，且超限狀態碼為 403 而非 429（`rate(..., status=403)`），與原 YAML API-045 的回應清單（含 403）相容。

#### FR-AD-02　查詢註冊會員

| 屬性 | 內容 |
|---|---|
| 優先級 | P0 |
| 狀態 | 完成 |
| PRD | §6.9 |
| 介面 | API-047 `GET /admin/members`（`get_admin_members`） |
| 實作 | `backend/identity/router.py`（`admin_members`）、`frontend/src/admin.ts`（`readOnly`，第 33～36 行附近的說明文案） |
| 驗證 | `tests/test_pg_workflow.py`、`tests/test_e2e_support.py`、`tests/test_api.py`（`test_no_token`）、`e2e/browser_workflow.py` |

**規格**
1. 系統應回傳所有註冊會員，依 `id` 遞增排序，每筆只含 `id`、`name`（顯示名稱）、`email`、`created_at`、`last_login`。
2. 系統不得在回應中包含密碼雜湊、頭像網址、session 或重設憑證。
3. 系統不得提供停權、刪除或修改會員的端點。
4. 系統應在每次查詢時寫入一筆 `members.list`／`success` 稽核。
5. 系統應只允許管理者呼叫（會員 403、未登入 401）。
6. 回應不分頁（來源未載明筆數上限）。

**驗收準則**
- Given 兩位會員已註冊；When 管理者 `GET /admin/members`；Then 兩者的 Email 都在清單中。
- Given 任一筆回應；When 檢查欄位；Then 沒有 `password_hash`。
- Given 會員 token；When 呼叫；Then 回 403。
- Given 後台「註冊會員」頁；When 開啟；Then 頁面說明「契約僅提供會員查詢，沒有停權、刪除或修改會員的端點」。

#### FR-AD-03　管理者操作稽核

| 屬性 | 內容 |
|---|---|
| 優先級 | P0 |
| 狀態 | 完成 |
| PRD | §6.9 |
| 介面 | API-048 `GET /admin/logs`（`get_admin_logs`） |
| 實作 | `backend/identity/router.py`（`admin_logs`）、`backend/identity/service.py`（`audit`）、`backend/identity/models.py`（`AdminLog`）、`frontend/src/admin.ts`（`readOnly`） |
| 驗證 | `tests/test_pg_workflow.py`、`tests/test_pg_prices.py`（稽核內容與原子性）、`tests/test_e2e_support.py`、`tests/test_api.py`（`test_no_token`） |

**規格**
1. 系統應回傳最近 500 筆稽核紀錄，依 `created_at`、`id` 由新到舊排序，每筆含 `id`、`actor`、`action`、`result`、`detail`（無則為空字串）、`created_at`。
2. 系統應在 `GET /admin/logs` 本身也寫入一筆 `logs.list`／`success` 稽核，且該筆出現在本次回應中。
3. 系統應為下列管理者行為寫入稽核：登入（`login`，結果 `success` 或 `failure`，失敗原因為 `invalid_credentials` 或 `rate_limited`）、登出（`logout`）、查詢會員（`members.list`）、查詢稽核（`logs.list`）、分類（`list_categories`、`create_category`、`update_category`、`disable_category`）、廚具（`list_tools`、`create_tool`、`update_tool`、`disable_tool`）、展示報價（`list_price_offers`、`replace_demo_price_offers`）。
4. 系統應在新增、更名、停用主檔時，於 `detail` 以 JSON 記錄 `before` 與 `after`（新增時 `before` 為 `null`）。
5. 系統應在替換展示報價時，於 `detail` 記錄 `before_count`、`after_count`、`before_sha256`、`after_sha256`，不保存 500 筆完整資料。
6. 系統應在登入失敗時記錄嘗試的帳號名稱為 `actor`；帳號不存在時 `admin_id` 為空。
7. 系統不得提供修改或刪除稽核紀錄的端點。
8. 系統不得在稽核內容中記錄密碼或 token。

**驗收準則**
- Given 管理者剛登入並查詢會員；When `GET /admin/logs`；Then 回應含 `login`、`members.list` 與 `logs.list` 三類紀錄，且順序為最新在前。
- Given 超過 500 筆紀錄；When 查詢；Then 回 500 筆。
- Given 新增分類「X」；When 查稽核；Then 有 `create_category`，`detail.before` 為 `null`、`detail.after.name` 為 `X`。
- Given 替換展示報價 2 筆；When 查稽核；Then `detail` 為 `{before_count, after_count: 2, before_sha256, after_sha256}`，雜湊與 `fingerprint()` 計算結果一致（`test_admin_prices_workflow`）。
- Given 會員 token；When `GET /admin/logs`；Then 回 403。

**備註**：`GET /admin/system-status` 不寫入稽核（程式未呼叫 `audit`）。稽核保留期限與歸檔，來源未載明。

#### FR-AD-04　食材分類主檔

| 屬性 | 內容 |
|---|---|
| 優先級 | P0 |
| 狀態 | 完成 |
| PRD | §6.9 |
| 介面 | API-049 `GET /admin/categories`（`get_admin_categories`）、API-050 `POST /admin/categories`（`post_admin_categories`）、API-051 `PATCH /admin/categories/{id}`（`patch_admin_categories_id`）、API-052 `DELETE /admin/categories/{id}`（`delete_admin_categories_id`） |
| 實作 | `backend/food_knowledge/interface/admin_router.py`、`backend/food_knowledge/infrastructure/models.py`（`FoodCategory`）、`backend/kernel/schemas.py`（`MasterCreate`、`MasterPatch`）、`backend/kernel/db.py`（`MasterFields`）、`frontend/src/admin.ts`（`master`） |
| 驗證 | `tests/test_pg_inventory.py`（`test_inventory_workflow`）、`tests/test_e2e_support.py`、`tests/test_api.py`（`test_no_token`）、`e2e/browser_workflow.py`（E2E-13） |

**規格**
1. 系統應在 `GET /admin/categories` 回傳所有分類（含停用），每筆 `{id, name, active}`，依 `id` 排序。
2. 系統應在 `POST /admin/categories` 接受 `name`（去除空白後 1～40 字元、不含 NUL）並回 201 與新分類，預設為啟用。
3. 系統應拒絕本文中的未知欄位（400）。
4. 系統應在 `PATCH /admin/categories/{id}` 接受 `name` 或 `active`（至少一個、皆不得為 `null`）；更名時應保持分類 `id` 不變。
5. 系統應在 `DELETE /admin/categories/{id}` 將分類停用（`active=false`）而非物理刪除，回 200 與訊息「操作成功」；對已停用者重送亦回 200。
6. 系統應在名稱重複（不分大小寫，含停用項目）時回 409 `CONFLICT`「主檔名稱已存在（含停用項目）」。
7. 系統應對不存在的分類 ID 回 404 `NOT_FOUND`。
8. 系統應在停用後讓會員的分類清單（`GET /ingredients/categories`）不再列出該分類，並讓既有食材與該分類的關聯保留；不得再以停用分類建立新食材。
9. 系統應在每次異動與每次列表時寫入稽核（見 FR-AD-03）。
10. 系統應只允許管理者呼叫（會員 403、未登入 401）。

**驗收準則**
- Given 管理者；When `POST /admin/categories` 帶 `{"name": X}`；Then 回 201；再送一次回 409。
- Given 會員 token；When `GET /admin/categories`；Then 回 403。
- Given 已停用的分類；When 會員 `GET /ingredients/categories`；Then 不含它；When 讀取既有食材；Then `category_ids` 仍含該分類。
- Given 已停用的分類；When 以它建立新食材；Then 回 400。
- Given `PATCH` 本文為 `{}` 或 `{"name":null}`；When 送出；Then 回 400。
- Given 後台操作更名；When 完成；Then 清單中同一 `id` 顯示新名稱。

**備註**：`DELETE` 回傳 `{"message":...}`，不是被停用的物件；廚具的 `DELETE` 則回傳物件（見 FR-AD-05）。兩者的差異來自程式實作，PRD 未規範。

#### FR-AD-05　廚具主檔

| 屬性 | 內容 |
|---|---|
| 優先級 | P0 |
| 狀態 | 完成 |
| PRD | §6.9 |
| 介面 | API-055 `GET /admin/tools`（`operation_API_055`）、API-056 `POST /admin/tools`（`operation_API_056`）、API-057 `PATCH /admin/tools/{id}`（`operation_API_057`）、API-058 `DELETE /admin/tools/{id}`（`operation_API_058`） |
| 實作 | `backend/household/kitchenware.py`（`list_tools`、`create_tool`、`patch_tool`、`disable_tool`、`mutate`）、`backend/household/models.py`（`Kitchenware`）、`backend/household/api.py`（`active_tools`、`owned_tool_names`）、`frontend/src/admin.ts`（`master`） |
| 驗證 | `tests/test_pg_inventory.py`（`test_inventory_workflow`）、`tests/test_api.py`（`test_no_token`）、`tests/test_pg_catalog_recommend.py`（推薦端讀取廚具）、`e2e/browser_workflow.py` |

**規格**
1. 系統應在 `GET /admin/tools` 回傳所有廚具（含停用），每筆 `{id, name, active}`。
2. 系統應在 `POST /admin/tools` 接受去除前後空白後 1～40 字元的 `name`，回 201 與新廚具。
3. 系統應在名稱重複（不分大小寫，含停用項目）時回 409 `CONFLICT`。
4. 系統應在 `PATCH /admin/tools/{id}` 接受 `name` 或 `active`（至少一個、皆不得為 `null`），可重新啟用已停用的廚具。
5. 系統應在 `DELETE /admin/tools/{id}` 將廚具停用並回 200 與停用後的廚具物件，不物理刪除。
6. 系統應在廚具停用後不列入會員的廚具清單、不列入「可用廚具」的計算（推薦使用 `owned_tool_names` 只取啟用者），並對會員勾選該廚具回 404。
7. 系統應在廚具停用時保留會員既有的擁有關聯。
8. 系統應對不存在的廚具 ID 回 404。
9. 系統應在每次異動寫入稽核，記錄前後內容。
10. 系統應只允許管理者呼叫。

**驗收準則**
- Given 管理者新增廚具；When 會員 `GET /kitchenware`；Then 會員看得到新廚具。
- Given 重複名稱；When `POST /admin/tools`；Then 回 409。
- Given 管理者停用廚具；When 會員 `PUT /kitchenware/{id}/ownership`；Then 回 404。
- Given 管理者重新啟用（`PATCH {"active":true}`）；When 先前已勾選的會員 `GET /kitchenware?owned=true`；Then 該廚具再度出現。
- Given 一個已被會員勾選的廚具；When 管理者停用；Then 會員的歷史關聯保留，推薦不再把它當可用廚具；操作寫入稽核（US-AD-01；關聯保留與稽核有自動化測試，推薦端排除停用廚具由程式查詢條件保證，無專屬測試）。
- Given 會員 token；When `POST /admin/tools`；Then 回 403。

**備註**：PRD 的證據欄把本項與 FR-M1-10 指向 `backend/food_knowledge/interface/admin_router.py`，實際路由在 `backend/household/kitchenware.py`。

#### FR-AD-06　展示報價讀取與整批更新

| 屬性 | 內容 |
|---|---|
| 優先級 | P0 |
| 狀態 | 完成；原 YAML 標 BearerAuth、runtime 為管理者權限，Swagger 語意不一致（K03）；多管理員同時替換時最後提交生效（K09） |
| PRD | §6.9 |
| 介面 | API-062 `GET /admin/price-offers`（`get_admin_price_offers`）、API-063 `PUT /admin/price-offers`（`put_admin_price_offers`） |
| 實作 | `backend/pricing/interface/router.py`（`admin_list`、`admin_replace`）、`backend/pricing/interface/schemas.py`（`DemoOffer`、`PriceOffersInput`）、`backend/pricing/domain/admin_rules.py`（`fingerprint`、`replacement_detail`）、`backend/pricing/infrastructure/repository.py`（`get_offers`）、`backend/pricing/infrastructure/models.py`（`PriceComparison`）、`frontend/src/admin_prices.ts` |
| 驗證 | `tests/test_pg_prices.py`、`tests/test_price_admin_schemas.py`、`tests/test_api.py`（`test_no_token`） |

**規格**
1. 系統應在 `GET /admin/price-offers` 回傳全部報價（展示與正式），並寫入 `list_price_offers` 稽核。
2. 系統應在 `PUT /admin/price-offers` 接受 `{"offers":[...]}`，最多 500 筆，每筆必須完整提供十個欄位：`store`、`product_name`、`price`、`currency`、`package_quantity`、`unit`、`source_type`、`source_url`、`observed_at`、`availability`，不得有未知欄位。
3. 系統應限制 `store` 為 `全聯`、`家樂福`、`愛買`、`大全聯`、`好市多`，`currency` 為 `TWD`，`source_type` 為 `demo`，`source_url` 與 `observed_at` 為 `null`，`availability` 為 `in_stock`、`out_of_stock`、`unknown`。
4. 系統應限制 `product_name` 為去除空白後 1～80 字元、`unit` 為 1～30 字元、`price` 為大於 0 且不超過 999999 的數值且最多 2 位小數、`package_quantity` 同上限且最多 3 位小數；數值須為數字型別（不接受字串、布林、NaN、無限大）。
5. 系統應拒絕同一本文內「賣場、品名、單位、包裝量」相同的重複項（400）。
6. 系統應在同一交易中鎖定報價表、讀取舊展示報價、刪除全部展示報價、寫入新資料、寫入稽核並一起提交；任何一步失敗則整批回滾，不得部分提交。
7. 系統不得修改或刪除來源為 `verified` 的報價。
8. 系統應在成功時回傳替換後的展示報價，且與公開 `GET /shopping/prices` 的展示部分一致。
9. 系統應在資料庫唯一鍵衝突時回 400「報價重複」。
10. 系統應只允許管理者呼叫（會員 403、未登入 401）；多管理員同時替換時，最後提交者的資料生效（K09），系統不提供 ETag 或版本檢查。

**驗收準則**
- Given 會員 token 或無 token；When `GET` 或 `PUT /admin/price-offers`；Then 分別回 403、401。
- Given 本文含重複兩筆、`source_type: "verified"`、缺 `source_url`、價格 1.001 或 501 筆；When `PUT`；Then 皆回 400，報價與稽核不變。
- Given 合法的 2 筆；When `PUT`；Then 回傳內容與送出內容的指紋相同，公開 `GET /shopping/prices` 的展示部分等於回傳值，`verified` 部分不變，稽核 `detail` 為 `{before_count, after_count:2, before_sha256, after_sha256}`。
- Given 在 DELETE 與 INSERT 之後稽核寫入失敗；When `PUT`；Then 回 500，`GET` 回到替換前的內容，且稽核仍為原筆數。
- Given 空陣列；When `PUT`；Then 清空所有展示報價。
- Given 價格 0.01 與包裝量 0.001；When 驗證；Then 接受；價格 0、負數、1000000 或字串 `"2"` 則拒絕（`test_numeric_restrictions`）。

**備註**：PRD 對 K03 的決議（Q10）尚未做出；原 YAML 保留。管理者後台頁（`admin_prices.ts`）另將正式報價顯示為唯讀、展示報價以草稿整批 PUT。

#### FR-AD-07　系統運行狀態

| 屬性 | 內容 |
|---|---|
| 優先級 | P1 |
| 狀態 | 部分：統計在 process 內，重啟歸零，多副本不彙總 |
| PRD | §6.9 |
| 介面 | 營運端點 `GET /admin/system-status`（無 operationId，`include_in_schema=False`，不在 OpenAPI） |
| 實作 | `backend/ops/router.py`（`system_status`、`service_config`）、`backend/kernel/observability.py`（`Monitor`、`ObservabilityMiddleware`、`observe_service`）、`frontend/src/admin_status.ts` |
| 驗證 | `tests/test_observability.py`、`tests/test_pg_workflow.py`、`tests/test_e2e_support.py`、`e2e/browser_workflow.py`（E2E-13） |

**規格**
1. 系統應只允許管理者呼叫，且須通過資料庫 session 驗證；會員回 403、未登入或已登出回 401，資料庫無法驗證 session 時不得放行。
2. 系統應回傳 `scope`（固定 `single_process`）、`uptime_seconds`、`requests`、`recent`、`services`、`database`、`configuration`。
3. `requests` 應含 `total`、`status_classes`（`2xx`、`3xx`、`4xx`、`5xx`、`other`）、`stream_failed`、`average_ms`、`p95_ms`、`p95_sample_size`；無樣本時 `average_ms` 與 `p95_ms` 為 `null`。
4. 系統應以最近 256 筆樣本、nearest-rank 方式計算 P95，並只保留最近 20 筆請求（新到舊），每筆只含時間、方法、路由範本、狀態、耗時、請求編號與串流中斷旗標。
5. 系統不得在統計中記錄原始網址、query、標頭、本文、IP、帳號、例外文字，也不得把健康檢查與 `/admin/system-status` 本身計入請求總數；只統計 `/api/v1/` 與 `/media/` 路徑。
6. `services` 應對 `ai_text`、`ai_vision`、`smtp` 各記錄 `ok`、`unavailable`、`failed` 次數、`last_outcome` 與 `last_at`，只記錄實際嘗試。
7. `configuration` 應以本機檢查回報各服務為 `configured`、`disabled`（僅 AI，且 `AI_ENABLED` 不為 `1`）或 `invalid`，不得寄信、不得發出 AI 請求、不得回傳主機、模型、金鑰或帳號。
8. `database` 應回傳資料庫探測結果（見 FR-AD-08）。
9. 系統不得把統計持久化；程序重啟後歸零，多 worker 或多副本各自統計。
10. 系統應為每個回應附上由伺服器產生的 32 位十六進位 `X-Request-ID`，不接受呼叫者指定。

**驗收準則**
- Given 無 token、會員 token、管理者 token；When `GET /admin/system-status`；Then 分別回 401、403、200（`test_admin_status_requires_role_and_db_session`）。
- Given 管理者登出；When 以同一 token 呼叫；Then 回 401。
- Given 管理者 token；When 呼叫；Then `scope` 為 `single_process`，`database.status` 為 `ready`，`requests.total` > 0 且 `recent` 長度 ≤ 20（`test_identity_workflow`）。
- Given 300 筆請求；When `snapshot()`；Then `total`=300、`p95_sample_size`=256、`recent` 長度 20 且最新在前（`test_monitor_bounded_p95_and_detached_snapshot`）。
- Given `AI_ENABLED=0` 且 `SMTP_HOST` 為空；When 讀取；Then `configuration` 為 `{ai_text: disabled, ai_vision: disabled, smtp: invalid}`。
- Given 一次含秘密字串的 AI 呼叫失敗；When 讀取快照與日誌；Then 秘密字串不出現（`test_provider_failure_telemetry_no_secrets`）。
- Given `/admin/system-status`；When 取 `/openapi.json`；Then 路徑不在其中。

**備註**：營運端點不在原 60 項契約內，也未登記於 `docs/api_extensions.md`；它們以 `include_in_schema=False` 隱藏，設計說明見 `docs/operations/observability.md`。

#### FR-AD-08　健康檢查

| 屬性 | 內容 |
|---|---|
| 優先級 | P0 |
| 狀態 | 完成 |
| PRD | §6.9 |
| 介面 | 營運端點 `GET /health`、`GET /health/live`、`GET /health/ready`（皆不需登入、`include_in_schema=False`） |
| 實作 | `backend/ops/router.py`（`health`、`live`、`ready`、`DatabaseProbe`、`probe_database`、`expected_revisions`）、`backend/main.py`（`app.state.database_probe`）、`compose.full.yaml`（容器 healthcheck）、`deploy/docker_runtime.py` |
| 驗證 | `tests/test_observability.py`、`tests/test_pg_workflow.py`、`tests/test_docker_deployment.py`（代理路由）、`tests/test_backup_restore.py`（備份檢查要求 head 版本） |

**規格**
1. 系統應在 `GET /health/live` 不需登入、不查資料庫地回 200 與 `{"status":"alive"}`，僅代表 HTTP 程序可回應。
2. 系統應在 `GET /health/ready` 與 `GET /health` 以相同邏輯檢查：資料庫可連線、`alembic_version` 表存在、且其版本集合等於 `alembic/versions` 目前的 head；通過時回 200 與 `{"status":"ok","database":"connected","version":"1.3.5"}`。
3. 系統應在資料庫不可用、Alembic 版本不符或探測進行中（`checking`）時回 503 與錯誤碼 `DATABASE_UNAVAILABLE`、訊息「資料庫暫時無法連線」。
4. 系統應從 `alembic/versions` 讀取 head，新增 migration 時不需修改此檔。
5. 系統應使用獨立、不佔用業務連線池的探測連線（連線逾時 2 秒、`statement_timeout` 1500 ms、`lock_timeout` 1000 ms、只執行 SELECT），結果快取 5 秒，同一時間最多一個探測，並行請求回 `checking`。
6. 系統不得在公開健康檢查回應中揭露資料庫主機、帳號、查詢、資料筆數、外部服務設定或例外原因；探測失敗只回通用 `unavailable`。
7. 系統不得把健康檢查請求計入運行統計。
8. 系統應在每個回應附上 `X-Request-ID`。

**驗收準則**
- Given 探測結果 `ready`；When 呼叫 `/health`、`/health/ready`；Then 回 200 且本文為 `{"success":true,"data":{"status":"ok","database":"connected","version":"1.3.5"}}`。
- Given 探測結果 `unavailable`、`schema_mismatch`、`checking`；When 呼叫 `/health/ready`；Then 回 503，`error.code` 為 `DATABASE_UNAVAILABLE`；`/health/live` 仍回 200（`test_health_minimal_and_no_business_statistics`）。
- Given 資料庫的 `alembic_version` 為 `["0001"]` 而 head 為 `0013`；When 探測；Then 結果為 `schema_mismatch`；版本為空表則同樣不符；資料庫正常且版本等於 head 則為 `ready`（`test_probe_read_only_and_disconnect`）。
- Given 5 秒內連續兩次探測；When 檢查；Then 只實際探測一次；快取過期後再探測一次；鎖被占用時回 `checking`（`test_probe_cache_and_in_progress`）。
- Given 探測拋出含秘密字串的例外；When 結果；Then 為 `unavailable`，不含秘密（`test_probe_failure_is_generic`）。
- Given 一次 `/health` 呼叫；When 檢查運行統計；Then `requests.total` 仍為 0。
- Given 反向代理設定；When 比對路徑；Then `/api/v1/health` 被轉送到 API（`test_proxy_route_configuration`）。

## 4.9.4 業務規則與資料需求

| 編號 | 規則 | 關聯需求 | 來源 |
|---|---|---|---|
| BR-AD-01 | 管理者與會員使用不同資料表、不同 JWT `aud`（`freshchef-admin`／`freshchef-user`）與不同 session 表；角色不符回 403 | FR-AD-01 | `backend/kernel/security.py`、`backend/identity/service.py` |
| BR-AD-02 | 管理者登入限流以帳號名稱（不分大小寫）與 IP 計，滑動 60 秒，帳號桶 10 次、IP 桶 50 次，超限回 403 | FR-AD-01 | `backend/kernel/ratelimit.py`、`backend/identity/router.py` |
| BR-AD-03 | 管理者建立只能透過 CLI：名稱 1～100 字元、密碼 12～128 字元，重複名稱不覆寫 | FR-AD-01 | `scripts/create_admin.py` |
| BR-AD-04 | 稽核列表最多 500 筆，依時間與 ID 倒序；稽核寫入與業務異動在同一交易，稽核失敗則業務異動回滾 | FR-AD-03 | `backend/identity/router.py`、`tests/test_pg_prices.py` |
| BR-AD-05 | 主檔名稱唯一（CITEXT、不分大小寫、含停用項目）；長度 1～40 字元；停用以 `active=false` 表示，不物理刪除 | FR-AD-04、05 | `backend/kernel/schemas.py`、`database/001_schema.sql` |
| BR-AD-06 | 主檔異動以 `FOR UPDATE` 鎖定該列，相同值的更新不產生變更 | FR-AD-04、05 | `backend/food_knowledge/interface/admin_router.py`、`backend/household/kitchenware.py` |
| BR-AD-07 | 展示報價整批替換：只動 `source_type='demo'` 的列；`verified` 列需 `source_url` 與 `observed_at`，展示列兩者必須為空（資料庫 CHECK） | FR-AD-06 | `backend/pricing/interface/router.py`、`database/001_schema.sql` |
| BR-AD-08 | 展示報價唯一鍵為 `(source_type, store, product_name, unit, package_quantity)`；替換前先鎖 `price_comparisons`（`SHARE ROW EXCLUSIVE`） | FR-AD-06 | 同上 |
| BR-AD-09 | 運行統計與日誌只使用伺服器產生的 ID、路由範本、固定列舉與計數，不含個資或例外文字 | FR-AD-07 | `backend/kernel/observability.py` |
| BR-AD-10 | 健康探測：快取 5 秒、單一探測、版本須等於 Alembic head；公開回應不揭露內部資訊 | FR-AD-08 | `backend/ops/router.py` |

**資料表**（皆定義於 Alembic 基線 `0001`，內容為 `database/001_schema.sql`；`0009` 只補入分類資料「海鮮」；其餘 `0002` ～ `0013` 不修改本模組的資料表。目前 Alembic head 為 `0013`）

| 資料表 | 用途 | 讀寫 |
|---|---|---|
| `admins` | 管理者（`username` CITEXT 唯一、`password_hash`） | FR-AD-01 讀；`scripts/create_admin.py` 寫 |
| `admin_sessions` | 管理者 session（`token_hash` 唯一、`expires_at`、`revoked_at`） | FR-AD-01 |
| `admin_logs` | 稽核（`admin_id` 可空、`actor`、`action`、`result`、`detail`、`created_at`；索引 `ix_admin_logs_time`） | FR-AD-03 讀；各管理操作寫 |
| `users` | 會員 | FR-AD-02 讀 |
| `food_categories` | 食材分類主檔（`name` 唯一、`active`）；`database/seed.sql` 預置 14 項（含「海鮮」）；`0009` 對尚無「海鮮」的既有資料庫補入（`ON CONFLICT DO NOTHING`） | FR-AD-04 |
| `kitchenware_catalog` | 廚具主檔（`name` 唯一、`active`）；`database/seed.sql` 預置 7 項 | FR-AD-05 |
| `user_kitchenware` | 會員擁有關聯（停用時保留） | FR-AD-05 讀（關聯保留） |
| `price_comparisons` | 報價；展示列由 FR-AD-06 維護 | FR-AD-06 |
| `alembic_version` | Alembic 版本 | FR-AD-08 讀 |

## 4.9.5 介面需求

**使用者介面**：管理者後台為獨立頁面 `frontend/admin.html`（UI-023，與會員前台 `index.html` 分開），實作於 `frontend/src/admin.ts`；導覽項目為「註冊會員」「食材分類」「廚具主檔」「展示報價」「操作稽核」「系統運行狀態」。

| 頁面 | 路由 | 對應需求 | 實作 |
|---|---|---|---|
| 管理者登入 | `#login` | FR-AD-01 | `frontend/src/admin.ts`（`login`） |
| 註冊會員 | `#members` | FR-AD-02 | `frontend/src/admin.ts`（`readOnly`） |
| 操作稽核 | `#logs` | FR-AD-03 | 同上 |
| 食材分類、廚具主檔 | `#categories`、`#tools` | FR-AD-04、05 | `frontend/src/admin.ts`（`master`）；停用前有確認對話框 |
| 展示報價 | `#prices` | FR-AD-06 | `frontend/src/admin_prices.ts` |
| 系統運行狀態 | `#status` | FR-AD-07 | `frontend/src/admin_status.ts` |

管理者 token 與會員 token 分別存於 `sessionStorage` 的不同鍵；前端 `api()` 在路徑與身分不符時（管理者呼叫非 `/admin/` 路徑，或會員呼叫 `/admin/` 路徑）直接拒絕；收到 401 或 403 時清除 token 並回登入頁。

**軟體介面**（路徑省略 `/api/v1`）

| API | 方法與路徑 | operationId | 成功 | 已實作的錯誤 |
|---|---|---|---|---|
| API-045 | `POST /admin/login` | `post_admin_login` | 200 | 400、401 `UNAUTHORIZED`、403 `FORBIDDEN`（限流） |
| API-046 | `POST /admin/logout` | `post_admin_logout` | 200 | 401、403 |
| API-047 | `GET /admin/members` | `get_admin_members` | 200 | 401、403 |
| API-048 | `GET /admin/logs` | `get_admin_logs` | 200 | 401、403 |
| API-049 | `GET /admin/categories` | `get_admin_categories` | 200 | 401、403 |
| API-050 | `POST /admin/categories` | `post_admin_categories` | 201 | 400、401、403、409 |
| API-051 | `PATCH /admin/categories/{id}` | `patch_admin_categories_id` | 200 | 400、401、403、404、409 |
| API-052 | `DELETE /admin/categories/{id}` | `delete_admin_categories_id` | 200（訊息） | 401、403、404 |
| API-055 | `GET /admin/tools` | `operation_API_055` | 200 | 401、403 |
| API-056 | `POST /admin/tools` | `operation_API_056` | 201 | 400、401、403、409 |
| API-057 | `PATCH /admin/tools/{id}` | `operation_API_057` | 200 | 400、401、403、404、409 |
| API-058 | `DELETE /admin/tools/{id}` | `operation_API_058` | 200（廚具物件） | 401、403、404 |
| API-062 | `GET /admin/price-offers` | `get_admin_price_offers` | 200 | 401、403 |
| API-063 | `PUT /admin/price-offers` | `put_admin_price_offers` | 200 | 400、401、403、500（稽核失敗回滾） |
| 營運 | `GET /admin/system-status` | 無（不在 OpenAPI） | 200 | 401、403 |
| 營運 | `GET /health`、`/health/live`、`/health/ready` | 無（不在 OpenAPI） | 200 | 503 `DATABASE_UNAVAILABLE`（`/health/live` 無） |

通則：成功信封 `{"success":true,"data":...}`、失敗信封 `{"success":false,"error":{"code","message"}}`；驗證錯誤回 400 `VALIDATION_ERROR`（不是 422）；未預期錯誤回 500 `INTERNAL_ERROR`「伺服器錯誤」。API-062、063 在原 YAML 未宣告管理者安全需求（K03）。

**命令列介面**

| 指令 | 用途 |
|---|---|
| `uv run python scripts/create_admin.py` | 互動式建立管理者；密碼以 `getpass` 輸入，不經由命令列參數 |

**外部服務**：本模組沒有主動呼叫外部服務。`GET /admin/system-status` 只讀取 AI 與 SMTP 的本機設定並彙整已發生的嘗試次數，不主動探測（`docs/operations/observability.md` §3）。

## 4.9.6 模組非功能需求與限制

| 編號 | 需求 | 對應 PRD NFR | 現況與依據 |
|---|---|---|---|
| NFR-AD-01 | 會員與管理者憑證分離；JWT 搭配資料庫 session 可撤銷 | NFR-SEC-01 | 完成 |
| NFR-AD-02 | 回應安全標頭；請求上限 8 MiB；`/api/` 與 `/media/` 回應 `Cache-Control: no-store` | NFR-SEC-03 | 完成；`backend/kernel/http_safety.py` |
| NFR-AD-03 | 每個回應帶 `X-Request-ID`；日誌不記請求本文、密碼、token、prompt | NFR-OBS-01 | 完成；`tests/test_observability.py` |
| NFR-AD-04 | 管理者登入限流在多 worker 下仍有效 | NFR-SEC-06 | 未做；限流為 process 內記憶體（K05） |
| NFR-AD-05 | 運行狀態可跨副本彙總 | — | 未做；`scope` 固定為 `single_process`，不是集中式監控、長期儲存或 SLA 證明 |
| NFR-AD-06 | 容器化部署有健康檢查、read-only、non-root、資料卷 | NFR-AVL-02 | 完成程式與 CI；真實環境驗收待 G04、G07 |
| NFR-AD-07 | 健康探測不佔用業務連線池，並有短逾時 | NFR-AVL-01 | 完成；`backend/ops/router.py` |
| NFR-AD-08 | 後台請求會鎖定該管理者列（`FOR UPDATE`），同一管理者的並行請求會序列化 | NFR-PERF-03 | 未做；與會員相同的設計 |
| NFR-AD-09 | 管理者稽核不可由 API 修改或刪除 | — | 完成；沒有對應端點 |
| NFR-AD-10 | 稽核保留期限、備份加密、正式環境 TLS 與最小權限 | PRD §9（G12） | 來源未載明；另立計畫 |

## 4.9.7 已知限制與未完成項目

| 項目 | 說明 | 依據 |
|---|---|---|
| K03 Swagger 與 runtime 不一致 | API-062／063 原 YAML 標 BearerAuth，runtime 為管理者權限；PRD Q10 待決 | K03；PRD Q10 |
| K09 多管理員最後提交生效 | 整批替換即使有表鎖，後提交者覆蓋前者；若要 ETag／revision 須另定契約 | K09 |
| K04 初始化帳號權力高 | 資料庫初始化帳號權限高；正式環境應分 app／migration 角色 | K04 |
| 運行狀態只在單一程序 | 重啟歸零、多副本不彙總；沒有背景輪詢或外部服務探測 | PRD FR-AD-07；`docs/operations/observability.md` |
| 營運端點未登記於 API 擴充說明 | `docs/api_extensions.md` 未列健康檢查與運行狀態端點；PRD NFR-COMP-01 要求擴充端點登記 | 本檔 FR-AD-07 備註 |
| 管理者限流無測試 | 超限回 403 與稽核紀錄只由程式保證 | 本檔 FR-AD-01 |
| 停用廚具不再被推薦的專屬測試 | 查詢條件保證，但沒有專屬測試 | 本檔 FR-AD-05 |
| 管理者無法停權、刪除或修改會員，也無法改自己密碼 | 原契約沒有對應端點；來源未載明是否規劃 | PRD §3.2 |
| 稽核無分頁與篩選、固定 500 筆 | 超過 500 筆的舊紀錄只能直接查資料庫 | `backend/identity/router.py` |
| 會員清單不分頁 | 會員數很大時回應會很大；來源未載明上限 | `backend/identity/router.py` |
| 分類與廚具 `DELETE` 回應形狀不同 | 分類回訊息、廚具回物件 | 本檔 FR-AD-04、05 備註 |
| 實機驗收 | 管理者的未授權、角色隔離、主檔更新、稽核及監控頁的實機驗收待執行 | `docs/operations/release-gates.md` §1、G05、G06 |

## 4.9.8 來源對照

| PRD 章節／其他來源 | 本檔位置 |
|---|---|
| PRD §6.9 FR-AD-01 ～ 08 | 4.9.3 各 FR 區塊 |
| PRD §5.2 US-AD-01 | FR-AD-04、05 驗收準則；SC-AD-12、13 |
| PRD §5.2 US-AD-02 | FR-AD-01 驗收準則；SC-AD-04、05 |
| PRD §3.2 非目標（管理者停權、刪除會員） | 4.9.1、FR-AD-02 |
| PRD §4 Persona D、E | 4.9.1 |
| PRD §7 NFR-SEC-01、03、06、NFR-PERF-03、NFR-AVL-01、02、NFR-OBS-01 | 4.9.6 |
| PRD §11 Q10（K03 決議） | 4.9.7 |
| PRD 附錄 B（FR-AD-01 ～ 08 列） | 各 FR「驗證」欄 |
| `docs/FreshChef_API_V1.3.5.yaml`（API-045 ～ 052、055 ～ 058、062、063） | 4.9.5 軟體介面 |
| `docs/operations/observability.md` | FR-AD-07、FR-AD-08、4.9.5 |
| `docs/operations/known-issues.md` K03、K04、K05、K09 | 4.9.7 |
| `docs/operations/release-gates.md` | 4.9.7 |
| `docs/database/erd-and-dictionary.md`、`database/001_schema.sql`、`database/seed.sql` | 4.9.4 資料表 |
| `docs/operations/setup-local.md`（`create_admin.py`） | FR-AD-01、4.9.5 命令列介面 |
