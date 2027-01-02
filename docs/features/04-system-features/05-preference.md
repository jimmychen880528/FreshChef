# 4.5 M5 評價與偏好

> 文件控制：模組 M5 評價與偏好｜PRD 章節 §5.2（US-M5-01）、§6.5（FR-M5-01～05）、§7、附錄 A｜主要來源 [`preference-memory.md`](../archive/preference/preference-memory.md)（2026-12-22 原始筆記，歷史紀錄）、`docs/api_extensions.md`「M5：會員星等與偏好記憶」、`backend/recipes/`、`backend/meal_planning/`｜事實基準：repo 程式碼優先於筆記。

## 4.5.1 說明與優先級

M5 讓會員對吃過的菜打 1～5 星，並把評價存成個人口味記憶。評價有三個入口（推薦或日記快照、共用食譜庫、已保存週計畫的某一天），共用同一張 `recipe_ratings`。評價回頭影響兩個地方：M4 今日推薦／對話的「套用偏好」開關，以及 M6 一週菜單（M6 的行為見 [4.6](06-weekly-menu.md)）。星等只代表個人口味，不是過敏或忌口設定，也不等於「已煮過」。

| 需求 | 優先級 | 狀態（同 PRD §6.5） |
|---|---|---|
| FR-M5-01 | P1 | 完成 |
| FR-M5-02 | P1 | 完成 |
| FR-M5-03 | P1 | 完成 |
| FR-M5-04 | P2 | 完成 |
| FR-M5-05 | P2 | 完成 |

範圍外（PRD §3.2 與來源）：評價不重新訓練 LLM，不需要 Colab，AI 停用時評價與偏好仍可用。

## 4.5.2 使用情境與刺激／回應

| 編號 | 刺激 | 預期回應 | 關聯需求 |
|---|---|---|---|
| S-M5-01 | 會員在食譜資料庫點第 4 顆星（正常） | `PUT /recipe-catalog/{id}/rating` 回 200，`data` 含 `preference_key`、`rating=4`、`recipe_id`；畫面顯示「已儲存」 | FR-M5-01 |
| S-M5-02 | 同一會員改點 2 星（修改） | 同一筆評價更新，`recipe_id` 與第一次相同，不新增第二筆 | FR-M5-01 |
| S-M5-03 | `stars` 為 0、6、1.5、`"5"`、`true` 或 `null`（錯誤） | 400 `VALIDATION_ERROR`，評價不變 | FR-M5-01 |
| S-M5-04 | 會員 B 對會員 A 的快照 id 送評價（越權） | 404 `NOT_FOUND`，A 的評價不變 | FR-M5-01 |
| S-M5-05 | 評價的共用食譜 id 不存在（錯誤） | 404 `NOT_FOUND` 「食譜不存在」 | FR-M5-01 |
| S-M5-06 | 網路請求失敗時點星（錯誤） | 畫面顯示「儲存失敗：…，請重試」，星數維持原狀，按鈕恢復可點 | FR-M5-01 |
| S-M5-07 | 對已保存計畫第 3 天評價（正常） | 200，回應結構同 S-M5-01；`GET /meal-plans/{id}` 該日 `rating` 變為新星數 | FR-M5-02 |
| S-M5-08 | 評價不存在的日序（例如計畫只有第 1～7 天，送第 9 天）（邊界） | 404 `NOT_FOUND` 「此日食譜不存在」 | FR-M5-02 |
| S-M5-09 | 食譜標 1 星、「套用偏好」開啟後重新推薦（正常） | 該菜不出現；`preferences` 為 `applied` | FR-M5-03 |
| S-M5-10 | 同一情境關閉「套用偏好」（正常） | 該菜照常出現，回應仍帶 `rating` | FR-M5-03 |
| S-M5-11 | 開啟「套用偏好」但會員尚無任何評價（邊界） | `preferences` 為 `no_data`，結果與未開啟相同；畫面顯示說明 banner | FR-M5-03 |
| S-M5-12 | 5 星的菜含家人過敏原，開啟「套用偏好」（安全） | 該菜仍被排除，星等不得覆蓋過敏／忌口 | FR-M5-03 |
| S-M5-13 | 只評價、未按「完成料理」，開啟料理日記（正常） | 日記出現該菜，`cooked=false`；庫存不變 | FR-M5-04 |
| S-M5-14 | 先評價、後來完成同一道菜（邊界） | 日記合併為一張卡，`cooked=true` 並帶 `cooked_count` | FR-M5-04 |
| S-M5-15 | `POST /meal-plans/preference-preview` 帶 `people=2`（正常） | 回 200，七天食譜陣列，不寫入 `weekly_meal_plans` | FR-M5-05 |
| S-M5-16 | `people` 超出 1～12，或沒有符合限制與廚具的食譜（錯誤） | 超出範圍 400；無食譜 422 `NO_FEASIBLE_PLAN` | FR-M5-05 |

## 4.5.3 功能需求

#### FR-M5-01　推薦快照與食譜庫食譜五星評價

| 屬性 | 內容 |
|---|---|
| 優先級 | P1 |
| 狀態 | 完成 |
| PRD | §6.5 |
| 介面 | `PUT /recipes/{id}/rating`（operationId put_recipe_rating）、`PUT /recipe-catalog/{id}/rating`（operationId put_recipe_catalog_rating）；讀取側 `GET /recipe-catalog`（get_recipe_catalog）、`GET /recipes/{id}`（get_recipes_id） |
| 實作 | `backend/recipes/interface/router.py`、`backend/recipes/interface/schemas.py`（`RecipeRatingInput`）、`backend/recipes/domain/rating.py`、`backend/recipes/domain/taste.py`（`catalog_key`、`snapshot_key`、`legacy_key`）、`backend/recipes/infrastructure/rating_store.py`、`backend/recipes/infrastructure/repositories.py`（`SqlRatingRepository`）、`backend/recipes/infrastructure/models.py`（`RecipeRating`）、`alembic/versions/0008_recipe_preferences.py`、`frontend/src/ratings.ts`、`frontend/src/recipes.ts`（UI 8、10、21） |
| 驗證 | `tests/test_recipe_preferences.py`、`tests/test_pg_recipe_preferences.py`、`tests/test_recipes_meal_plan_domain.py` |

**規格**
1. 系統應只接受 1 至 5 的整數作為 `stars`；0、6、小數、字串、布林、`null` 與額外欄位應回 400。
2. 系統應在同一會員、同一 `preference_key` 下只保存一筆評價，重新評價時更新星數，不得新增第二筆。
3. 系統應以 `(source, external_id)` 產生穩定的 `preference_key`，不得因菜名、份量改變而改變識別碼。
4. 系統應讓同一道菜的不同快照共用同一筆星等，重新評價時保留第一次評價的 `recipe_id`。
5. 系統應讓「推薦當下的網路食譜」與「已存入食譜庫的同一道網路食譜」得到相同的 `preference_key`。
6. 系統應在會員從共用食譜庫首次評價時建立該會員自己的食譜快照；此操作不得扣庫存，也不得記為已完成料理，且不受目前庫存與忌口篩選限制。
7. 系統應在 `PUT` 成功時回傳 `data: {preference_key, rating, recipe_id}`。
8. 系統不得讓會員評價或讀取他人的快照；他人快照 id 應回 404。
9. 系統應在 `GET /recipe-catalog` 回應每道食譜的 `preference_key` 與 `rating`，未評價時 `rating` 為 null；並支援 `offset`（0 起）、`q`（菜名搜尋，最長 80 字）、`limit`（1～1000）。
10. 系統不得以相同菜名強行合併沒有來源固定 ID 的舊推薦快照；舊快照的評價應依其快照識別碼保存。
11. 前端應在 API 成功後才顯示「已儲存」；失敗時應保留原星數並允許重試。

**驗收準則**
- Given 會員 U 與一道共用食譜；When `PUT /recipe-catalog/{id}/rating` 送 `{"stars":6}`；Then 回 400。
- Given 會員 U 對食譜評 5 星；When 再以 `PUT /recipes/{rid}/rating` 送 2 星、以 `PUT /recipe-catalog/{id}/rating` 送 4 星；Then 兩次回應的 `recipe_id` 都等於第一次的 `rid`，`GET /recipes/history` 只有一筆且 `rating=4`（`tests/test_pg_recipe_preferences.py`）。
- Given 會員 V；When V 對 U 的 `rid` 送 `PUT /recipes/{rid}/rating`；Then 回 404，且 V 的 `GET /recipes/history` 為空。
- Given 同一筆目錄資料改了 `title` 與 `servings`；When 計算 `catalog_key`；Then 值不變；`external_id` 不同時值不同（`test_stable_identity_and_latest_profile`）。
- Given 網路食譜 `source=web_search`；When 即時結果與存入食譜庫後的列各自計算；Then 兩者 `preference_key` 相同（`test_live_and_saved_web_recipe_share_rating_key`）。
- Given U 評價後重新整理並登出再登入；When 查 `GET /recipe-catalog?q=…`；Then U 看到原星數，V 的同一筆 `rating` 為 null。

**備註**
- PRD §6.5 FR-M5-01 的「穩定識別」在程式中由 `backend/recipes/domain/taste.py` 的 `identity()` 以 sha256 產生（64 字元）。
- 單次評價失敗不會回滾庫存，因為此路徑不寫庫存。

#### FR-M5-02　已保存週計畫內的料理評價

| 屬性 | 內容 |
|---|---|
| 優先級 | P1 |
| 狀態 | 完成 |
| PRD | §6.5 |
| 介面 | `PUT /meal-plans/{id}/days/{day}/rating`（operationId put_meal_plan_day_rating）；讀取側 `GET /meal-plans/{id}`（API-060，operationId get_meal_plans_id_） |
| 實作 | `backend/meal_planning/interface/router.py`（`rate_day`、`rated_day`、`serialize`）、`backend/recipes/infrastructure/rating_store.py`、`frontend/src/meal_plans.ts`（UI 16） |
| 驗證 | `tests/test_pg_meal_plans.py`、`tests/test_pg_recipe_preferences.py` |

**規格**
1. 系統應允許會員對自己已保存計畫的第 N 天料理評分，輸入規則同 FR-M5-01 規格 1。
2. 系統不得評價他人的計畫；計畫不存在或不屬於本人應回 404 `NOT_FOUND`。
3. 系統應在日序不在該計畫內時回 404 `NOT_FOUND`（訊息「此日食譜不存在」）。
4. 系統應在該日菜已有評價時更新原評價；沒有評價時依計畫日菜內容建立會員食譜快照後評價。
5. 系統不得因評價而修改已保存計畫的 `days`、`purchases`、`estimated_total`；評價只影響之後新建立的計畫。
6. 系統應在 `GET /meal-plans/{id}` 的每一天回傳目前會員的 `preference_key` 與 `rating`。
7. 系統應在日菜內容無法組成完整食譜快照時回 400。

**驗收準則**
- Given 已保存計畫 P 屬於會員 U；When 會員 V 對 P 第 1 天送 `{"stars":5}`；Then 回 404。
- Given 同一計畫；When U 送 5 星；Then 回應 `preference_key` 等於 `days[0].preference_key`，且 `GET /meal-plans/{id}` 的 `days[0].rating == 5`（`tests/test_pg_meal_plans.py` `verify_w2`）。
- Given U 已在食譜庫給某菜 4 星且該菜在 P 內；When U 對 P 該日送 3 星；Then 回應 `recipe_id` 等於食譜庫評價時的 `recipe_id`，`GET /recipes/{rid}` 的 `rating == 3`（`tests/test_pg_recipe_preferences.py`）。

**備註**
- 較早期（M6 舊版）的週快照可能沒有 `preference_key`；`rated_day()` 在查證食譜標題與來源網址一致後才補算鍵，否則以 `legacy_key(菜名)` 為準，並且不改寫已簽章的快照。

#### FR-M5-03　「套用偏好」開關

| 屬性 | 內容 |
|---|---|
| 優先級 | P1 |
| 狀態 | 完成 |
| PRD | §6.5 |
| 介面 | `POST /recipes/recommendations`（post_recipes_recommendations，API-036）與 `POST /recipes/chat`（post_recipes_chat）的選填請求欄位 `apply_preferences`（預設 false）；回應欄位 `preferences`（`off`／`applied`／`no_data`）、`rating`、`preference_key` |
| 實作 | `backend/recipes/domain/taste.py`（`Preferences`、`PreferenceProfile`、`RatingPreferences`）、`backend/recipes/application/preferences.py`、`backend/recipes/application/candidates.py`（`preferences_for`、`preference_state`、`finish`）、`backend/recipes/interface/schemas.py`、`frontend/src/recipes.ts`（UI 8） |
| 驗證 | `tests/test_recipe_preferences.py`（`test_today_preference_respects_group_and_ai`、`test_m4_real_preference_reader_respects_switch_and_identity`）、`tests/test_pg_recipe_preferences.py` |

**規格**
1. 系統應在 `apply_preferences` 未帶或為 false 時完全不讀取、不套用偏好；此時推薦排序與排除不得受星等影響。
2. 系統應在 `apply_preferences` 為 true 時排除會員評為 1 至 2 星的食譜。
3. 系統應在 `apply_preferences` 為 true 時，把 4 至 5 星的食譜與喜愛菜系的食譜排在 M4 四組分組之前，5 星先於 4 星。
4. 系統應對尚未評價的食譜，以已評價食譜的相關食材與菜系計算關聯分數；同義詞應先正規化，調味料不計入，單次評價的關聯分數應縮減。
5. 系統應以固定權重計算已評價食譜的直接分數：1 星 -8、2 星 -4、3 星 0、4 星 +4、5 星 +8。
6. 系統不得讓星等覆蓋過敏與忌口篩選；被過敏或忌口擋下的食譜即使為 5 星也不得出現。
7. 系統應在 `apply_preferences` 為 false 但候選已帶 `preference_score` 時，只在 M4 同一分組內依分數排序，不得改變分組先後。
8. 系統應回傳 `preferences`：未開為 `off`、已套用為 `applied`、已開但沒有任何評價或喜愛菜系為 `no_data`。
9. 系統應在關閉開關時仍於回應顯示會員自己的星等 `rating`。
10. 系統應讓偏好只依本人評價計算，不得讀取其他會員的評價。

**驗收準則**
- Given 某菜評 1 星且開關開啟；When 重新推薦；Then 該菜不在結果內；When 關閉開關；Then 該菜照常出現（US-M5-01）。
- Given `apply_preferences=false`；When 呼叫 `preferences_for`；Then 回 None 且評價讀取次數為 0；為 true 時恰好讀一次且鍵為該會員（`test_m4_real_preference_reader_respects_switch_and_identity`）。
- Given 三道菜 low（有庫存、-8）、missing（缺料、+8）、high（有庫存、+8），且未傳入偏好物件；When `finish` 排序；Then 順序為 high、low、missing，缺料者不因高分越過分組（`test_today_preference_respects_group_and_ai`）。
- Given 5 星食譜 high 與僅食材相關的 related；When 比較 `rank`；Then high 排在 related 之前，related 的 `preference_score` 大於 0 且不被隱藏（`test_m4_real_preference_reader_respects_switch_and_identity`）。
- Given 5 星評價與含過敏原的食譜同時存在；When 開啟開關推薦；Then 該菜仍被排除。
- Given 評價 5 星；When 計算 `PreferenceProfile.score`；Then 為 8，1 星為 -8，3 星為 0；對未評價食譜同食材分數為正（`test_stable_identity_and_latest_profile`）。
- Given 會員無評價；When 開啟開關；Then `preferences == "no_data"`。

**備註**
- PRD 證據欄只寫 `backend/recipes/application/preferences.py`；該檔只負責讀取評價。偏好規則實際在 `backend/recipes/domain/taste.py` 與 `candidates.py`。
- 筆記的權重表已與程式一致（`score = 4 × (stars − 3)`）。
- `Preferences.hidden()` 的常數為 `HIDDEN_MAX=2`、`LIKED_MIN=4`。

#### FR-M5-04　料理日記顯示已評價料理

| 屬性 | 內容 |
|---|---|
| 優先級 | P2 |
| 狀態 | 完成 |
| PRD | §6.5 |
| 介面 | `GET /recipes/history`（API-039，operationId get_recipes_history） |
| 實作 | `backend/recipes/interface/router.py`（`history`）、`backend/recipes/infrastructure/repositories.py`（`latest_first`、`cooked`）、`frontend/src/recipes.ts`（UI 21） |
| 驗證 | `tests/test_pg_recipe_preferences.py`（僅覆蓋「只評價未煮」路徑）、`tests/test_recipes_meal_plan_domain.py`（鍵與快照規則） |

**規格**
1. 系統應在 `GET /recipes/history` 列出會員所有已評價的料理，即使該料理從未完成。
2. 系統應以 `cooked` 標示該料理是否曾完成，並以 `cooked_count` 帶出完成次數。
3. 系統應把同一 `preference_key` 的評價與完成紀錄合併為一筆，不得重複顯示同一道菜。
4. 系統應按最新評價時間排列已評價料理，未評價的已完成料理接在後面。
5. 系統不得因評價而扣庫存或寫入 `cooking_history`。
6. 系統不得顯示他人的評價或日記。

**驗收準則**
- Given 會員只評價某菜、沒按完成料理；When 查 `GET /recipes/history`；Then 恰有 1 筆，`rating` 為該星數、`cooked=false`（`tests/test_pg_recipe_preferences.py`）。
- Given 另一位會員；When 查同一端點；Then 回空陣列。
- Given 評價後又完成同一道菜；When 查日記；Then 仍為 1 筆，`cooked=true`、`cooked_count>=1`（程式邏輯 `history()`；自動化測試未覆蓋）。

**備註**
- 原契約 YAML 將 API-039 標為 `x-week: 暫緩`、`x-status-label: 暫緩`，但端點已實作（`docs/api/endpoint-catalog.md` 標「有程式／實機待驗」）。以程式為準。
- 「已完成且已評價」合併路徑沒有專屬自動化測試，只有程式邏輯。

#### FR-M5-05　不估價的偏好一週食譜

| 屬性 | 內容 |
|---|---|
| 優先級 | P2 |
| 狀態 | 完成 |
| PRD | §6.5 |
| 介面 | `POST /meal-plans/preference-preview`（operationId post_meal_plan_preference_preview） |
| 實作 | `backend/meal_planning/interface/router.py`（`preference_preview`、`build_preference_preview`）、`backend/meal_planning/interface/schemas.py`（`PreferencePreviewInput`）、`backend/meal_planning/application/preferences.py`、`frontend/src/meal_plans.ts`（UI 16） |
| 驗證 | `tests/test_recipe_preferences.py`（`test_unpriced_preview_uses_actual_catalog_and_profile`）、`tests/test_pg_recipe_preferences.py` |

**規格**
1. 系統應接受 `{"people": N}`（N 為 1～12 的整數，不接受其他欄位）並回傳七天食譜陣列。
2. 系統應只使用會員已擁有廚具齊備的食譜，並套用家庭全部限制（過敏、忌口、不喜歡）。
3. 系統應排除會員評為 1 至 2 星的食譜，並依偏好分數由高到低排序。
4. 系統應在可選食譜少於七道時允許重複，使結果恆為七天。
5. 系統不得估價、不得寫入 `weekly_meal_plans`、不得修改庫存。
6. 系統應在每一天回傳 `day`、`title`、`tool`、`catalog_id`、`ingredients`、`steps`、`preference_key`、`rating`；「適量」食材的 `quantity` 為 null。
7. 系統應在沒有符合家庭限制與已擁有廚具的食譜時回 422 `NO_FEASIBLE_PLAN`。
8. 系統應允許會員直接以 `catalog_id` 對每日食譜評價（走 FR-M5-01 的食譜庫端點）。

**驗收準則**
- Given 已匯入目錄且某食譜被評 5 星、會員擁有全部廚具；When 預覽；Then 回 7 天，`catalog_id` 互不相同，第一天為該 5 星食譜（`test_unpriced_preview_uses_actual_catalog_and_profile`）。
- Given 家庭過敏「蛤蜊」；When 預覽；Then 結果不含含蛤蜊的食譜。
- Given 會員沒有任何已擁有廚具；When 預覽；Then 回 422。
- Given 預覽完成；When 查 `weekly_meal_plans` 筆數；Then 不增加（PRD §5.2 與端點定義；由程式結構保證，無專屬資料庫斷言）。
- Given `people=13`；When 預覽；Then 回 400。

**備註**
- 預覽在食譜不足七道時的重複規則來源為 `n % len(valid)`；來源筆記亦載明「若不足七道則可能重複」。

## 4.5.4 業務規則與資料需求

| 編號 | 規則 | 來源 |
|---|---|---|
| BR-M5-01 | 評價鍵為 `(user_id, preference_key)`，一鍵一筆，星數為 1～5 | `recipe_ratings` 主鍵與 CHECK；`RecipeRating` |
| BR-M5-02 | `preference_key` 由 `(source, external_id)` 雜湊；無固定來源的舊快照用快照識別碼；週菜單舊資料用菜名雜湊 | `taste.py` `catalog_key`／`snapshot_key`／`legacy_key` |
| BR-M5-03 | 重新評價保留第一次評價的 `recipe_id`，只更新星數與 `updated_at` | `rating.py` `rate()` |
| BR-M5-04 | 評價不扣庫存、不記為完成料理 | `rate_catalog`（程式註解）與 `SqlCookingRepository` 未被呼叫 |
| BR-M5-05 | 1～2 星隱藏、4～5 星優先；過敏與忌口永遠先篩 | `taste.py`；`candidates.py` 先 `catalog_recipes` 再 `prefs.hidden` |
| BR-M5-06 | 食材特徵為正規化後的非常備調味料食材與菜系（「其他」「未分類」不計） | `taste.py` `features()` |
| BR-M5-07 | 評價只決定偏好，不得當作過敏或忌口設定 | 來源筆記「使用與驗收」第 4 點 |

資料表與欄位（均已核對）：

| 對象 | 內容 | 遷移 |
|---|---|---|
| `recipe_ratings` | `user_id`、`preference_key`（VARCHAR 64）、`recipe_id`、`stars`（SMALLINT，1～5）、`features`（JSONB）、`updated_at`；主鍵 `(user_id, preference_key)`；外鍵 `(user_id, recipe_id) → recipes(user_id, id)`；索引 `ix_recipe_ratings_user_updated` | Alembic `0008` |
| `recipes` 新增欄位 | `preference_key` VARCHAR(64)、`preference_features` JSONB | Alembic `0008` |
| `recipe_catalog` | 唯讀；評價時依 `(source, external_id)` 產鍵 | 既有（`0003`） |

`0008` 的 `downgrade()` 會直接拋出 `RuntimeError`，避免無聲刪除會員評價。

## 4.5.5 介面需求

**使用者介面**：五星元件 `ratingWidget` 出現在食譜資料庫與推薦結果（UI 8、10）、料理日記（UI 21）與週計畫每一天（UI 16）；以 `aria-pressed` 標示目前星數，儲存中停用按鈕，儲存成功發出 `recipe-rating-saved` 事件並更新同鍵的其他元件。UI 8 提供「套用偏好」勾選與 `off`／`applied`／`no_data` 說明列。UI 16 另有「偏好一週食譜（不估價）」表單。

**軟體介面**

| 方法與路徑 | operationId | 成功 | 已實作的錯誤 |
|---|---|---|---|
| `PUT /api/v1/recipes/{id}/rating` | put_recipe_rating | 200 | 400（`stars` 不合法）、401、404（非本人）|
| `PUT /api/v1/recipe-catalog/{id}/rating` | put_recipe_catalog_rating | 200 | 400（含「食譜內容不完整，無法保存評價快照」）、401、404 |
| `PUT /api/v1/meal-plans/{id}/days/{day}/rating` | put_meal_plan_day_rating | 200 | 400、401、404 |
| `POST /api/v1/meal-plans/preference-preview` | post_meal_plan_preference_preview | 200 | 400、401、422 `NO_FEASIBLE_PLAN` |
| `GET /api/v1/recipes/history` | get_recipes_history | 200 | 401 |
| `GET /api/v1/recipe-catalog` | get_recipe_catalog | 200 | 400（`q` 含 NUL）、401 |

路徑參數 `id`、`day` 為 1 至 2^63−1 的正整數，其他值回 400。以上端點皆登記為擴充端點（原 60 項契約不變，`docs/api_extensions.md`）。錯誤格式為 `{"success":false,"error":{code,message}}`。

**外部服務／資料**：M5 不直接呼叫外部服務。食譜目錄來源為 `database/recipes/` 匯入的 `freshchef_catalog.json`（1,723 道，保留來源與授權欄位）；LLM 開啟時，M4 可能將星等與偏好分數傳給 AI 服務（前端 UI 8 已顯示告知），詳見 4.4。

## 4.5.6 模組非功能需求與限制

| 編號 | 需求 | 來源／對應 |
|---|---|---|
| NFR-M5-01 | 評價必須依 token 中的 user_id 隔離，不信任前端傳入；跨會員複合外鍵 | 對應 PRD NFR-SEC-02；`recipe_ratings` 外鍵 `(user_id, recipe_id)` |
| NFR-M5-02 | 評價不得因 AI 停用而失效；偏好不依賴模型 | 對應 PRD NFR-AVL-01；來源筆記「評價不重新訓練 LLM」 |
| NFR-M5-03 | 評價與擴充欄位只能新增、不破壞原 60 項契約 | 對應 PRD NFR-COMP-01 |
| NFR-M5-04 | 評價寫入需在 `authorized()` 交易與會員鎖內 | `rating_store.py` 模組註解 |
| NFR-M5-05 | 評價寫入的回應時間、`GET /recipe-catalog` 的 P95 | 來源未載明（TBD，見 PRD NFR-PERF-01） |

## 4.5.7 已知限制與未完成項目

- 舊版推薦快照沒有來源固定 ID，無法可靠判斷與食譜庫哪一道是同一道菜，其評價不與相同菜名合併。
- 匯入食譜部分未標示真實人份或時間；`servings` 僅供參考，評價只代表個人口味，過敏原與份量需人工核對（來源筆記「資料與限制」）。
- 已保存週計畫不因修改評價自動換菜或重算預算，需重新建立（見 4.6 FR-M6-06 備註：確認草稿時若已有 1～2 星評價會被擋下）。
- 原展示價格的名稱與單位不足以匹配任何匯入食譜；不編造報價（來源筆記）。此限制屬舊版預算模式，現行 draft 路徑的報價來源見 4.6 FR-M6-04。
- 「已完成且已評價」的日記合併路徑缺少專屬自動化測試。
- 隔離 PG 測試（`tests/test_pg_*.py`）需 `FRESHCHEF_PG_TEST=1` 與 5434 埠隔離資料庫，預設略過。
- 偏好權重不可由使用者調整；來源未載明調整機制。

## 4.5.8 來源對照

來源：[`docs/features/archive/preference/preference-memory.md`](../archive/preference/preference-memory.md)

| 原始筆記段落 | 本檔位置 |
|---|---|
| 標題與更新日期（2026-12-22） | 文件控制 |
| 安裝（Windows PowerShell／VS Code；備份、`alembic upgrade head`、匯入食譜、啟動） | 歷史紀錄，未轉為需求：屬部署與操作步驟，非系統行為；匯入結果對應 4.5.4（`recipe_catalog`） |
| 使用與驗收 第 1 點（食譜資料庫搜尋、菜系、顯示更多） | 4.5.3 FR-M5-01 規格 9 |
| 使用與驗收 第 2 點（點星、成功才顯示已儲存、修改、同道菜共享星等） | FR-M5-01 規格 2、4、11 |
| 使用與驗收 第 3 點（料理日記顯示、不扣庫存） | FR-M5-04 |
| 使用與驗收 第 4 點（套用偏好；關閉不套用但顯示星等；過敏優先） | FR-M5-03 |
| 使用與驗收 第 5 點，原預算方案 | 歷史紀錄，未轉為需求：描述舊版 `POST /meal-plans` 擴充至 5 道目錄食譜，現行 draft 路徑見 4.6；舊路徑行為見 4.6 FR-M6-10 |
| 使用與驗收 第 5 點，不估價偏好一週食譜 | FR-M5-05 |
| 使用與驗收 第 6 點（重新整理後仍在、會員隔離） | FR-M5-01 驗收準則末項、NFR-M5-01 |
| 偏好權重表 | FR-M5-03 規格 5 |
| 未評價食譜關聯分數、舊快照不合併段落 | FR-M5-03 規格 4；FR-M5-01 規格 10 |
| 資料與限制（原始來源 JSON、Alembic 0008、`servings`） | 4.5.4、4.5.7 |
| 資料與限制（報價不足、已存計畫不自動重算） | 4.5.7 |
| 資料與限制（安裝前備份、不提供破壞性 downgrade） | 4.5.4（`0008` downgrade 說明） |
| 驗收指令（`check_structure.py`、`pytest -q`、`npm run build`） | 歷史紀錄，未轉為需求：為一次性驗收指令，現行門檻見 `docs/operations/release-gates.md` |
| 2026-12-22 原 M5 更新包驗證（422 測試通過、未實際執行 migration） | 歷史紀錄，未轉為需求：為當日更新包的驗證結果，非本次合併結果 |
