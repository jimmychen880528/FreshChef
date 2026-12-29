# 4.3 M3 庫存與效期

> 文件控制：模組 M3 庫存與效期｜PRD 章節 §5.2（US-M3-01、02）、§6.3（FR-M3-01～09）、§7、附錄 A、附錄 B｜主要來源：[`w1-api-draft.md`](../archive/inventory/api-draft.md)（原始筆記）、`backend/inventory/`、`backend/data/storage_rules.json`｜基準日：2026-12-25｜本檔路徑引用皆相對 repo 根（`docs/features/04-system-features/03-inventory.md`）。

## 4.3.1 說明與優先級

M3 管理會員冰箱內的食材批次：新增、修改、軟刪除、標示用完，並依台北日期計算每批的效期狀態（expired／expiring／fresh／unknown／depleted）。沒有包裝日期時，M3 依 `storage_rules.json` 建議效期，且把效期來源標為 `label`、`estimated` 或 `unknown`，讓使用者分得出「包裝印的」與「系統估的」。M3 同時提供首頁統計、即將到期清單、分類清單與品種字典，供 M1 通知、M2 入庫、M4 推薦、M6 週菜單、M7 買完入庫呼叫。

使用者價值：知道冰箱裡有什麼、什麼快到期，降低食材放到過期才丟（PRD §2 問題 P1）。

整體優先級：P0（FR-M3-01～05）、P1（FR-M3-07、08）、P2（FR-M3-06、09）。

範圍邊界：M3 只管「一筆購買的一種食材」的批次、狀態與效期；不計算數量（見 FR-M3-09）、不做通知生成（屬 M1）、不做推薦與食譜比對（屬 M4）、不做照片辨識（屬 M2）、不做採買（屬 M7）。

## 4.3.2 使用情境與刺激／回應

| 編號 | 刺激 | 預期回應 | 關聯需求 |
|---|---|---|---|
| UC-M3-01 | 會員以 `name`、`storage` 新增食材，未帶 `expiry_date` | 回 201；系統依規則表估算效期，`expiry_source` 為 `estimated`；估不出來則 `expiry_date` 為 null、`expiry_source` 為 `unknown` | FR-M3-01、07 |
| UC-M3-02 | 會員新增食材並帶 `expiry_date`，`expiry_source` 未指定（預設 `unknown`） | `expiry_source` 自動記為 `label` | FR-M3-01、07 |
| UC-M3-03 | 會員新增名稱為別名（如「蕃薯」）且未帶 `expiry_date`，冰箱已有 remaining 的標準名批次（如「地瓜」） | 不新增，回傳既有批次（HTTP 狀態仍為 201） | FR-M3-01 |
| UC-M3-04 | 同上但帶了 `expiry_date` | 視為不同批次，新增一筆 | FR-M3-01 |
| UC-M3-05 | 會員新增食材，`category_ids` 含不存在或已停用分類，或 `catalog_id` 不存在 | 回 400 | FR-M3-01 |
| UC-M3-06 | 會員 B 以會員 A 的食材 id 讀取、修改、刪除 | 回 404（`NOT_FOUND`），不洩漏存在與否 | FR-M3-01 |
| UC-M3-07 | 會員刪除食材 | 回 200 訊息；之後 GET 該 id 回 404、清單不再出現；已寫入的 usage log 保留 | FR-M3-01 |
| UC-M3-08 | PATCH 送空物件、`null` 的非可空欄位、未知欄位 | 回 400 | FR-M3-01 |
| UC-M3-09 | 會員對 remaining 食材呼叫 `consume` 設為 `depleted` | 回 200；該批不再出現在預設清單、即將到期、首頁統計、通知與推薦庫存池 | FR-M3-02 |
| UC-M3-10 | 對已 depleted 的食材再送 `depleted` | 回 200，內容與第一次相同（冪等），不新增 usage log | FR-M3-02 |
| UC-M3-11 | 對 depleted 食材 `consume` 為 `remaining` | 回 409 `CONFLICT`；PATCH `stock_status:remaining` 則回 400 `VALIDATION_ERROR` | FR-M3-02 |
| UC-M3-12 | `GET /ingredients/expiring?days=3` | 回今天起 3 天內到期、仍 remaining 的批次（不含已過期），依到期日、id 排序 | FR-M3-03 |
| UC-M3-13 | `days` 為 1、3、5 以外的值 | 回 400「days 僅接受 1、3、5」 | FR-M3-03、04 |
| UC-M3-14 | 食材到期日為今天、昨天、無到期日 | 分別為 `expiring`、`expired`、`unknown` | FR-M3-03、04 |
| UC-M3-15 | 開啟首頁（UI-003） | 取得 `ingredient_count`、`expired_count`、`unknown_expiry_count`、`expiring_count`、`shopping_pending_count`、`expiring_items` | FR-M3-04 |
| UC-M3-16 | 取得分類清單，`scope=recognition` | 只回「蛋、豆、海鮮、肉、蔬菜」五類（僅限啟用中者，依此順序） | FR-M3-05 |
| UC-M3-17 | 管理者停用某分類 | 分類清單不再回該分類；已掛該分類的食材仍保有 `category_ids` | FR-M3-05 |
| UC-M3-18 | 以關鍵字搜尋品種字典；關鍵字含 `\x00` | 回符合名稱的品種與其啟用分類 id；含 `\x00` 回 400 | FR-M3-06 |
| UC-M3-19 | 估算「雞蛋」冷藏，購買日 2026-12-10 | `estimated_date` 為 2026-12-24、`days` 為 14 | FR-M3-07 |
| UC-M3-20 | 估算時帶 `shelf_life:"3天"` | 以包裝 3 天計，不用規則表 | FR-M3-07 |
| UC-M3-21 | 估算時帶無法明確解析的 `shelf_life`（如「約三天」） | `estimated_date` 為 null，警告需人工確認；不退回規則表 | FR-M3-07 |
| UC-M3-22 | 估算規則表沒有的食材，或所選保存方式標「—」（如雞胸肉常溫） | `estimated_date` 為 null，警告請手動輸入或改選保存方式 | FR-M3-07 |
| UC-M3-23 | 估算時 `storage` 省略（未知保存方式） | 使用該食材預設保存方式估算，並回 `recommended_storage`；食材無規則則為 null | FR-M3-07 |
| UC-M3-24 | M7 買完入庫、M2 確認入庫 | 批次 `batch_source` 分別為 `shopping_restock`、`confirmed_intake` | FR-M3-08 |
| UC-M3-25 | 會員在備註單獨一行寫「庫存：300克」，M6 排週 | M6 以該數量做扣抵（M3 僅保存備註文字） | FR-M3-09 |
| UC-M3-26 | 列表以 `storage=unknown` 篩選 | 回保存方式為 null 的批次 | FR-M3-01 |
| UC-M3-27 | 列表以 `include_depleted=true` 查詢 | 回含已用完批次的清單；非 `true`／`false` 的值回 400 | FR-M3-02 |

## 4.3.3 功能需求

#### FR-M3-01　食材 CRUD 與會員隔離

| 屬性 | 內容 |
|---|---|
| 優先級 | P0 |
| 狀態 | 完成 |
| PRD | §6.3 |
| 介面 | API-011～015 `GET /ingredients`、`POST /ingredients`、`GET/PATCH/DELETE /ingredients/{id}` |
| 實作 | `backend/inventory/interface/router.py`, `backend/inventory/interface/schemas.py`, `backend/inventory/interface/presenters.py`, `backend/inventory/application/use_cases.py`, `backend/inventory/domain/stock_batch.py`, `backend/inventory/domain/factory.py`, `backend/inventory/infrastructure/repository.py`, `backend/inventory/infrastructure/read_queries.py`, `frontend/src/inventory.ts` |
| 驗證 | `tests/test_pg_inventory.py`, `tests/test_inventory_schemas.py`, `tests/test_inventory_domain.py`, `tests/test_api.py`, `tests/test_pg_photo_intake.py`, `e2e/browser_workflow.py` |

**規格**
1. 系統應僅對已登入會員提供食材 API；管理者 token 呼叫 `GET /ingredients` 時應回 403。
2. 系統應以 token 中的會員身分隔離所有食材讀寫；查詢、修改、刪除他人食材時應回 404。
3. 系統應於 `POST /ingredients` 要求 `name` 與 `storage`，並於成功時回 201 與完整食材物件。
4. 系統應限制 `storage` 僅為 `refrigerated`、`frozen`、`room_temperature` 三者之一；`PATCH` 與 `POST` 不得接受 `null` 或 `unknown` 作為 `storage`。
5. 系統應允許批次以保存方式「未設定」（`storage` 為 null）存在（由 M2 照片入庫與內部呼叫建立），並應使 `GET /ingredients?storage=unknown` 僅回 `storage` 為 null 的批次。
6. 系統應於建立時，若未提供 `purchase_date` 則以台北今日填入。
7. 系統應於建立時驗證 `catalog_id` 存在、`category_ids` 皆存在且啟用；不符時應回 400。
8. 系統應於修改時允許保留該批次已有但已停用的分類，不得因此拒絕該次修改。
9. 系統應於建立時，若名稱經同義詞正規化後為別名、未提供 `expiry_date`，且冰箱已有同標準名的 remaining 批次，合併至該既有批次而不新增（見 BR-M3-03）。
10. 系統不得因別名合併而在提供 `expiry_date` 時合併批次。
11. 系統應以 `PATCH` 只更新請求中出現的欄位；請求為空物件、含非可空欄位為 `null`、含未知欄位、或日期格式非 `YYYY-MM-DD`（含年份小於 1000）時應回 400。
12. 系統應將 `notes` 限制為不超過 65535 位元組、`shelf_life` 為 1～40 字元的字串。
13. 系統應於 `DELETE /ingredients/{id}` 以軟刪除（設定 `deleted_at`）處理；刪除後該批次不得出現在任何讀取與查詢。
14. 系統應於 `GET /ingredients` 支援 `status`、`category_id`、`keyword`、`storage`、`sort_by`（status、category、purchase_date、expiry_date、opened_date、name）、`order`、`include_depleted`、`days` 查詢參數，預設 `sort_by=status`、`order=asc`、`include_depleted=false`、`days=3`；排序鍵為 null 的項目應排在最後。
15. 系統應於回應中每批次包含 `status`、`category_ids`、`batch_source`、`expiry_source`、`review_pending`、`shelf_life`、`updated_at`（UTC）與非 null 的 `notes`（無備註為空字串）。
16. 系統應僅接受 `PATCH` 將 `review_pending` 設為 `false`，不得接受 `true` 或其他值；`POST /ingredients` 不得接受 `review_pending`。

**驗收準則**
- Given 會員 A 建立食材 X；When 會員 B 對 X 呼叫 GET、PATCH、DELETE；Then 皆回 404，且 B 的 `GET /ingredients` 為空陣列（`tests/test_pg_inventory.py`）。
- Given 管理者 token；When `GET /ingredients`；Then 回 403（同上）。
- Given 一筆含已停用分類的食材；When 管理者停用該分類；Then `GET /ingredients/categories` 不含該分類，`GET /ingredients/{id}` 的 `category_ids` 仍含該分類 id，且以同分類新增食材回 400（同上）。
- Given 請求 `PATCH /ingredients/{id}` body 為 `{}`；Then 回 400（同上）；Given body 為 `{"storage":"frozen"}`；Then 回 200 且 `expiry_date` 不變。
- Given `IngredientCreate` 缺 `storage`、`PATCH` 帶 `storage:null`、`notes:null`、`quantity:3`、`expiry_date:"2026-2-3"` 或 `"0999-01-01"`；Then 驗證失敗（`tests/test_inventory_schemas.py`）。
- Given 冰箱有 remaining「地瓜」；When 新增「蕃薯」且無 `expiry_date`；Then 回傳該既有批次；When 帶 `expiry_date`；Then 新增獨立批次；When 新增「地瓜」本名；Then 新增獨立批次（`tests/test_inventory_domain.py`）。
- Given 一筆食材已刪除；When `GET /ingredients/{id}`；Then 回 404（`tests/test_pg_inventory.py`）。
- Given 建立食材時帶明天的 `expiry_date` 且未指定來源；Then `status` 為 `expiring`、`expiry_source` 為 `label`（同上）。

**備註**
- PRD 文字「保存方式三選一或未設定」：實作上「未設定」只能由 M2 `POST /ingredients/photo-intake` 與內部 `add_batch` 產生（`tests/test_pg_photo_intake.py` 驗證 `storage` 為 null），`POST /ingredients` 與 `PATCH` 不接受。保留 PRD 狀態「完成」。
- `POST /ingredients` 在別名合併時回 201 與既有批次，非 200。

#### FR-M3-02　庫存狀態與已用完不可恢復

| 屬性 | 內容 |
|---|---|
| 優先級 | P0 |
| 狀態 | 完成 |
| PRD | §6.3 |
| 介面 | API-016 `POST /ingredients/{id}/consume`（另 API-014 `PATCH` 的 `stock_status`） |
| 實作 | `backend/inventory/interface/router.py`, `backend/inventory/domain/stock_batch.py`, `backend/inventory/domain/events.py`, `backend/inventory/application/use_cases.py`, `backend/inventory/infrastructure/repository.py`, `backend/notifications/rules.py`, `backend/recipes/application/candidates.py`, `frontend/src/inventory.ts` |
| 驗證 | `tests/test_pg_inventory.py`, `tests/test_inventory_domain.py`, `tests/test_inventory_schemas.py`, `tests/test_pg_household.py`, `tests/test_recipes_meal_plan_domain.py` |

**規格**
1. 系統應將 `stock_status` 限制為 `remaining`、`depleted` 兩值；`consume` 的 body 只接受 `{"stock_status": ...}`，其他值（如 `partial`、`false`、`null`）或多餘欄位應回 400。
2. 系統應於 `consume` 將 remaining 批次改為 depleted，並回 200 與更新後食材。
3. 系統不得讓 depleted 批次回到 remaining：`consume` 嘗試恢復時應回 409 `CONFLICT`；`PATCH` 嘗試恢復時應回 400 `VALIDATION_ERROR`，訊息為「已用完不可恢復有剩餘，請新增食材」。
4. 系統應使對 depleted 批次再次送 `depleted` 的請求冪等：回 200、內容相同，且不新增 usage log。
5. 系統應於每次實際狀態變更寫入一筆 `ingredient_usage_logs`（`before_status`、`after_status`）。
6. 系統不得將 depleted 批次列入：預設食材清單、即將到期清單、首頁統計、效期通知、推薦可用庫存。
7. 系統應僅在 `include_depleted=true` 時於 `GET /ingredients` 回傳 depleted 批次；其 `status` 應為 `depleted`。
8. 系統應於 `consume`、`PATCH` 修改前以列鎖讀取該批次，以避免並行修改。

**驗收準則**
- Given remaining 食材；When `consume {"stock_status":"depleted"}` 兩次；Then 兩次回應內容相同，`ingredient_usage_logs` 該食材筆數為 1（`tests/test_pg_inventory.py`）。
- Given depleted 食材；When `consume {"stock_status":"remaining"}`；Then 409；When `PATCH {"stock_status":"remaining"}`；Then 400（同上）。
- Given depleted 食材；When `GET /ingredients`；Then 為空；When `?include_depleted=true`；Then 1 筆；When `GET /dashboard?days=1`；Then `ingredient_count` 為 0（同上）。
- Given 一筆當天到期且已 consume 的食材與另一筆明天到期並 consume 的食材；When 讀取 `/notifications`；Then 兩者皆不出現（`tests/test_pg_household.py`，通知屬 M1，M3 僅提供資料）。
- Given `StockBatch` 為 depleted；When `change_status("remaining")`；Then 拋出 `DepletedCannotRestock` 且 events 為空（`tests/test_inventory_domain.py`）。
- Given `Consume(stock_status="partial")`、`False`、`None`，或 `Consume(stock_status="remaining", quantity=1)`；Then 驗證失敗（`tests/test_inventory_schemas.py`）。
- Given depleted 食材；When 推薦完成料理引用它；Then 不可用（`tests/test_recipes_meal_plan_domain.py` 的 `ensure_stock_usable`，屬 M4 的使用端驗證）。

**備註**
- 推薦可用庫存池由 `inventory.remaining_batches(..., include_expired=False)` 取得（`backend/recipes/application/candidates.py`），只含 remaining、未過期且有到期日者。「不列入推薦」無專屬的 M3 端對端測試，由上列使用端測試間接支持。

#### FR-M3-03　即將到期清單

| 屬性 | 內容 |
|---|---|
| 優先級 | P0 |
| 狀態 | 完成 |
| PRD | §6.3 |
| 介面 | API-017 `GET /ingredients/expiring` |
| 實作 | `backend/inventory/interface/router.py`, `backend/inventory/domain/expiry.py`（`expiry_status`）, `backend/kernel/clock.py`（`today_tw`）, `backend/kernel/deps.py`（`days_value`）, `frontend/src/inventory.ts`, `frontend/src/notifications.ts` |
| 驗證 | `tests/test_pg_inventory.py`, `tests/test_inventory_schemas.py`（`test_expiry`）, `tests/test_pg_household.py` |

**規格**
1. 系統應以台北日期（UTC+8、無日光節約）作為「今天」計算效期狀態。
2. 系統應將批次的 `status` 判定為：depleted（狀態為用完）；unknown（無 `expiry_date`）；expired（`expiry_date` 早於今天）；expiring（`expiry_date` 距今天不超過 `days` 天，含當天）；其餘為 fresh。
3. 系統應於 `GET /ingredients/expiring` 僅回 `status` 為 `expiring` 的批次，不含已過期者，依 `expiry_date`、`id` 升冪排序。
4. 系統應接受 `days` 為 1、3、5，預設 3；其他值應回 400「days 僅接受 1、3、5」。
5. 系統應於每筆回應含 `category_ids` 與所有食材欄位（同 FR-M3-01 規格 15）。
6. 系統可於前端提供「即將到期」檢視（`#4/expiring`）與天數切換。

**驗收準則**
- Given `today`；When `expiry_status("remaining", today-1, today)`；Then `expired`；`None` 則 `unknown`；`today` 且 `days=1` 則 `expiring`；`today+1`、`days=1` 則 `expiring`；`today+2`、`days=1` 則 `fresh`；`depleted` 則 `depleted`（`tests/test_inventory_schemas.py`）。
- Given 一筆明天到期的食材；When `GET /ingredients/expiring?days=1`；Then 回傳僅該筆的 id（`tests/test_pg_inventory.py`）。
- Given `days=2` 或其他非 1、3、5 的值；Then 回 400（`tests/test_pg_household.py` 於 `/notifications?days=2` 驗證同一 `days_value` 規則）。

**備註**
- `/ingredients/expiring` 與 M1 `/notifications` 的差別：前者只含 expiring；後者另含 expired（`backend/notifications/rules.py`）。
- `days` 限制出自共用依賴 `days_value`；`GET /ingredients/expiring?days=2` 本身無專屬測試。

#### FR-M3-04　首頁食材與效期統計

| 屬性 | 內容 |
|---|---|
| 優先級 | P0 |
| 狀態 | 完成 |
| PRD | §6.3 |
| 介面 | API-010 `GET /dashboard` |
| 實作 | `backend/inventory/interface/router.py`, `backend/inventory/infrastructure/read_queries.py`（`pending_shopping_count`）, `backend/main.py`（註冊採買待買計數）, `frontend/src/dashboard.ts` |
| 驗證 | `tests/test_pg_inventory.py`, `tests/test_pg_shopping.py` |

**規格**
1. 系統應於 `GET /dashboard` 回傳 `ingredient_count`、`expired_count`、`unknown_expiry_count`、`expiring_count`、`shopping_pending_count`、`expiring_items`。
2. 系統應僅以該會員、未刪除、remaining 的批次計算統計；depleted 與已刪除批次不得計入。
3. 系統應使 `ingredient_count` 等於 remaining 批次總數（含已過期與效期未知者）。
4. 系統應使 `expiring_items` 與 `expiring_count` 對應同一組 `status=expiring` 批次，依 `expiry_date`、`id` 升冪排序。
5. 系統應接受 `days` 為 1、3、5，預設 3；其他值回 400。
6. 系統應於 `shopping_pending_count` 回傳會員待買採買項目數（由 M7 提供計數函式）；未註冊計數函式時應為 0。

**驗收準則**
- Given 一筆明天到期的 remaining 食材；When `GET /dashboard?days=1`；Then `expiring_count` 為 1（`tests/test_pg_inventory.py`）。
- Given 該食材被 consume；When `GET /dashboard?days=1`；Then `ingredient_count` 為 0（同上）。
- Given 會員新增採買項目；When `GET /dashboard`；Then `shopping_pending_count` 隨待買數變動（測試中依序為 3、2；`tests/test_pg_shopping.py`）。
- `expired_count`、`unknown_expiry_count` 的數值無專屬斷言（來源未載明專屬測試）。

**備註**
- `shopping_pending_count` 屬 M7 資料，M3 僅透過 `set_pending_shopping_counter` 接收函式，避免庫存層反向依賴採買層。

#### FR-M3-05　食材分類清單

| 屬性 | 內容 |
|---|---|
| 優先級 | P0 |
| 狀態 | 完成 |
| PRD | §6.3 |
| 介面 | API-018 `GET /ingredients/categories`（擴充：`scope=all\|recognition`） |
| 實作 | `backend/inventory/interface/router.py`, `backend/food_knowledge/api.py`（`list_categories`）, `backend/food_knowledge/domain/reference_lists.py`（`OFFICIAL_CATEGORIES`）, `backend/main.py`（OpenAPI 合併 `scope` 參數）, `frontend/src/inventory.ts`, `frontend/src/photo-intake.ts` |
| 驗證 | `tests/test_pg_inventory.py`, `tests/w2_m2_smoke.py`（腳本）, `tests/test_api.py` |

**規格**
1. 系統應於 `GET /ingredients/categories` 回傳啟用中的分類陣列，每筆含 `id`、`name`、`active`，依 `id` 升冪。
2. 系統應於 `scope=recognition` 僅回傳「蛋、豆、海鮮、肉、蔬菜」五類中目前啟用者，並依此順序排列。
3. 系統應使 `scope` 預設為 `all`；其他值應回 400。
4. 系統不得回傳已停用的分類。
5. 系統應限已登入會員呼叫。

**驗收準則**
- Given 管理者新增分類 N；When 會員 `GET /ingredients/categories`；Then 含 N；When 管理者刪除（停用）N；Then 不含 N（`tests/test_pg_inventory.py`）。
- Given 已種子化的資料庫；When `GET /ingredients/categories?scope=recognition`；Then 名稱依序為 `["蛋","豆","海鮮","肉","蔬菜"]`（`tests/w2_m2_smoke.py`，需 mock 服務與 PG，非 pytest 自動收集）。
- Given 路由登錄；Then `("GET","/ingredients/categories")` 存在（`tests/test_api.py`）。

**備註**
- `scope=recognition` 屬 M2 擴充，已合併進 Swagger（`backend/main.py`）；無專屬 pytest，只有 `tests/w2_m2_smoke.py`。

#### FR-M3-06　食材品種字典搜尋

| 屬性 | 內容 |
|---|---|
| 優先級 | P2 |
| 狀態 | 完成 |
| PRD | §6.3 |
| 介面 | API-019 `GET /ingredients/catalog` |
| 實作 | `backend/inventory/interface/router.py`, `backend/food_knowledge/api.py`（`search_catalog`）, `frontend/src/inventory.ts` |
| 驗證 | `tests/test_api.py`（路由存在）；功能行為無自動化測試 |

**規格**
1. 系統應於 `GET /ingredients/catalog` 回傳品種陣列，每筆含 `id`、`name`、`category_ids`（僅含啟用中分類），有預設單位時另含 `default_unit`，依 `id` 升冪。
2. 系統應支援 `keyword`：若關鍵字經同義詞正規化後不同於原字串，以正規化後名稱完全相等比對；否則以不分大小寫的子字串比對。
3. 系統應支援 `category_id` 篩選，且只比對啟用中的分類。
4. 系統應於 `keyword` 含 `\x00` 時回 400「keyword 不合法」。
5. 系統應限已登入會員呼叫。

**驗收準則**
- Given 關鍵字空白；When 呼叫；Then 回全部品種。
- Given 關鍵字含 `\x00`；When 呼叫；Then 回 400。
- 以上行為無自動化測試；`tests/test_api.py` 僅確認路由已登記。

**備註**
- 無專屬測試；PRD 附錄 B 將其與 FR-M3-01～06 合併歸入 `tests/test_pg_inventory.py`、`tests/test_inventory_schemas.py`、`tests/test_api.py`，但前兩者未涵蓋 catalog。

#### FR-M3-07　效期估算

| 屬性 | 內容 |
|---|---|
| 優先級 | P1 |
| 狀態 | 完成 |
| PRD | §6.3 |
| 介面 | API-020 `POST /ingredients/estimate-expiry`（`storage` 選填、新增 `shelf_life`、回應含 `recommended_storage`，屬選填欄位擴充）；建立路徑另見 API-012 |
| 實作 | `backend/inventory/domain/expiry.py`, `backend/inventory/domain/factory.py`, `backend/inventory/application/use_cases.py`, `backend/inventory/interface/schemas.py`（`Estimate`）, `backend/food_knowledge/domain/storage_rules.py`, `backend/data/storage_rules.json`, `backend/inventory/api.py`（`estimate_expiry`）, `frontend/src/inventory.ts`, `frontend/src/photo-intake.ts`, `frontend/src/shopping_actions.ts` |
| 驗證 | `tests/test_m3_w2_storage.py`, `tests/test_inventory_domain.py`, `tests/test_photo_intake.py`, `tests/test_pg_inventory.py` |

**規格**
1. 系統應於 `POST /ingredients/estimate-expiry` 要求 `name` 與 `purchase_date`（`YYYY-MM-DD`），並接受選填 `storage`、`opened_date`、`shelf_life`。
2. 系統應回傳 `estimated_date`、`recommended_storage`、`days`、`basis`、`warning`（及 `source`）；無法推得的日期與 `basis` 為 null。
3. 系統應以「購買日加上天數」計算 `estimated_date`。
4. 系統應以下列優先序決定天數：（a）請求帶有可明確解析的 `shelf_life` 時，以包裝天數；（b）否則依食材與保存方式查 `storage_rules.json`。
5. 系統應僅將「N 天」「N 日」「N days」（N 為 1～3650 的整數，允許前後空白）視為可明確解析的 `shelf_life`。
6. 系統不得在 `shelf_life` 有內容但無法明確解析時改用規則表天數；應回 `estimated_date` 為 null 並提示依包裝或人工確認。
7. 系統應於食材無規則，或所選保存方式在規則表標為「—」（不建議）時，回 `estimated_date` 為 null 並提示手動輸入或改選保存方式。
8. 系統應於 `storage` 省略（未知保存方式）時，採食材的 `default_storage` 估算，並於 `recommended_storage` 回該預設；食材無規則時 `recommended_storage` 為 null。
9. 系統應使別名與其標準名得到相同估算結果。
10. 系統不得讓泛稱「蛋」套用「雞蛋」的規則。
11. 系統應於建立食材且未提供 `expiry_date` 時，依相同規則估算，成功則 `expiry_source` 為 `estimated`，失敗則 `expiry_source` 為 `unknown` 且 `expiry_date` 為 null。
12. 系統應於建立食材且提供 `expiry_date`、`expiry_source` 為預設 `unknown` 時，將 `expiry_source` 設為 `label`；該行為在 `estimate_missing=false` 時不套用。
13. 系統應於估算日期超出可表示範圍時，於建立食材回 400「估算日期超出範圍」。
14. 系統應於回應 `warning` 與 `basis` 表明保存天數為提醒、不代表食品安全保證，包裝標示優先。
15. 系統應於重啟後載入規則檔修改（規則檔於每個行程載入一次）。

**驗收準則**
- Given 「雞蛋」冷藏、購買日 2026-12-10；When 估算；Then `estimated_date` 為 2026-12-24、`days` 為 14、`basis` 非空（程式實測；`tests/test_pg_inventory.py` 僅驗證「蛋」為 null）。
- Given 「菠菜」冷藏、購買日 2026-12-23；Then `days` 為 3、`estimated_date` 為 2026-12-26、`basis` 含「估算」（`tests/test_m3_w2_storage.py`）。
- Given 規則檔把菠菜冷藏改為 4 並重新載入；Then 估算為 2026-12-27（同上）。
- Given 「蕃薯」與「地瓜」同購買日；Then 兩者結果完全相同（同上）。
- Given 「雞胸肉」常溫；Then `estimated_date` 為 null、`recommended_storage` 為 `refrigerated`、`warning` 含「不建議」（同上）。
- Given 「蛋」冷藏；Then `estimated_date` 為 null（同上、`tests/test_pg_inventory.py`）。
- Given 「高麗菜」`storage` 為 null、購買日 2026-12-22；Then `recommended_storage` 為 `refrigerated`、`estimated_date` 為 2026-12-27；改 `frozen` 為 2027-02-20；「未知測試食材」的 `recommended_storage` 為 null（`tests/test_photo_intake.py`）。
- Given 建立「高麗菜」冷藏，購買日 2026-12-22 且無 `expiry_date`；Then `expiry_date` 為 2026-12-27、`expiry_source` 為 `estimated`；帶 `expiry_date` 2026-12-24 且無來源 → `label`（`tests/test_inventory_domain.py`）。
- Given `shelf_life:"3天"` 且 `estimate_missing=false`；Then `expiry_date` 為 null、`expiry_source` 為 `unknown`（同上）。
- Given 購買日 9999-12-30；Then 建立拋出 `EstimateOutOfRange`（同上）。
- Given `shelf_life:"約三天"`；Then `estimated_date` 為 null（程式實測；無專屬測試）。
- Given `shelf_life:"3天"`、雞蛋冷藏、購買日 2026-12-10；Then `estimated_date` 為 2026-12-13（程式實測；無專屬測試）。

**備註**
- `opened_date` 為接受但不參與計算的欄位（`estimate_expiry` 一律以購買日為起算日）。W1 筆記表中「板豆腐：開封後 3 天」與「未開封依包裝」在現行規則檔中無對應實作；現行規則檔板豆腐冷藏為 5 天（`basis: estimated`）。
- 原始筆記寫「起算日算第 1 天」；測試與實作皆為「購買日 + N 天」（雞蛋 14 天：12-10 → 12-24）。本檔以測試為準。
- `storage_rules.json` 目前 201 筆食材（主檔 200 樣加「雞蛋」），共 603 條保存方式規則，其中 602 條 `basis` 為 `estimated`、1 條（雞蛋冷藏）為 `reference`。
- PRD 證據欄列 `docs/features/archive/inventory/api-draft.md`，該檔已移至 `docs/features/archive/inventory/api-draft.md`。

#### FR-M3-08　批次來源追蹤

| 屬性 | 內容 |
|---|---|
| 優先級 | P1 |
| 狀態 | 完成；目前無法區分 M2 確認入庫與手動新增 |
| PRD | §6.3 |
| 介面 | API-012 `POST /ingredients`、M7 `POST /shopping/restock`（`batch_source` 為回應欄位，不可由請求指定） |
| 實作 | `alembic/versions/0002_m3_batch_source.py`, `backend/inventory/infrastructure/models.py`, `backend/inventory/domain/factory.py`, `backend/inventory/application/use_cases.py`, `backend/inventory/api.py`（`add_batch`）, `backend/shopping/actions.py`, `backend/intake/interface/router.py` |
| 驗證 | `tests/w2_m2_smoke.py`（腳本，斷言 `batch_source`）；無 pytest 專屬斷言 |

**規格**
1. 系統應於每筆食材保存 `batch_source`，值為 `confirmed_intake`、`shopping_restock` 或 null。
2. 系統應於 `POST /ingredients`、M2 `POST /ingredients/photo-intake` 建立的批次記為 `confirmed_intake`。
3. 系統應於 M7 `POST /shopping/restock` 建立的批次由後端記為 `shopping_restock`。
4. 系統不得允許請求直接指定 `batch_source`（`IngredientCreate`、`IngredientPatch` 不含此欄位）。
5. 系統應使 `batch_source` 與 `expiry_source`（`label`／`estimated`／`unknown`）為互相獨立的欄位。
6. 系統應使遷移前的既有紀錄 `batch_source` 為 null，遷移不得回填資料。
7. 系統應以資料庫 CHECK 限制 `batch_source` 為 null 或上述兩值。
8. 系統應於 API 回應中包含 `batch_source`。

**驗收準則**
- Given 全新資料庫；When 套用 `0002`；Then `ingredients.batch_source` 存在、可空，且 CHECK `ck_ingredients_batch_source` 限定 `confirmed_intake`、`shopping_restock`（`alembic/versions/0002_m3_batch_source.py`）。
- Given M7 買完入庫已勾選項目；Then 新批次 `batch_source` 為 `shopping_restock`（程式：`backend/shopping/actions.py`；`tests/test_pg_m7採買與比價.py` 未斷言此欄位）。
- Given M2 確認入庫後讀取；Then `batch_source` 為 `confirmed_intake`（`tests/w2_m2_smoke.py`）。
- Given 以 `POST /ingredients` 手動新增；Then 同為 `confirmed_intake`（程式：`add_batch` 預設 `source`），此即 PRD 所述「無法區分 M2 確認入庫與手動新增」的限制。

**備註**
- 無 pytest 自動化斷言 `batch_source` 值；僅 `tests/fixtures/models_snapshot.json` 鎖定欄位存在。

#### FR-M3-09　食材數量（以備註代替）

| 屬性 | 內容 |
|---|---|
| 優先級 | P2（假設） |
| 狀態 | 部分：以備註文字代替數量欄位 |
| PRD | §6.3 |
| 介面 | API-012 `POST /ingredients` 的 `notes`（另 API-014 `PATCH`） |
| 實作 | `backend/inventory/interface/schemas.py`（`notes`）, `backend/meal_planning/application/stock.py`（解析）, `backend/meal_planning/domain/allocation.py`, `backend/inventory/api.py`（`labelled_batches`） |
| 驗證 | `tests/test_weekly.py`（`allocate` 分配）；備註文字解析本身無專屬測試 |

**規格**
1. 系統不得在 M3 提供數量欄位（`IngredientCreate`、`IngredientPatch` 不接受 `quantity`，額外欄位應回 400）。
2. 系統應保存使用者於 `notes` 輸入的文字（至多 65535 位元組），並於 API 回應以字串回傳。
3. 系統應使 M6 僅在備註含恰好一行符合「庫存：數量 單位」格式（單位為 公斤、公克、克、kg、g、公升、毫升、ml、cc、l、顆、粒；全形或半形冒號）時，才視為有數量。
4. 系統不得讓 M6 對下列批次扣抵：未標包裝（`label`）效期者、已過期者、備註數量缺漏或出現多行者、單位無法換算者。
5. 系統不得因 M6 排週、保存或加入採買而修改任何庫存資料。

**驗收準則**
- Given `IngredientPatch(quantity=3)`；Then 驗證失敗（`tests/test_inventory_schemas.py`）。
- Given 已知庫存與七餐需求；When `allocate`；Then 豆腐可扣 250 克且重複呼叫結果相同（`tests/test_weekly.py`）。
- Given 備註為多行或缺數量；Then 該批不扣抵（程式：`fridge()` 的 `len(matches) != 1`；無專屬測試）。

**備註**
- PRD Q8 與 V1.3.6 規劃新增正式數量欄位，屆時取代備註解析，須另版契約。
- PRD 證據欄列的 `docs/features/archive/weekly-menu/weekly-menu.md` 現為 `docs/features/archive/weekly-menu/weekly-menu.md`。
- 「僅標示包裝效期者可扣抵」依 `labelled_batches`（`expiry_source == 'label'`）；此細節 M6 筆記寫作「只有估計效期不扣抵」。

## 4.3.4 業務規則與資料需求

| 編號 | 規則 | 說明 | 來源／實作 |
|---|---|---|---|
| BR-M3-01 | 一筆一批 | 每筆 `ingredients` 代表一次購買的一種食材批次；不計算數量 | `w1-api-draft.md`「批次與來源」；`backend/inventory/domain/stock_batch.py` |
| BR-M3-02 | 已用完不可恢復 | depleted 不得回 remaining；要補貨須新增批次；`consume` 回 409、`PATCH` 回 400 | `StockBatch.change_status`；`use_cases._status_conflict`；`tests/test_pg_inventory.py` |
| BR-M3-03 | 別名合併 | 名稱正規化後不同於標準名、未帶 `expiry_date`，且已有同標準名 remaining 批次時，不新增、回既有批次；帶 `expiry_date` 或本名相同則新增 | `backend/inventory/domain/factory.py`；`tests/test_inventory_domain.py` |
| BR-M3-04 | 效期來源 | `label`（包裝／使用者指定日期）、`estimated`（M3 估算）、`unknown`；建立時有日期且來源預設為 `unknown` 則記為 `label`；估算成功記 `estimated`，失敗記 `unknown` | `factory.register`；`tests/test_inventory_domain.py`、`tests/test_photo_intake.py` |
| BR-M3-05 | 批次來源 | `batch_source` 為 `confirmed_intake`、`shopping_restock`、null（遷移前）；由後端設定，與 `expiry_source` 分開 | `0002_m3_batch_source.py`；`backend/shopping/actions.py` |
| BR-M3-06 | 效期狀態 | depleted → unknown → expired → expiring（含當天、`days` 天內）→ fresh；以台北日期計算 | `backend/inventory/domain/expiry.py`；`backend/kernel/clock.py` |
| BR-M3-07 | 軟刪除 | `deleted_at` 不為 null 的批次不參與任何查詢；usage log 保留 | `repository.get`／`list_rows` 條件；`tests/test_pg_inventory.py` |
| BR-M3-08 | 預設保存方式 | 建立時 `storage` 為 null 且食材有規則時，採規則的 `default_storage`（此路徑僅限內部 `add_batch`，API 建立必填 `storage`） | `factory.register`；`tests/test_inventory_domain.py` |
| BR-M3-09 | 估算天數範圍 | 規則表天數須為 1～3650 的整數或「—」；包裝 `shelf_life` 同範圍；規則檔格式錯誤則載入失敗 | `backend/food_knowledge/domain/storage_rules.py`；`parse_shelf_life` |
| BR-M3-10 | 規則檔結構 | `schema_version` 為 1；每食材含三種保存方式、各含 `days`、`basis`（`reference`／`estimated`）、`source`；`test_storage_json_covers_exact_200_name_master` 要求規則檔食材為主檔 200 樣加「雞蛋」 | `tests/test_m3_w2_storage.py` |
| BR-M3-11 | 稽核日誌 | 每次狀態變更寫一筆 `ingredient_usage_logs`；料理完成（M4）即使狀態不變也記錄 | `StockBatch.pull_events`；`repository.save`；`tests/test_pg_inventory.py` |
| BR-M3-12 | 審核標記 | `review_pending` 僅由 M2 照片入庫設為 true；`PATCH` 只能設回 false | `IngredientPatch`；`tests/test_pg_photo_intake.py` |

**資料表與欄位**

| 資料表 | 欄位／內容 | 讀寫 | 遷移 |
|---|---|---|---|
| `ingredients` | `id`、`user_id`、`catalog_id`、`name`(≤80)、`storage`、`batch_source`、`review_pending`、`shelf_life`(≤40)、`stock_status`、`purchase_date`、`expiry_date`、`opened_date`、`expiry_source`、`notes`、`deleted_at`、`created_at`、`updated_at` | M3 讀寫；M1 通知、M4、M6、M7 經 `backend/inventory/api.py` 存取 | `0001_baseline`（基礎）、`0002`（`batch_source`＋CHECK）、`0010`（`review_pending`、`shelf_life`） |
| `ingredient_categories` | `ingredient_id`、`category_id`（複合主鍵） | M3 讀寫 | `0001_baseline` |
| `ingredient_usage_logs` | `user_id`、`ingredient_id`、`cooking_id`、`before_status`、`after_status` | M3 以 SQL 寫入（未映射 ORM） | `0001_baseline` |
| `food_catalog`、`food_categories`、`food_catalog_categories` | 品種字典與分類 | M3 唯讀（經 `food_knowledge`） | `0001_baseline`、`0009_m2_seafood_category.py`（新增海鮮分類，屬 M2） |
| `notifications` | 以 `ingredient_id` 關聯食材 | M1 擁有；M3 提供資料 | — |

備註：`0005_shelf_life_rules.py` 建立、`0006_drop_shelf_life_rules.py` 移除的 `shelf_life_rules` 表為已廢棄的 M4 W1 嘗試，現行效期規則來源為 `storage_rules.json`。`docs/database/erd-and-dictionary.md` 的 `ingredients` 欄位表尚未列出 `batch_source`、`review_pending`、`shelf_life`，與現行 ORM 不一致。

## 4.3.5 介面需求

**使用者介面**（頁碼為 `frontend/src/member.ts` 的 hash 路由，對應 PRD UI-xxx）

| UI | 畫面 | 與 M3 相關功能 | 實作 |
|---|---|---|---|
| UI-003 `#3` 首頁總覽 | 食材與效期統計、最近食材預覽（取 4 筆、依到期日升冪、排除已用完） | FR-M3-04 | `frontend/src/dashboard.ts` |
| UI-004 `#4` 我的冰箱、`#4/expiring` | 清單、篩選（分類、保存方式、效期狀態、關鍵字、天數）、排序、「包含已用完食材」、即將到期檢視 | FR-M3-01、03、05 | `frontend/src/inventory.ts` |
| UI-005 `#5`、`#5/{id}`、`#5/recognize` | 食材登記／修改表單：分類多選、品種字典連結、「請求效期估算」按鈕、效期來源選單、備註 | FR-M3-01、05、06、07 | `frontend/src/inventory.ts`、`frontend/src/photo-intake.ts` |
| UI-006 `#6/{id}` | 食材詳細：顯示效期來源、庫存狀態；「標記已用完」「標記有剩餘」（用完後隱藏）、刪除；提示「已用完不可恢復有剩餘；需要補貨請新增食材。效期資訊不代表食用安全」 | FR-M3-02 | `frontend/src/inventory.ts` |
| UI-018 `#18` 效期通知中心 | 通知屬 M1；資料來源為 M3 批次 | （M1） | `frontend/src/notifications.ts` |

**軟體介面**（前綴 `/api/v1`；均需會員 Bearer token）

| API-ID | 方法與路徑 | operationId | 成功狀態 | 實作的錯誤 |
|---|---|---|---|---|
| API-010 | `GET /dashboard` | `get_dashboard` | 200 | 400（`days` 不合法）、401、403 |
| API-011 | `GET /ingredients` | `get_ingredients` | 200 | 400（`days`、`status`、`sort_by`、`order`、`storage`、`include_depleted` 值不合法、`keyword` 含 `\x00`）、401、403 |
| API-012 | `POST /ingredients` | `post_ingredients` | 201 | 400（驗證、分類／品種不存在、估算日期超出範圍）、401、403 |
| API-013 | `GET /ingredients/{id}` | `get_ingredients_id` | 200 | 401、403、404 |
| API-014 | `PATCH /ingredients/{id}` | `patch_ingredients_id` | 200 | 400（含嘗試恢復已用完）、401、403、404 |
| API-015 | `DELETE /ingredients/{id}` | `delete_ingredients_id` | 200（訊息） | 401、403、404 |
| API-016 | `POST /ingredients/{id}/consume` | `post_ingredients_id_consume` | 200 | 400、401、403、404、409 `CONFLICT` |
| API-017 | `GET /ingredients/expiring` | `get_ingredients_expiring` | 200 | 400、401、403 |
| API-018 | `GET /ingredients/categories` | `get_ingredients_categories` | 200 | 400（`scope` 不合法）、401、403 |
| API-019 | `GET /ingredients/catalog` | `get_ingredients_catalog` | 200 | 400、401、403 |
| API-020 | `POST /ingredients/estimate-expiry` | `post_ingredients_estimate_expiry` | 200 | 400、401、403 |

- 錯誤格式遵循 `{"success":false,"error":{code,message}}`（PRD NFR-COMP-01）。400 為 `VALIDATION_ERROR`，404 為 `NOT_FOUND`，409 為 `CONFLICT`；401、403 的錯誤碼由 `authorized`（`backend/identity`）決定，本檔來源未載明。
- 固定字串路由（`/ingredients/expiring`、`/categories`、`/catalog`、`/estimate-expiry`）須在 `/ingredients/{id}` 之前註冊（`router.py` 註解）。
- 端點狀態碼清單以 `docs/api/endpoint-catalog.md` 為準；該檔對 API-011～020 的目錄狀態為「有程式／實機待驗」。API-012 於目錄列 201、400、401、403、500；`API-016` 列有 409。
- 擴充：`GET /ingredients/categories` 的 `scope`、`POST /ingredients/estimate-expiry` 的 `storage` 選填與 `shelf_life`、回應 `recommended_storage`（`backend/main.py` 合併進 Swagger；`scope` 與 `estimate-expiry` 擴充在 `docs/api_extensions.md` 與 `scripts/check_structure.py` 中查無登記，來源未載明）。
- 內部（非 HTTP）介面 `backend/inventory/api.py`：`add_batch`、`remaining_batches`、`expiring_batches`、`labelled_batches`、`names_expiring_between`、`lock_batch`、`record_cooking_use`、`present`、`estimate_expiry`、`set_pending_shopping_counter`；M2、M4、M6、M7、M1 一律經此入口，不直接操作 M3 資料表。

**外部資料**

| 資料 | 位置 | 說明 |
|---|---|---|
| 保存規則 | `backend/data/storage_rules.json` | `schema_version` 1；`disclaimer`、`references`、`foods`（201 筆）；每食材含 `category`、`default_storage`、三種保存方式的 `days`／`basis`／`source`。僅雞蛋冷藏標 `reference`（來源：食藥署網頁），其餘標 `estimated`（來源欄「估算」）。可編輯，重啟生效 |
| 食材主檔 | `backend/data/ingredients-200.csv`、`backend/data/ingredient_names_200.json` | 200 樣標準名；`tests/test_m3_w2_storage.py` 要求與規則檔一致 |
| 同義詞 | `backend/food_knowledge/domain/synonyms.py` | 別名正規化與標準名，供別名合併與估算 |
| 外部參考來源 | 規則檔 `references`、W1 筆記表 | 食藥署、FoodSafety.gov、各大學 Extension；公開上線前的資料授權見 PRD NFR-DATA-01 |

## 4.3.6 模組非功能需求與限制

| 編號 | 類別 | 需求 | 現況 |
|---|---|---|---|
| NFR-M3-01 | 安全／隔離 | 食材資料依會員隔離，不信任前端傳入的使用者（見 PRD NFR-SEC-02） | 完成；`authorized(claims)` 與 `user_id` 條件；`tests/test_pg_inventory.py` 跨會員案例 |
| NFR-M3-02 | 相容性 | 原 V1.3.5 的 API-010～020 path、method、operationId、必填欄位不變；新增僅為選填欄位或擴充（見 PRD NFR-COMP-01） | 完成；`tests/test_api.py`、`tests/test_api_snapshot.py`、`scripts/check_structure.py` |
| NFR-M3-03 | 資料正確 | 「今天」一律以台北日期（UTC+8）計算 | 完成；`backend/kernel/clock.py` |
| NFR-M3-04 | 並行 | 修改與標示用完前以列鎖讀取該批次 | 完成；`repository.get(for_update=True)`；PRD NFR-PERF-03 指出全域 `authorized()` 對 users 的 `FOR UPDATE` 使同會員請求序列化（未做改善） |
| NFR-M3-05 | 可用性 | 不依賴外部服務；效期估算為本機規則檔查詢（見 PRD NFR-AVL-01） | 完成 |
| NFR-M3-06 | 資料授權 | 保存規則的外部來源須於上線前確認授權並顯名（見 PRD NFR-DATA-01） | 部分；W1 筆記表列來源網址，現行 JSON 僅雞蛋冷藏有來源網址 |
| NFR-M3-07 | 效能 | 回應時間目標 | 無基準（來源未載明；TBD） |
| NFR-M3-08 | 食品安全聲明 | 效期為保存提醒，不構成食品安全保證 | 完成；`warning`、`basis` 文字與 UI-006 提示 |
| NFR-M3-09 | 架構 | 其他模組只能透過 `backend/inventory/api.py` 存取庫存 | 完成；`tests/test_layering.py`（context 之間只經 api 模組互通） |

## 4.3.7 已知限制與未完成項目

- FR-M3-08：目前無法區分 M2 確認入庫與手動新增，兩者皆為 `confirmed_intake`（PRD 狀態「完成；目前無法區分…」）。
- FR-M3-09：數量以備註單行「庫存：300克」代替，狀態「部分」；PRD Q8（M3 負責人）與 V1.3.6 規劃新增正式欄位，取代備註解析；解析本身無專屬測試。
- PRD UI-022、K12（辨識歷史與修正表）、K13（通知只在查詢時生成；缺效期來源不估；不宣稱推播或真實期限）屬鄰近模組，M3 無對應程式。
- `estimate-expiry` 的 `opened_date` 參數不影響結果；W1 筆記表「板豆腐開封後 3 天、未開封依包裝」未實作，現行規則為冷藏 5 天（估算）。
- W1 筆記表的天數（高麗菜 7、菠菜 2、小白菜 2、牛番茄常溫 2、雞胸肉 1、豬肉片 3）與現行 `storage_rules.json`（5、3、3、3、2、2）不同；現行以 JSON 為準，筆記表為歷史基準。
- 規則檔 603 條規則中 602 條為估算值，非權威來源；公開上線前須確認來源授權（NFR-DATA-01）。
- `GET /ingredients/catalog`、`GET /dashboard` 的 `expired_count`／`unknown_expiry_count`、`days` 於 `/ingredients/expiring` 的非法值、`scope=recognition` 皆缺 pytest 專屬斷言（見各 FR 驗證）。
- `tests/w2_m2_smoke.py` 為需 mock 服務的腳本，不由 pytest 自動收集；`tests/test_pg_*.py` 需 `FRESHCHEF_PG_TEST=1` 與隔離 PG（5434）。
- PRD 證據欄中的 `docs/features/archive/inventory/api-draft.md`、`docs/features/archive/weekly-menu/weekly-menu.md` 路徑現已移至 `docs/features/archive/`。
- `docs/database/erd-and-dictionary.md` 的 `ingredients` 欄位表缺 `batch_source`、`review_pending`、`shelf_life`。
- 效能目標、可用率目標：TBD。

## 4.3.8 來源對照

| 原始筆記段落 | 本檔位置 |
|---|---|
| `archive/inventory/api-draft.md` 狀態列（後端契約草案，前端待確認） | 歷史紀錄，未轉為需求：現已有前端實作（4.3.5 UI） |
| 同上「批次與來源」表與遷移說明 | FR-M3-08；BR-M3-01、05；4.3.4 資料表 |
| 同上 HTTP API：`POST /ingredients/estimate-expiry`（欄位、`shelf_life` 解析、回應、起算日、無規則 null、不構成安全保證） | FR-M3-07；4.3.5 軟體介面 |
| 同上 HTTP API：`POST /ingredients`（`shelf_life`、`batch_source=confirmed_intake`） | FR-M3-01、07、08 |
| 同上「既有庫存 API」清單（含已用完不可恢復、軟刪除、會員隔離） | FR-M3-01、02、03、04 |
| 同上「M2／M7 對接」 | FR-M3-08；UC-M3-24；FR-M3-07 規格 11、12 |
| 同上「W1 保存預設」表與板豆腐說明 | 4.3.7（與現行規則檔差異）；FR-M3-07 備註；外部資料 |
| `archive/recommendation/expiry-estimation.md` 開頭調整說明（移除 M3 W1 功能、`shelf_life_rules` 建立與移除、`/estimate-expiry` 曾恢復為一律無法估算） | 歷史紀錄，未轉為需求：僅用於 4.3.4 備註（`0005`、`0006`）；現行規則見 FR-M3-07 |
| 同上「已知限制」中「今日推薦直接讀 `ingredients` 表」 | 歷史紀錄，未轉為需求：現已改走 `backend/inventory/api.py`（FR-M3-02 備註） |
| 同上其餘章節（推薦、排序、同義詞、過敏、少油少鹽、營養、部署、授權、測試、檔案） | 屬 M4 章節 |
| `archive/photo-intake/overview.md`「操作流程」中向 M3 查建議、批次入庫 `estimate_expiry`、豬五花肉片共用豬肉片規則 | FR-M3-07（規格 8、11、備註）；UC-M3-23；FR-M3-01 備註 |
| 同上「部署與資料庫」中遷移 `0010`（`review_pending`、`shelf_life`） | 4.3.4 資料表；BR-M3-12 |
| 同上「插圖資產與交接」、「驗收與版本收斂」、辨識彈窗與六格 UI、Gemini 設定 | 屬 M2 章節 |
| `archive/weekly-menu/weekly-menu.md`「庫存扣抵與預算估算」（備註「庫存：300克」） | FR-M3-09；UC-M3-25 |
| 同上其餘章節（週菜單、偏好、換菜、保存取回、採買） | 屬 M6 章節 |
| `archive/shopping-pricing/store-integration.md` 買完入庫（`/shopping/restock` 寫入 `ingredients`） | FR-M3-08；UC-M3-24；其餘屬 M7 章節 |
