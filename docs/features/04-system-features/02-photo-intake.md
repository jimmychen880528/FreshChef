# 4.2 M2 拍照辨識入庫

> 文件控制：模組 M2 拍照辨識入庫｜PRD 章節 §5.2（US-M2-01、US-M2-02）、§6.2（FR-M2-01 至 FR-M2-10）、§7（NFR-SEC-03、NFR-PRI-02、NFR-COST-01、NFR-COMP-03）｜主要來源：[overview.md](../archive/photo-intake/overview.md)、[local-setup.md](../archive/photo-intake/local-setup.md)、[category-lexicon.md](../archive/photo-intake/category-lexicon.md)｜契約：`docs/W2_M2_API.yaml`、`docs/W2_PHOTO_INTAKE_API.yaml`、`docs/api_extensions.md`

## 4.2.1 說明與優先級

M2 讓會員拍一張食材或收據照片，由伺服器端設定的外部視覺模型（Gemini）產生候選食材，會員在確認彈窗核對、修改後，才以單一交易批次寫入庫存。價值在於降低登記食材的成本（PRD §2 痛點 P1），同時保證使用者確認前不寫入庫存（PRD 目標 G5）。

整體優先級：含 P0（FR-M2-02、04、06、08）、P1（FR-M2-01、03、05、07）、P2（FR-M2-09、10）。

範圍邊界：本模組不含庫存 CRUD 與效期估算規則本體（M3）、辨識原圖與人工修正的歷史表（FR-M2-10，未做）、UI-022 AI 料理 Q 版生成（無契約，暫緩）、供應商以外的離線或本機辨識。

## 4.2.2 使用情境與刺激／回應

| 編號 | 刺激（使用者或系統動作） | 預期回應 | 關聯需求 |
|---|---|---|---|
| SC-M2-01 | 已登入會員於辨識頁選擇模式 food，勾選同意並上傳 ≤5 MiB 的 JPEG/PNG | 回 200，含 `items`（六欄）、`purchase_date`（請求當下台灣日期）、`category_suggestions`；庫存筆數不變 | FR-M2-01、06 |
| SC-M2-02 | 同上但 mode=receipt | 回應契約與 food 相同 | FR-M2-01 |
| SC-M2-03 | 辨識成功且有候選 | 前端自動開啟本張照片的確認彈窗，每批最多 6 項 | FR-M2-04、06 |
| SC-M2-04 | 會員於彈窗按「儲存」 | `POST /ingredients/photo-intake` 回 201，整批寫入，`review_pending=true`；成功卡片自 UI 移除，超過 6 項則顯示下一批 | FR-M2-04、05 |
| SC-M2-05 | 一批內任一筆失敗（例如無效分類） | 回 400，整批不寫入；彈窗保留並顯示錯誤，候選保留 | FR-M2-04、06 |
| SC-M2-06 | 會員按「取消」或儲存失敗 | 未存候選保留在辨識頁清單，可點「核對後入庫」進入單筆編輯 | FR-M2-06 |
| SC-M2-07 | 未勾選同意（`consent` 缺少或不為 1）且伺服器已設定金鑰與模型 | 回 400 `M2_CONSENT_REQUIRED`，不外送、不扣額度 | FR-M2-02、08 |
| SC-M2-08 | 上傳超過 5 MiB、像素過大、非 JPEG/PNG、動圖、空檔或表單含多餘欄位 | 分別回 413、413、415、415、400、400，不外送 | FR-M2-01 |
| SC-M2-09 | 伺服器未設定 `GEMINI_API_KEY` 或 `M2_GEMINI_MODEL`（或模型名不合法） | 回 503 `SERVICE_UNAVAILABLE`，M2 停用，網站其餘功能可用 | FR-M2-07 |
| SC-M2-10 | 供應商回額度不足 | 回 429 `M2_QUOTA_EXCEEDED`（訊息：Gemini 額度不足，請聯絡維運人員） | FR-M2-07 |
| SC-M2-11 | 供應商逾時 | 回 504 `M2_TIMEOUT`，不自動重送 | FR-M2-07 |
| SC-M2-12 | 供應商憑證或權限錯誤（含上游以 400 回 `API_KEY_INVALID`） | 回 503 `M2_PROVIDER_AUTH` | FR-M2-07 |
| SC-M2-13 | 會員當日辨識次數已達 `M2_DAILY_USER_LIMIT`，或全站已達 `M2_DAILY_GLOBAL_LIMIT` | 回 429 `M2_QUOTA_EXCEEDED`（訊息：今日照片辨識次數已達上限，請明天再試），圖片不外送 | FR-M2-08 |
| SC-M2-14 | 會員再次上傳與本頁面工作階段已辨識過的相同位元組圖片 | 顯示「此圖片曾辨識過，仍可再次辨識」，仍可辨識並追加卡片 | FR-M2-06 |
| SC-M2-15 | 辨識結果含五類範圍外的名稱（如水果、乳品） | 該組不出現在公開 `items` 與 `category_suggestions` | FR-M2-03 |
| SC-M2-16 | 會員於「我的冰箱」點入庫卡上的「未修改」 | 進入詳編；以 `PATCH` 送 `review_pending=false` 後清除標記 | FR-M2-05 |
| SC-M2-17 | 顯示候選或庫存卡片 | 依名稱顯示食材插圖，缺圖依分類替代 | FR-M2-09 |
| SC-M2-18 | 重新整理、關閉頁面或登出 | 未儲存的辨識卡片清除 | FR-M2-06 |

## 4.2.3 功能需求

#### FR-M2-01　單張照片辨識（food／receipt）

| 屬性 | 內容 |
|---|---|
| 優先級 | P1 |
| 狀態 | 完成；真實 Gemini 僅少量手動試跑，Flash-Lite 待獨立驗收 |
| PRD | §6.2 |
| 介面 | API-021 `POST /ingredients/recognize`（契約由 `docs/W2_M2_API.yaml` 覆蓋合併；operationId `post_ingredients_recognize`） |
| 實作 | `backend/intake/interface/router.py`, `backend/intake/infrastructure/image_rules.py`, `backend/intake/infrastructure/m2_acl.py`, `backend/m2/team_recognition.py`, `frontend/src/recognition.ts` |
| 驗證 | `tests/test_w2_intake_workflow.py`, `backend/m2/tests/test_delivery.py`, `tests/w2_m2_smoke.py` |

**規格**
1. 系統應提供會員專用的 `POST /api/v1/ingredients/recognize`，查詢參數 `mode` 只接受 `food` 或 `receipt`，省略時為 `food`。
2. 系統應只接受 `multipart/form-data`，且表單只含單一 `file` 與 `consent` 兩個欄位；含其他欄位、缺少 `file` 或有多個 `file` 時，系統應回 400。
3. 系統應拒絕大於 5 MiB 的影像並回 413 `FILE_TOO_LARGE`；系統應以串流累計方式限制請求本體，不得僅信任 `Content-Length`。
4. 系統應拒絕空檔（400）、非靜態 JPEG/PNG 或損毀影像（415），以及像素數超過 20,000,000 者（413）。
5. 系統應在成功時回 `data.items`，每筆恰含六欄 `name`、`alternatives`、`category`、`expiry_date`、`storage_method`、`shelf_life`；契約 `alternatives` 至多 2 項。
6. 系統不得在公開回應的 `items` 中輸出 `confidence`。
7. 系統應在 `data` 內另回 `purchase_date`（收到請求當下的台灣日期，使用者入庫前可改）與 `category_suggestions`（與 `items` 同序，每組列出候選名稱與分類）。
8. 系統應使 food 與 receipt 兩種模式共用相同的回應契約。
9. 辨識結果為空時，系統應回 200 且 `data.items` 為空陣列。
10. 辨識成功且產生證據時，系統應將辨識證據寫入 `ocr_records`（status=`success`），不得寫入庫存；證據內容的完整欄位清單來源未載明。

**驗收準則**
- Given 已登入會員、已同意、Gemini 已設定；When 上傳 ≤5 MiB 的 PNG 並指定 mode=food；Then 回 200，`items[0]` 的鍵集合等於六欄集合，且不含 `confidence`（`test_food_and_receipt_share_contract_with_taiwan_purchase_day`）。
- Given 請求於 UTC 2026-12-18 15:59 開始、16:01 才讀完本體；When 辨識；Then `purchase_date` 為 `2026-12-18`（以請求開始時的台灣日期為準），且 receipt 模式回應與 food 相同（同一測試）。
- Given 上傳 `5 MiB + 1` 位元組；When 辨識；Then 回 413 且外部模型呼叫次數為 0（`test_file_and_pixel_limits`）。
- Given 上傳 5000×4001 的 JPEG；When 辨識；Then 回 413；Given 上傳空檔；Then 回 400（同一測試）。
- Given 上傳 GIF、動圖、損毀位元組或被截斷的檔案；When 辨識；Then 回 415（`test_image_type_invalid_and_multiple_frames`）。
- Given `mode=other`、欄位名為 `image`、以 JSON 本體或兩個 `file` 上傳；When 辨識；Then 皆回 400 且不呼叫模型（`test_multipart_and_mode_errors`）。
- Given 模型回傳 `{"ingredients": []}`；When 辨識；Then 回應為 `{"success": true, "data": {"items": []}}`（`test_empty_response`，該測試使用團隊交付時的獨立服務）。
- Given 系統 OpenAPI；When 讀取 `FoodRecognition.items`；Then 屬性與必填皆為六欄（`test_openapi_keeps_storage_method_and_excludes_confidence`）。

**備註**
- 內部候選驗證函式 `image_rules.validate_result` 限制名稱 1 至 80 字、`alternatives` 至多 3 項；契約對外 `maxItems` 為 2，兩者差異的原因來源未說明。
- `backend/m2/tests/test_delivery.py` 針對團隊交付的原始服務與 mock host，其中逾時與額度案例預期 503，與主站 `m2_acl.py` 的 504／429 映射不同，不作為 FR-M2-07 的驗收依據。
- `docs/W2_M2_API.yaml` 中 `x-implementation-status: planned`、`x-status-label: 待開發` 與程式現況（已實作）不一致。

#### FR-M2-02　外送同意閘門

| 屬性 | 內容 |
|---|---|
| 優先級 | P0 |
| 狀態 | 完成 |
| PRD | §6.2 |
| 介面 | API-021 `POST /ingredients/recognize` |
| 實作 | `backend/intake/infrastructure/m2_acl.py`, `backend/intake/interface/router.py`, `frontend/src/recognition.ts` |
| 驗證 | `tests/test_w2_intake_workflow.py`, `backend/m2/tests/test_delivery.py`, `tests/test_recognition_quota.py` |

**規格**
1. 系統應僅在表單 `consent` 值恰為 `1` 時才呼叫外部模型。
2. `consent` 缺少或不為 `1` 時，系統應回 400 `M2_CONSENT_REQUIRED`，且外部呼叫次數為 0。
3. 系統應將單次授權綁定當前請求圖片的 SHA-256；外送內容與授權摘要不一致時，系統不得外送。
4. 前端應於送出前要求勾選同意（欄位 `consent`），並在圖片更換、移除或模式切換時重設勾選。
5. 前端應於辨識頁顯示提醒：圖片會送給伺服器設定的 AI，請先移除姓名、電話、地址及付款資訊。

**驗收準則**
- Given Gemini 已設定、`consent` 缺少；When 上傳；Then 回 400 `M2_CONSENT_REQUIRED`，transport 呼叫次數 0（`test_models_and_repeat_upload_without_ledger` 中 `recognize(data, False, mode).status_code == 400`）。
- Given `consent=0` 或 `consent=1` 出現兩次；When 上傳；Then 視為未同意（`router.py` 以 `form.getlist("consent") == ["1"]` 判斷）。無對應自動化測試。
- Given 授權回呼拒絕；When 辨識；Then 不送出、不結算（`test_denied_authorization_or_budget_never_sends`，該測試針對團隊交付服務）。
- Given 前端表單未勾選；When 呼叫 `recognitionForm`；Then 擲出「請先確認圖片傳送告知」，不送出請求（`frontend/src/recognition.ts`；`scripts/check_frontend.py` 是否涵蓋此案例，來源未載明）。

**備註**
- 判斷順序：未設定金鑰或模型時先回 503，其次才檢查同意（`m2_acl.build_service` 內 `recognize`）。因此 PRD US-M2-02「回 400」僅在供應商已設定時成立。

#### FR-M2-03　五類公開分類投影

| 屬性 | 內容 |
|---|---|
| 優先級 | P1 |
| 狀態 | 完成 |
| PRD | §6.2 |
| 介面 | API-021、API-018 `GET /ingredients/categories?scope=recognition`（operationId `get_ingredients_categories`） |
| 實作 | `backend/intake/infrastructure/category_projection.py`, `backend/m2/data/w2_recognition_categories.json`, `backend/food_knowledge/api.py`, `backend/inventory/interface/router.py`, `scripts/build_w2_category_lexicon.py` |
| 驗證 | `tests/test_w2_category_lexicon.py`, `tests/test_w2_intake_workflow.py` |

**規格**
1. 系統應只在公開回應中輸出蛋、豆、海鮮、肉、蔬菜五類的候選；不屬於五類的候選組不得出現在 `items` 與 `category_suggestions`。
2. 系統應以內部順位的第一個可公開候選作為該組首選，並以其分類作為 `items[].category`。
3. 當該組原首選被排除而由備選遞補時，系統不得把包裝證據（效期、保存方式、保存期限）歸給遞補的候選。
4. 系統應載入 `w2_recognition_categories.json` 的標準名與別名作為公開分類補充詞表；具體食材名稱不得經俗名映射成其他品種。
5. 系統應在 `GET /ingredients/categories` 帶 `scope=recognition` 時僅回五種辨識入庫分類；預設 `scope=all`。
6. 系統不得因詞表而改動 Adapter 原證據、基本食材對照、正式 ID、資料庫或請求回應欄位。

**驗收準則**
- Given 詞表內每個標準名與別名；When 經 Adapter 與公開投影；Then 皆投影為詞表指定的分類（`test_every_shipped_standard_and_alias_projects`）。
- Given 17 個肉、豆、海鮮、蔬菜、蛋案例與芒果、白米、牛奶、牛肉麵、塑膠盒；When 投影；Then 前者分類符合預期，後者不出現在公開 `items`，且內部 `ingredient_groups` 證據保留全部 22 組（`test_category_suggestions`）。
- Given 一組候選為「芒果、鯖魚」且帶包裝日期；When 投影；Then `category_suggestions` 僅含鯖魚，`items[0].expiry_date` 為空、`alternatives` 為空（`test_recompute_by_candidate_and_keep_packaging_local`）。
- Given 詞表新增項目；When 投影；Then 原證據與首選的包裝證據保留，歧義別名不被自動對照（`test_original_evidence_and_first_candidate_packaging_are_preserved`、`test_supplement_preserves_scope_and_avoids_ambiguous_aliases`）。
- Given `GET /ingredients/categories?scope=recognition`；When 呼叫；Then 只回五類（路由簽章 `scope: Literal["all","recognition"]`）。此端點在 M2 範圍內無專屬自動化測試。

**備註**
- PRD 寫「詞表 645 標準名＋55 別名」，與 repo 現況不符：`backend/m2/data/w2_recognition_categories.json` 以腳本計數為 `names` 710 筆、`aliases` 83 筆。645／55 是封存筆記 2026-12-22 版的數字，之後有 v3 隱藏名稱覆核（見 4.2.8）。本檔保留 PRD 原文，待 PRD 更正。
- PRD 證據欄的 `docs/features/archive/photo-intake/category-lexicon.md` 已移至 `docs/features/archive/photo-intake/category-lexicon.md`。

#### FR-M2-04　批次確認入庫

| 屬性 | 內容 |
|---|---|
| 優先級 | P0 |
| 狀態 | 完成 |
| PRD | §6.2 |
| 介面 | 擴充 `POST /ingredients/photo-intake`（`docs/W2_PHOTO_INTAKE_API.yaml`；operationId `post_ingredients_photo_intake`） |
| 實作 | `backend/inventory/interface/router.py`, `backend/inventory/interface/schemas.py`, `backend/intake/interface/router.py`, `backend/intake/interface/schemas.py`, `frontend/src/photo-intake.ts` |
| 驗證 | `tests/test_photo_intake.py`, `tests/test_pg_photo_intake.py`, `tests/test_api.py` |

**規格**
1. 系統應提供會員專用的 `POST /api/v1/ingredients/photo-intake`，成功回 201 與已寫入的庫存陣列。
2. 系統應要求 `items` 含 1 至 6 筆；少於 1 或多於 6 筆時，系統應回 400。
3. 系統應拒絕契約外欄位（例如 `review_pending`）、空名稱、缺少 `purchase_date`、無效的 `storage` 值。
4. 系統應將整批寫入置於同一個會員交易；任一筆失敗時，系統應回滾整批，不得留下部分資料。
5. 系統應允許 `storage` 為 null，且在 `storage` 為 null 時不得捏造保存位置。
6. 當 `estimate_expiry=true` 且缺少有效日期時，系統應由後端依 M3 規則重算估算日，並將 `expiry_source` 記為 `estimated`。
7. 當 `estimate_expiry=false` 時，系統應使用人工指定的日期（來源記為 `unknown`），或在日期為空時保留缺值。
8. 當 `estimate_expiry` 省略且有 `shelf_life` 時，系統應沿用既有包裝處理（以 `shelf_life` 觸發估算）。
9. 每筆請求項目的欄位為 `name`、`purchase_date`、`storage`、`category_ids`、`expiry_date`、`estimate_expiry`、`shelf_life`。

**驗收準則**
- Given 1 筆與 6 筆候選；When 驗證 `PhotoIntakeBatch`；Then 通過，且未給 `storage` 時為 null（`test_valid_batch`）。
- Given 空陣列、7 筆、`purchase_date=null`、`storage="unknown"`、帶 `review_pending`、空名稱；When 驗證；Then 皆擲出驗證錯誤（`test_invalid_batch`）。
- Given 2 筆其中第 2 筆在寫入時失敗；When 呼叫；Then 交易回滾，呼叫序列為 begin、rollback（`test_atomic_batch_uses_one_member_transaction_and_preserves_unknown`）。
- Given 第 2 筆含不存在的 `category_ids`（`2**62`）；When 呼叫；Then 回 400，且 `GET /ingredients` 仍為空（含第 1 筆也回滾）（`test_photo_intake_persistence_atomicity_and_member_isolation`，需 `FRESHCHEF_PG_TEST=1`）。
- Given 高麗菜、冷藏、購買日 2026-12-22、缺有效日且 `estimate_missing=True`；When 入庫；Then 有效日 2026-12-27、來源 `estimated`；Given 包裝日 2026-12-24 且來源 `label`；Then 保留該日（`test_batch_recalculates_estimates_and_keeps_label_or_manually_cleared_date`）。
- Given `estimate_missing=False` 且帶 `shelf_life` 無日期；Then `expiry_date` 為 null（同一測試）。

**備註**
- 契約 `docs/W2_PHOTO_INTAKE_API.yaml` 的 `storage` 枚舉為 `refrigerated`、`frozen`、`room_temperature`、null。
- 路由內 `expiry_source` 由 `expiry_date` 與 `estimate_expiry` 的組合決定；單筆所有組合的完整真值表來源未載明。

#### FR-M2-05　入庫待核對標記與包裝保存期限

| 屬性 | 內容 |
|---|---|
| 優先級 | P1 |
| 狀態 | 完成 |
| PRD | §6.2 |
| 介面 | API-011～014 選填欄位 `review_pending`、`shelf_life` |
| 實作 | `alembic/versions/0010_inventory_review.py`, `backend/main.py`, `backend/inventory/interface/schemas.py`, `backend/inventory/interface/presenters.py`, `frontend/src/inventory.ts` |
| 驗證 | `tests/test_photo_intake.py`, `tests/test_pg_photo_intake.py` |

**規格**
1. 系統應將經 `photo-intake` 建立的每筆庫存標為 `review_pending=true`（UI 顯示「未修改」）。
2. 系統應將手動新增的庫存 `review_pending` 設為 false。
3. 系統應僅接受 `PATCH` 的 `review_pending=false` 以清除標記；值為 true、null、0 或 "false" 時，系統應拒絕。
4. 系統不得在建立請求（`IngredientCreate`）中接受 `review_pending`。
5. 系統應保存包裝保存期限文字 `shelf_life`（字串，長度 1 至 40，去除前後空白）。
6. 系統應僅允許原會員讀取與修改自己的待核對標記；其他會員的存取應回 404。
7. 既有資料的 `review_pending` 預設應為 false。

**驗收準則**
- Given 會員 A 以 `photo-intake` 入庫兩筆；When 查回；Then `review_pending` 皆為 true，第 2 筆 `shelf_life` 為 `5 天` 且 `expiry_source` 為 `estimated`（`test_photo_intake_persistence_atomicity_and_member_isolation`）。
- Given 會員 B；When `GET`／`PATCH` A 的食材；Then 回 404，且 A 的 `review_pending` 仍為 true（同一測試）。
- Given A 送 `PATCH {"name":"已核對雞蛋","review_pending":false}`；Then 名稱更新且 `review_pending` 為 false（同一測試）。
- Given `IngredientPatch(review_pending=True|None|0|"false")`；Then 擲出驗證錯誤；`IngredientPatch(review_pending=False)` 通過（`test_review_cleared_only_explicitly`）。
- Given 手動 `POST /ingredients`；Then 回應 `review_pending` 為 false（`test_pg_photo_intake`）。

**備註**
- PRD 證據欄僅列 alembic `0010` 與 `backend/main.py`；`backend/main.py` 內為 OpenAPI 擴充欄位登記（約第 143 至 150 行），並非資料欄位實作本體。
- 「未修改」標籤的前端呈現位置（PRD UI 欄 4、6）未逐一確認前端字串。

#### FR-M2-06　辨識結果不自動入庫

| 屬性 | 內容 |
|---|---|
| 優先級 | P0 |
| 狀態 | 完成 |
| PRD | §6.2 |
| 介面 | API-021 |
| 實作 | `backend/intake/interface/router.py`, `frontend/src/recognition.ts`, `frontend/src/photo-intake.ts` |
| 驗證 | 無專屬自動化測試；辨識端點不入庫的行為僅由 Mock 驗收記錄佐證，批次入庫行為見 `tests/test_photo_intake.py` |

**規格**
1. 系統不得因 `POST /ingredients/recognize` 而新增、修改或刪除任何庫存列；該端點只可寫入辨識證據（`ocr_records`）。
2. 前端應在使用者於確認彈窗按「儲存」之前，不呼叫 `photo-intake`。
3. 使用者取消彈窗或儲存失敗時，前端應保留尚未儲存的候選卡片，且可由清單「核對後入庫」進入單筆編輯。
4. 前端應在儲存成功後，只移除該批已儲存的卡片。
5. 前端應將辨識卡片保存於當前頁面工作階段；重新整理、關閉頁面或登出時，卡片應被清除。
6. 前端應允許同一張圖重複辨識，依原始位元組 SHA-256 顯示重複提示，並以辨識完成順序追加卡片。

**驗收準則**
- Given 已有 N 筆庫存；When 辨識成功；Then 庫存筆數仍為 N（PRD US-M2-01；封存筆記「辨識完成時庫存維持原樣」，由 Mock 驗收記錄）。
- Given 彈窗中有候選；When 按取消；Then 候選保留於清單並可單筆核對（封存筆記「取消或失敗會保留尚未儲存的候選」，Chromium Mock 驗收，無自動化測試）。
- Given 儲存請求失敗；When 回應錯誤；Then 彈窗顯示錯誤文字、按鈕恢復可用、`onSaved` 不被呼叫（`frontend/src/photo-intake.ts` 的 catch 分支；無自動化測試）。

**備註**
- PRD 證據欄的 `docs/features/archive/photo-intake/overview.md` 已移至 archive 目錄。
- 辨識證據仍寫入 `ocr_records`；PRD NFR-PRI-02「不保存辨識原圖」指原圖，與此不矛盾，但 PRD 未說明證據表的保存範圍。

#### FR-M2-07　供應商錯誤映射

| 屬性 | 內容 |
|---|---|
| 優先級 | P1 |
| 狀態 | 完成 |
| PRD | §6.2 |
| 介面 | API-021 |
| 實作 | `backend/intake/infrastructure/m2_acl.py`, `backend/m2/gemini_e_core.py` |
| 驗證 | `tests/test_w2_intake_workflow.py`（停用路徑）, `backend/m2/tests/test_delivery.py`；逾時、額度、憑證三項映射在 `m2_acl` 層無自動化測試 |

**規格**
1. 系統應在未設定 `GEMINI_API_KEY` 或 `M2_GEMINI_MODEL`（或模型名不符 `gemini-[a-z0-9][a-z0-9.-]{0,79}`）時回 503 `SERVICE_UNAVAILABLE`，且不對外呼叫。
2. 供應商回額度不足時，系統應回 429 `M2_QUOTA_EXCEEDED`。
3. 供應商逾時時，系統應回 504 `M2_TIMEOUT`。
4. 供應商憑證或權限錯誤（HTTP 401、403，或上游 400 且含 `API_KEY_INVALID`）時，系統應回 503 `M2_PROVIDER_AUTH`。
5. 影像在供應商前處理階段不合法時，系統應回 415 `UNSUPPORTED_MEDIA_TYPE`。
6. 系統不得在任何供應商錯誤後自動重送。
7. 系統不得在錯誤回應中保留上游錯誤本文。
8. 系統應使錯誤回應格式為 `{"success": false, "error": {"code", "message"}}`。

**驗收準則**
- Given 未設定金鑰，或有金鑰但 `model=""`；When 辨識；Then 回 503 `SERVICE_UNAVAILABLE`，transport 呼叫次數為 0（`test_models_and_repeat_upload_without_ledger` 的 `disabled(data, True).status_code == 503`；`test_provider_disabled_or_incomplete`）。
- Given 供應商 transport 擲出 `TimeoutError`；When 辨識；Then 回 504 `M2_TIMEOUT`，transport 僅被呼叫 1 次。無 `m2_acl` 層自動化測試。
- Given 供應商回 HTTP 429；When 辨識；Then 回 429 `M2_QUOTA_EXCEEDED`。同上，無自動化測試。
- Given 供應商以 HTTP 400 回 `API_KEY_INVALID`；When 辨識；Then 回 503 `M2_PROVIDER_AUTH`。同上，無自動化測試。

**備註**
- 供應商逾時值為 `TIMEOUT_SECONDS = 90`（`backend/m2/gemini_e_core.py`）。
- `backend/m2/tests/test_delivery.py::test_timeout_quota_and_invalid_json_keep_error_envelope` 預期逾時與額度皆為 503 `SERVICE_UNAVAILABLE`，這是團隊交付的獨立服務行為，與主站 `m2_acl.py` 的 504／429 不同；repo 內兩套行為並存，QA 應以 `m2_acl.py` 為準。
- PRD 標記為「完成」，但主站層三項映射缺少自動化測試，建議補測。

#### FR-M2-08　每日辨識次數上限

| 屬性 | 內容 |
|---|---|
| 優先級 | P0 |
| 狀態 | 完成：呼叫 Gemini 前扣次數，每會員每日 20、全站 500（`M2_DAILY_USER_LIMIT`／`M2_DAILY_GLOBAL_LIMIT`），超過回 429 `M2_QUOTA_EXCEEDED` |
| PRD | §6.2 |
| 介面 | API-021 |
| 實作 | `backend/intake/infrastructure/quota.py`, `backend/intake/interface/router.py`, `backend/intake/infrastructure/models.py`, `alembic/versions/0013_gemini_usage.py` |
| 驗證 | `tests/test_recognition_quota.py`, `tests/test_pg_recognition_quota.py` |

**規格**
1. 系統應在真正呼叫 Gemini 之前先扣一次當日額度並提交，扣次期間不得持鎖等待外部呼叫。
2. 系統應以台北日期（Asia/Taipei）計算「每日」。
3. 系統應限制每位會員每日 `M2_DAILY_USER_LIMIT` 次（預設 20）與全站每日 `M2_DAILY_GLOBAL_LIMIT` 次（預設 500）。
4. 環境變數值為空、非整數、0 或負數時，系統應退回預設值。
5. 任一上限已達時，系統應回 429 `M2_QUOTA_EXCEEDED`，且不得送出圖片。
6. 系統不得對「未設定金鑰或模型」與「未同意」的請求扣次數。
7. 呼叫 Gemini 後失敗或逾時，系統不得退回已扣的次數。
8. 系統應以資料庫層級序列化扣次，使並發會員不會超過全站上限。

**驗收準則**
- Given 額度已用盡、供應商可計費；When 以同意辨識；Then 回 429 `M2_QUOTA_EXCEEDED`，服務呼叫次數為 0，額度檢查次數為 1（`test_quota_exceeded_blocks_before_gemini`）。
- Given 額度已用盡，但（可計費、未同意）或（不可計費、已同意）；When 辨識；Then 額度檢查次數為 0（`test_no_quota_without_consent_or_provider`）。
- Given 有金鑰與有效模型；Then `build_service(...).billable` 為 True；金鑰或模型為空則為 False（`test_billable_only_when_key_and_model_configured`）。
- Given `M2_DAILY_USER_LIMIT` 為 `""`、`"5"`、`"0"`、`"-3"`、`"abc"`；Then 解析值依序為 20、5、20、20、20（`test_limit_parsing`）。
- Given 會員上限 3、全站上限 4；When 會員甲連續扣 4 次；Then 結果為 True、True、True、False；When 會員乙扣 1 次；Then True（全站累計 4）；再扣 1 次；Then False（全站上限）；資料表呈現 甲 3、乙 1（`test_member_and_global_daily_caps`，需 `FRESHCHEF_PG_TEST=1`）。

**備註**
- 資料表 `gemini_usage`（主鍵 `user_id`＋`usage_date`，`calls` ≥ 0）見 4.2.4。
- 此項對應 PRD 風險 R-01（Gemini 視覺呼叫無用量上限）。Gemini 文字與 Tavily 仍未設上限，不屬 M2（NFR-COST-01）。
- local-setup 筆記載明：Google 專案端額度仍是最後一道防線。

#### FR-M2-09　食材插圖

| 屬性 | 內容 |
|---|---|
| 優先級 | P2 |
| 狀態 | 完成 |
| PRD | §6.2 |
| 介面 | 無（前端） |
| 實作 | `frontend/src/ingredient-art.ts`, `frontend/src/ingredient-art-map.ts`, `frontend/public/assets/ingredients/` |
| 驗證 | `scripts/check_frontend.py`（涵蓋替代順序與個別名稱映射；張數與名稱數未見自動斷言） |

**規格**
1. 系統應提供 304 張 256×256 透明背景 WebP 食材插圖，放置於 `frontend/public/assets/ingredients/`，圖片內不得含文字或分類標籤。
2. 系統應提供 724 個 API 顯示名稱到插圖的對照（`ingredient-art-map.ts` 的 `names`）。
3. 系統應依序嘗試：名稱專屬圖、編輯別名對照、分類預設圖（`categoryDefaults`）、通用替代圖（`fallback`）。
4. 圖片載入失敗時，系統應改用下一個替代圖。
5. 系統應提供 `ingredientArtSources(name, category)` 與 `setIngredientArt(img, name, category)` 供其他模組使用。
6. 編輯食材時，系統應依目前名稱與分類重新查圖。
7. 圖庫對照僅供畫面，系統不得因此改變食材名稱、分類 ID、候選或食譜資料。

**驗收準則**
- Given 未收錄品名且分類為蔬菜；When 呼叫 `ingredientArtSources`；Then 檔名序列為 `vegetable_generic.webp`、`ingredient_generic.webp`（`scripts/check_frontend.py`）。
- Given 名稱 `constructor`；Then 第一個路徑為 `/assets/ingredients/ingredient_generic.webp`（同上）。
- Given 豬五花肉片（肉）；Then 第一個路徑為 `pork_belly_slice.webp`；Given 鯖魚切片（海鮮）；Then `fish_mackerel_fillet.webp`（同上）。
- Given `frontend/public/assets/ingredients/`；When 計數檔案；Then 為 304 個（本次撰寫時人工核對；無自動化斷言）。

**備註**
- `names` 724 筆對映到 275 個不同圖檔；「304 張」指資產檔數。
- 封存筆記稱正式圖庫已通過 304 ID、19 批、透明 256×256、指紋與缺圖測試，屬當時的人工驗收記錄；對應腳本是否仍在 repo 來源未載明。

#### FR-M2-10　辨識歷史與人工修正表

| 屬性 | 內容 |
|---|---|
| 優先級 | P2 |
| 狀態 | 未做，列 V1.3.6（K12） |
| PRD | §6.2 |
| 介面 | 無 |
| 實作 | `docs/operations/known-issues.md`（K12） |
| 驗證 | 無自動化測試 |

**規格**
1. 系統應保存每次辨識的原圖、失敗結果與使用者人工修正，並提供專用歷史表（TBD：欄位、保存期限、刪除與權限規則；K12 載明「V1.3.6 另案確認保存／刪除與權限」）。
2. 在本需求完成前，系統不得保存辨識原圖（NFR-PRI-02）。

**驗收準則**
- 無。需求尚未定案，驗收準則 TBD（待 V1.3.6 規格批准）。

**備註**
- 本項為 PRD 標註「未做」。目前僅有 `ocr_records`（辨識證據 JSONB）與 `status`，見 4.2.4，不構成原圖、失敗與修正的歷史表。規格第 1 項為待做需求，QA 不應據以測試現況。

## 4.2.4 業務規則與資料需求

| 編號 | 規則 | 說明 | 來源／實作 |
|---|---|---|---|
| BR-M2-01 | 確認前不入庫 | 辨識只產生候選；只有 `photo-intake` 會寫入庫存 | `backend/intake/interface/router.py` |
| BR-M2-02 | 逐張同意 | 每次請求必須帶 `consent=1`；授權綁定該圖片的 SHA-256 | `backend/intake/infrastructure/m2_acl.py` |
| BR-M2-03 | 影像限制 | ≤5 MiB、僅靜態 JPEG/PNG、像素 ≤20,000,000；food 模式經 `prepare_mobile_image` 前處理，receipt 模式轉為 JPEG（長邊 2400、品質 92）後再送外部模型 | `backend/intake/infrastructure/image_rules.py`、`m2_acl._prepare_receipt`、`backend/m2/camera_image.py` |
| BR-M2-04 | 購買日期預設 | 以請求開始時的台灣日期為預設，不讀取或推測收據交易日期 | `backend/intake/interface/router.py` |
| BR-M2-05 | 公開五類 | 僅蛋、豆、海鮮、肉、蔬菜；其他組不公開但內部證據保留 | `category_projection.py` |
| BR-M2-06 | 首選包裝證據歸屬 | 首選被排除時，包裝證據不歸給遞補候選 | `category_projection.project_recognition` |
| BR-M2-07 | 每批 1 至 6 筆 | 單一交易；任一失敗整批回滾 | `backend/intake/interface/schemas.py` |
| BR-M2-08 | 效期來源 | 有效日期缺失且 `estimate_expiry=true` 時由 M3 規則重算（`expiry_source=estimated`）；包裝日期為 `label`；人工為 `unknown` | `backend/intake/interface/router.py`、`backend/inventory/domain/expiry.py`、`backend/data/storage_rules.json` |
| BR-M2-09 | 保存方式可未知 | `storage` 為 null 時不捏造；缺保存方式或日期時，前端向 M3 查建議 | `frontend/src/photo-intake.ts` |
| BR-M2-10 | 保存方式擷取 | 包裝文字僅在無歧義、且前方未接「不／請勿／禁止」等否定詞時才擷取為常溫、冷藏、冷凍；原文保留於證據 | `frontend/src/intake-storage.ts` |
| BR-M2-11 | 待核對標記 | 經 `photo-intake` 的庫存 `review_pending=true`，僅可被 `PATCH` 設為 false | `backend/inventory/interface/schemas.py`、alembic `0010` |
| BR-M2-12 | 豬五花肉片 | 與豬肉片共用冷藏保存規則，但顯示與儲存名稱保留豬五花肉片 | `tests/test_photo_intake.py::test_pork_belly_slices_share_only_the_storage_rule` |
| BR-M2-13 | 每日額度 | 每會員 20、全站 500（環境變數可覆寫，非正整數退回預設）；以台北日期；呼叫前扣、失敗不退 | `backend/intake/infrastructure/quota.py` |
| BR-M2-14 | 不扣額度的情況 | 未設定金鑰或模型、未同意 | `backend/intake/interface/router.py` 的 `process` |
| BR-M2-15 | 不重送 | 供應商失敗後不自動重試 | `m2_acl.py` |
| BR-M2-16 | 不保存原圖 | 僅寫入辨識證據 JSONB | `save_food_evidence`、PRD NFR-PRI-02 |
| BR-M2-17 | 名稱長度 | 入庫 `name` 1 至 80 字（契約）；內部候選名稱 1 至 80 字且不含 NUL | `docs/W2_PHOTO_INTAKE_API.yaml`、`image_rules.name_ok` |

資料讀寫：

| 資料 | 內容 | 說明 |
|---|---|---|
| `ocr_records` | `id`、`user_id`、`result_json`（JSONB）、`status`（≤30 字）、`created_at` | 辨識成功後寫入證據（`status="success"`）；模型定義於 `backend/intake/infrastructure/models.py`，建表的 migration 本檔未逐一核對 |
| `gemini_usage` | `user_id`（FK users，ON DELETE CASCADE）、`usage_date`、`calls`（≥0），主鍵（`user_id`, `usage_date`）；索引 `gemini_usage_date` | alembic `0013_gemini_usage.py`；扣次使用 `pg_advisory_xact_lock(0x4D325155)` 序列化 |
| `ingredients.review_pending` | boolean，非空，預設 false | alembic `0010_inventory_review.py` |
| `ingredients.shelf_life` | varchar(40)，可空 | alembic `0010_inventory_review.py` |
| `food_categories` 的「海鮮」 | `INSERT ... ON CONFLICT DO NOTHING` | alembic `0009_m2_seafood_category.py`；downgrade 為空操作 |
| `ingredients`、`ingredient_categories` | 由 `photo-intake` 寫入 | 屬 M3 資料表；批次來源 `confirmed_intake` |
| `backend/m2/data/w2_recognition_categories.json` | 分類詞表（`version`、`sources`、`names`、`aliases`） | 唯讀執行資產 |
| `backend/data/storage_rules.json` | M3 保存規則 | 估算效期使用，唯讀 |

遷移順序（已核對 `down_revision`）：`0009`（接續 M5 的 `0008`）、`0010`（接續 `0009`）、`0013`（接續 `0012`）。

## 4.2.5 介面需求

### 使用者介面

| 畫面 | 路由 | 說明 | 實作 |
|---|---|---|---|
| UI-005 辨識頁 | `#5/recognize` | 選擇模式（食材照片／收據照片）、選檔、拍照（`capture="environment"`）、預覽與移除照片、同意勾選、「辨識候選」、候選卡片清單（核對後入庫／移除）、「手動新增食材」連結 | `frontend/src/recognition.ts` |
| 確認彈窗 | 辨識頁內 `dialog` | 每頁最多 6 項（`pageSize=6`）；六格顯示插圖、名稱、分類、保存方式、有效日期；取消／儲存；多批時顯示「儲存本批後將顯示下一批」 | `frontend/src/photo-intake.ts` |
| 冰箱列表與食材詳編 | PRD UI 欄 4、6 | 顯示「未修改」標記並可進入詳編 | `frontend/src/inventory.ts` |
| 插圖元件 | — | 候選卡片、確認彈窗、冰箱列表共用 | `frontend/src/ingredient-art.ts` |

互動規則：食材模式使用「選擇檔案」與「拍照」，收據模式使用原生檔案欄位；辨識中顯示「辨識中，請稍候…」；結果為空時顯示「請重新上傳食材或收據照片」；圖片預覽由使用者主動開啟，移除或切換後不回填舊圖。

### 軟體介面

| 方法與路徑 | operationId | 說明 | 狀態碼 |
|---|---|---|---|
| `POST /api/v1/ingredients/recognize?mode=food\|receipt` | `post_ingredients_recognize` | multipart：`file`、`consent=1` | 200、400、401、403、413、415、429、503、504；契約另列 500 |
| `POST /api/v1/ingredients/photo-intake` | `post_ingredients_photo_intake` | JSON `{items:[1..6]}` | 201、400、401、403、500（契約） |
| `GET /api/v1/ingredients/categories?scope=recognition` | `get_ingredients_categories` | 僅回五類 | 屬 API-018 契約 |
| `POST /api/v1/ingredients/estimate-expiry` | `post_ingredients_estimate_expiry` | 確認彈窗向 M3 查保存建議（支援未知保存方式） | 屬 M3 |
| `PATCH /api/v1/ingredients/{id}` | `patch_ingredients_id` | 以 `review_pending=false` 清除標記 | 屬 M3 |

錯誤碼對照（已於程式驗證）：

| HTTP | code | 觸發 |
|---|---|---|
| 400 | `VALIDATION_ERROR` | 一般驗證失敗（FastAPI 驗證錯誤統一為 400）、請求非 multipart、`file` 非單一、表單含未支援欄位 |
| 400 | `M2_CONSENT_REQUIRED` | 供應商已設定但 `consent` 缺少或不為 1 |
| 401 | `UNAUTHORIZED` | 登入憑證無效或已過期 |
| 403 | `FORBIDDEN` | 沒有此功能的使用權限 |
| 413 | `FILE_TOO_LARGE` | 檔案超過 5 MiB 或像素過大 |
| 415 | `UNSUPPORTED_MEDIA_TYPE` | 非靜態 JPEG/PNG 或影像無效 |
| 429 | `M2_QUOTA_EXCEEDED` | 每日上限已達或供應商額度不足 |
| 503 | `SERVICE_UNAVAILABLE` | 未設定金鑰或模型 |
| 503 | `M2_PROVIDER_AUTH` | 供應商憑證或權限錯誤 |
| 504 | `M2_TIMEOUT` | 供應商逾時 |

### 外部服務

| 項目 | 說明 |
|---|---|
| 提供者 | Google Gemini（`generativelanguage.googleapis.com/v1beta/models/{model}:generateContent`，固定 HTTPS 路徑） |
| `GEMINI_API_KEY` | 僅服務端環境提供；空白則 M2 停用。與網路食譜共用同一把金鑰 |
| `M2_GEMINI_MODEL` | M2 專用模型，須符合 `gemini-[a-z0-9][a-z0-9.-]{0,79}`；空白或不合法則 M2 停用。網路食譜讀 `GEMINI_MODEL`、推薦對話讀 `GEMINI_LLM_MODEL`，三者各自獨立 |
| `M2_DAILY_USER_LIMIT`、`M2_DAILY_GLOBAL_LIMIT` | 預設 20、500；`.env.example` 與 `compose.full.yaml` 皆有 |
| 逾時 | 90 秒（`TIMEOUT_SECONDS`），不跟隨轉址（`_NoRedirect`） |
| 失敗映射 | 見 FR-M2-07 與上表 |
| 啟動方式 | `docker compose -f compose.yaml -f compose.full.yaml up -d --build --wait`；更換金鑰或模型後以 `--no-deps --force-recreate api` 重建 API 容器；未初始化的測試庫需執行 `python -m scripts.seed` 以取得五類及其他主檔 |

## 4.2.6 模組非功能需求與限制

| 編號 | 類別 | 需求 | 現況 |
|---|---|---|---|
| NFR-M2-01 | 安全（NFR-SEC-03） | 影像 ≤5 MiB；請求本體上限含 multipart 開銷（`MAX_FILE + 65536`） | 完成；`image_rules.py`、`router.py` |
| NFR-M2-02 | 隱私（NFR-PRI-02） | 照片外送前逐張同意；不保存原圖；UI 提醒使用者先移除個資 | 完成 |
| NFR-M2-03 | 成本（NFR-COST-01） | 每會員每日 20、全站 500 次付費視覺呼叫 | 完成（僅 Gemini 視覺） |
| NFR-M2-04 | 相容性（NFR-COMP-03） | 桌面、手機直向、橫向、極窄視窗 | 部分：以 Chromium 模擬驗收，原生手機相機未測 |
| NFR-M2-05 | 相容性（NFR-COMP-01） | 新增 M2 端點與欄位只能是擴充或選填，並登記於 `docs/api_extensions.md` | 完成；`photo-intake` 已登記（`docs/api_extensions.md` 第 229 行） |
| NFR-M2-06 | 可用性（NFR-AVL-01） | 外部服務不可用時，核心流程仍可用；M2 停用不影響站台啟動 | 完成 |
| NFR-M2-07 | 效能 | 辨識端到端時間上限 | 來源未載明；僅知供應商逾時 90 秒 |
| NFR-M2-08 | 資料授權（NFR-DATA-01） | 詞表來源（食藥署候選、品質覆核）保留樣品編號 | 部分：來源已記錄，上線前授權確認 TBD |
| NFR-M2-09 | 並發 | 並發會員不得超過全站每日上限 | 完成；`pg_advisory_xact_lock` 序列化 |

## 4.2.7 已知限制與未完成項目

- FR-M2-10：辨識原圖、失敗與人工修正的歷史表未做，列 V1.3.6（K12）；保存、刪除與權限待另案確認（TBD）。
- FR-M2-01：真實 Gemini 僅少量手動試跑，Flash-Lite 待獨立驗收。
- NFR-COMP-03：原生手機相機未測；驗收時拍照入口以檔案模擬。
- 相似物種插圖僅為視覺示意；實機手機未於當輪驗收（封存筆記）。
- 詞表限制（封存筆記，當時母集）：28 個標準名與 182 個非標準名對照鍵未公開；原品質覆核的 1,252 個待審俗名未啟用；水果、乳品、油脂、調味料、完整料理與語義未確認名稱沿用範圍外處理。
- 效期估算：超出目前 M3 JSON 規則、所選保存方式未收錄、板豆腐未提供開封日時，估算日留白，由使用者手動填寫；雞肉丁、一般豆腐、番茄等粒度差異待確認後才擴充規則。
- M2 確認入庫與手動新增在庫存批次來源上無法區分（PRD FR-M3-08 備註）。
- 自動化測試缺口：FR-M2-07 主站層的逾時、額度、憑證映射；`consent` 非 1 的各種變體；`GET /ingredients/categories?scope=recognition`；前端取消與保留候選行為。
- PRD 差異觀察：詞表數量（PRD 645／55，實際 710／83）；PRD 證據欄舊路徑（已搬至 archive）；`docs/W2_M2_API.yaml` 的 `x-implementation-status: planned` 與現況不符；`backend/m2/tests/test_delivery.py` 與 `m2_acl.py` 的逾時／額度映射不同。
- 本機常駐站、圖庫桌面交付物與 `%LOCALAPPDATA%` 備份位於作者本機，不在 repo 內，無法驗證。

## 4.2.8 來源對照

| 原始筆記段落 | 本檔位置 |
|---|---|
| overview.md「操作流程」第 1 段（辨識頁、追加、SHA-256 提示、清除規則） | FR-M2-06（規格 5、6）、SC-M2-14、SC-M2-18 |
| overview.md「操作流程」第 2 段（確認彈窗、每批 6 項、取消保留、未修改入口） | FR-M2-04、FR-M2-05、FR-M2-06、SC-M2-03 至 06 |
| overview.md「操作流程」第 3 段（六格、保存方式三值、日期格式 `YYYY-MM-DD`） | 4.2.5 使用者介面、BR-M2-09、BR-M2-10 |
| overview.md「操作流程」第 4 段（M3 建議、`estimate_expiry`、估算來源） | FR-M2-04（規格 6 至 8）、BR-M2-08 |
| overview.md「操作流程」第 5 段（保存規則來源、豬五花肉片、44 個名稱重播） | BR-M2-12、4.2.7；44 個名稱的重播統計為歷史驗收記錄，未轉為需求 |
| overview.md「插圖資產與交接」 | FR-M2-09 |
| overview.md「部署與資料庫」（0009、0010、環境變數、未設定停用） | 4.2.4、4.2.5 外部服務、FR-M2-05、FR-M2-07 |
| overview.md「驗收與版本收斂」 | NFR-M2-04、4.2.7；備份路徑、容器退役、圖庫盤點 CSV 屬歷史紀錄，未轉為需求（交付與交接記錄） |
| local-setup.md 步驟 1 至 3（.env、金鑰、模型、seed、重建容器） | 4.2.5 外部服務「啟動方式」 |
| local-setup.md API-021 使用說明與「保留」項 | FR-M2-01、FR-M2-02、FR-M2-07 |
| local-setup.md「每日額度（2026-12-24 起）」 | FR-M2-08、BR-M2-13、BR-M2-14 |
| category-lexicon.md 首段與「2026-12-22 本機紀錄覆蓋修正」 | FR-M2-03；645／55 數字與重播統計為歷史記錄，與目前 repo 數量不同，見 FR-M2-03 備註 |
| category-lexicon.md「2026-12-21 初版套用與回退」 | 歷史紀錄，未轉為需求（部署與回退手冊，屬操作交接） |
| category-lexicon.md「詞表來源與維護」 | FR-M2-03（規格 4）、NFR-M2-08；維護指令為開發者操作，不入需求 |
| category-lexicon.md「離線驗收」 | FR-M2-03 驗收準則、4.2.7（詞表限制）；逐項統計為歷史驗收記錄 |
| category-lexicon.md「v3 隱藏名稱覆核」 | FR-M2-03（規格 1、4） |
