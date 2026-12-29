# 4.4 M4 今日推薦、對話找食譜與飲食限制

> 文件控制：模組 M4（今日推薦／對話找食譜／飲食限制／食譜庫）｜PRD 章節 §5.2（US-M4-01～06）、§6.4（FR-M4-01～13）、§7（NFR-SEC-04、NFR-PRI-01、NFR-PERF-01、NFR-AVL-01、NFR-COST-01、NFR-COMP-02、NFR-DATA-01）、附錄 A、附錄 B｜基準：repo 現況（分支 `docs/srs-features`）｜主要來源（原始筆記，已歸檔）：[ai-recipes-chat.md](../archive/recommendation/ai-recipes-chat.md)、[diets.md](../archive/recommendation/diets.md)、[w1-expiry-mvp.md](../archive/recommendation/expiry-estimation.md)、[w2-today-recommendation.md](../archive/recommendation/today-recommendation.md)｜另參考 `docs/api_extensions.md`、`docs/FreshChef_API_V1.3.5.yaml`。
>
> 撰寫原則：事實以 repo 程式碼與測試為準，其次 PRD，再其次歸檔筆記；三者不一致處記於各需求的「備註」與 4.4.7。來源未載明的細節一律寫「來源未載明」或「TBD」。

## 4.4.1 說明與優先級

**範圍。** M4 負責三件事：（1）依會員庫存、效期、廚具、家庭飲食限制，從共用食譜庫（`recipe_catalog`）挑出今日推薦，並可選擇讓 LLM 在候選內重排；（2）對話找食譜：用一句話描述想煮的菜，系統解析條件、查食譜庫、必要時補外部食譜，並由程式套用對話中說到的飲食限制；（3）食譜詳細、完成料理（更新食材狀態）、料理日記，以及食譜庫瀏覽。

**不在本章範圍（屬其他章節）。**

| 項目 | 歸屬 |
|---|---|
| 食材效期估算、庫存批次、`consume` 狀態 | 4.3 M3 |
| 星等評價、`apply_preferences` 的偏好記憶本體（`PUT .../rating`） | 4.5 M5（M4 只在推薦時讀取並套用，見 BR-M4-14） |
| 一週菜單 | 4.6 M6 |
| 從食譜把缺料加入採買清單（`POST /shopping/from-recipe`） | 4.7 M7 |
| 食藥署營養資料查詢 | 營養章節（FR-NU） |

**優先級與狀態摘要（與 PRD §6.4 逐項一致）。**

| ID | 優先級 | 狀態（PRD 原文） |
|---|---|---|
| FR-M4-01 | P0 | 完成 |
| FR-M4-02 | P0 | 完成 |
| FR-M4-03 | P0 | 完成；只做文字比對，看不出隱藏成分與交叉接觸 |
| FR-M4-04 | P1 | 完成 |
| FR-M4-05 | P1 | 完成 |
| FR-M4-06 | P1 | 完成；清真、潔食不等於認證 |
| FR-M4-07 | P1 | 完成 |
| FR-M4-08 | P0 | 完成；W2 食譜庫 1,585 道＋官方來源 1,011 道（需執行匯入腳本），食譜未經人工試做 |
| FR-M4-09 | P2 | 部分：預設關閉；`compose.full.yaml` 已傳入 `WEB_RECIPES_ENABLED`、`TAVILY_API_KEY`、`OLLAMA_*`（預設仍關閉，在 `.env` 開啟才生效）；僅單機少量實測 |
| FR-M4-10 | P2 | 完成；預設關閉（`MEALDB_ENABLED=0`） |
| FR-M4-11 | P0 | 完成 |
| FR-M4-12 | P2 | 完成 |
| FR-M4-13 | P1（假設） | 未做 |

「完成」＝程式與自動化測試存在，不等於實機或正式環境驗收（PRD 閱讀約定）。W1/W2 擴充的優先級在原契約沒有定義，PRD 的標示屬假設。

**名詞。** 「四組排序」「常備調味料（STAPLES）」「提味食材（AROMATICS）」「主食材」見 4.4.4 與 PRD 附錄 A。「規則模式」＝未使用 LLM、只靠程式排序；「LLM 模式」＝候選經 Gemini 或本機 Qwen 重排。

## 4.4.2 使用情境與刺激／回應

| 編號 | 刺激 | 預期回應 | 關聯需求 |
|---|---|---|---|
| SC-M4-01 | 會員在 UI-008 勾選設定並送出「產生料理推薦」，LLM 可用 | 回 200，每筆含 `reason`、`ranked_by=ai`；食材齊全且廚具齊全者在前；結果已存檔、庫存不被扣減；畫面顯示「本次由 AI 依你的庫存與效期排序」 | FR-M4-01、02、04 |
| SC-M4-02 | 同上，但 Gemini 與 Qwen 都未設定、逾時或回答格式不合 | 回 200（不是 503），改用程式排序，`ranked_by=rule`，理由仍由程式產生；畫面顯示「本次依食材條件進行推薦」 | FR-M4-01、04 |
| SC-M4-03 | 家庭成員有芝麻過敏，推薦或對話命中含香油、麻油的食譜 | 該食譜不出現；若只用一般食用油且有花生／芝麻過敏者，食譜保留並在 `warnings` 加「請確認食用油不是…」 | FR-M4-03 |
| SC-M4-04 | 食譜需要的廚具使用者沒有或未勾選 | 食譜照常列出但排在後面；`warnings` 末尾加「需要：烤箱（你目前沒有）」或「（未勾選）」 | FR-M4-02 |
| SC-M4-05 | 會員在對話框輸入「想吃豆腐，清淡一點」 | 回 `recipes`、`understood`（例：豆腐、清淡）、`note`（例：從你的食譜庫找到 N 道）；食譜庫命中者不要求庫存有豆腐 | FR-M4-05 |
| SC-M4-06 | 接著輸入「不要湯」（`history` 帶先前最多 5 句） | 條件合併，最新一句優先；「不要湯」只縮小範圍，不放寬過敏與忌口 | FR-M4-05 |
| SC-M4-07 | 先說豆腐、再說「想做咖哩」（換話題） | 丟掉舊的菜名與主食材，只保留新的；沒有衝突的條件（如「15 分鐘內」）保留 | FR-M4-05 |
| SC-M4-08 | 會員按「重新開始對話」或重新整理頁面 | 前端清空 `history`、`diets` 與看過的菜名；後端不保存對話，無需呼叫 | FR-M4-05、06 |
| SC-M4-09 | 對話中說「我吃全素」、其後說「我是穆斯林」 | `diets` 回 `["vegan","halal"]`（素食類同時只有一種、其他可疊加）；結果排除肉、海鮮、蛋、奶、蔥蒜韭與豬肉酒類；`note` 附飲食限制說明與提醒 | FR-M4-06 |
| SC-M4-10 | 對話說「對蝦過敏」「不能吃香菜」vs.「不要香菜」 | 前兩者寫入 `diets`（`allergy:蝦`、`no:香菜`）並由前端帶回；「不要香菜」只影響這一次 | FR-M4-06 |
| SC-M4-11 | 會員輸入「我現在勾了什麼」 | `recipes: []`，`note` 由程式列出目前開關、道數、人數、食材與廚具，不呼叫 LLM | FR-M4-05 |
| SC-M4-12 | `MEALDB_ENABLED` 未設為 1（預設） | 不查 TheMealDB；只用食譜庫（與可能的網路食譜） | FR-M4-10 |
| SC-M4-13 | 本次適用成員有任何過敏、忌口或不喜歡 | 不查 TheMealDB；對話 `note` 為「家中有過敏／忌口設定，為了安全沒有搜尋外部食譜」 | FR-M4-10 |
| SC-M4-14 | `WEB_RECIPES_ENABLED=1`、食譜庫道數不足或沒有一道符合全部條件 | 以 Tavily 搜尋、LLM 整理，通過忌口／廚具／菜系檢查者列出，符合收錄規則者存進食譜庫；任一步失敗則退回規則推薦 | FR-M4-09 |
| SC-M4-15 | 會員把人數從 2 改成 4 | 食材 `quantity` 依 `servings / base_servings` 換算並取整；「適量」不換算；詳細頁顯示「已依 4 人份換算（原食譜 2 人份）」 | FR-M4-07 |
| SC-M4-16 | 會員在 UI-011 逐筆確認食材狀態並送出完成料理 | 同一交易更新庫存並寫入料理紀錄；同一 `request_id` 重送回原結果；內容不同回 409 | FR-M4-11 |
| SC-M4-17 | 完成料理時食譜含家庭過敏食材，或所選批次已用完、已過期、不屬於食譜 | 回 400，整筆回滾，庫存不變 | FR-M4-11 |
| SC-M4-18 | 勾選「少油少鹽」 | 只保留每人份油 ≤10 mL、鹽 ≤2 g 且非油炸的食譜；沒有符合者回空陣列（200） | FR-M4-12 |
| SC-M4-19 | 會員按「換一批」，帶上 `exclude_titles` | 先給沒看過的菜；沒看過的不夠才補看過的，排最後並在 `reason` 註明 | FR-M4-01 |
| SC-M4-20 | 會員勾選特定庫存食材（或對話說到） | 用到這些主食材的菜排在其他菜之前；不夠 `count` 道時以其他菜補足並在 `reason` 說明 | FR-M4-02、05 |
| SC-M4-21 | 對話描述的菜全被家人的忌口或過敏擋下 | `note` 說明「符合「…」的 N 道都含有家人的忌口或過敏（…），為了安全沒有列出；以下是一般推薦」，不列出被擋的菜 | FR-M4-03、05 |
| SC-M4-22 | 會員開啟食譜資料庫頁（UI-008/catalog），按「顯示更多」 | 以 `limit`／`offset` 分批載入（畫面一次 100 道），可依菜系與菜名篩選 | FR-M4-08 |
| SC-M4-23 | 食譜需要 10 顆洋菇、庫存只有 1 盒 | 目前仍顯示「食材齊全」（份量不足未被偵測） | FR-M4-13（未做） |

## 4.4.3 功能需求

#### FR-M4-01　今日推薦與 AI 失敗時的規則推薦

| 屬性 | 內容 |
|---|---|
| 優先級 | P0 |
| 狀態 | 完成 |
| PRD | §6.4 |
| 介面 | API-036 `POST /recipes/recommendations`（operationId `post_recipes_recommendations`） |
| 實作 | `backend/recipes/interface/router.py`、`backend/recipes/interface/schemas.py`、`backend/recipes/application/recommend.py`、`backend/recipes/application/candidates.py`、`backend/recipes/application/validation.py`、`backend/recipes/domain/rules.py`、`frontend/src/recipes.ts` |
| 驗證 | `tests/test_catalog_recommend.py`、`tests/test_pg_catalog_recommend.py`、`tests/test_m4_w2.py`、`tests/test_pg_m4_w2.py`、`tests/test_recipe_schemas.py`、`e2e/browser_workflow.py` |

**規格**
1. 系統應提供 `POST /api/v1/recipes/recommendations`，僅限已登入會員；憑證無效或過期時回 401 `UNAUTHORIZED`。
2. 系統應接受請求欄位 `servings`（必填，整數 1～12）、`count`（整數 1～10，預設 3）、`difficulty`（`all`｜`easy`｜`medium`｜`hard`，預設 `all`）、`exclude_dislikes`（預設 true）、`allow_missing`（預設 true）、`prioritize_expiring`（預設 true）、`low_oil_low_salt`（預設 false）、`apply_preferences`（預設 false）、`ingredient_ids`、`kitchenware_ids`、`member_ids`、`exclude_titles`（最多 200 個菜名）。
3. 系統應在欄位型別不符、超出範圍、`ingredient_ids`／`kitchenware_ids`／`member_ids` 含重複值、含未定義欄位時回 400 `VALIDATION_ERROR`（不回 422）。
4. 系統應在 `ingredient_ids` 或 `kitchenware_ids` 含不可使用的項目（庫存已用完、已過期、無到期日，或不存在的廚具）時回 400。
5. 系統應以「有剩餘、未過期、有到期日」的庫存批次作為可用庫存；可用庫存不論是否勾選都視為「有」。
6. 系統應在 LLM 未設定、連不上、逾時或回答不合格時，改由食譜庫規則推薦並回 200，不得回 503。
7. 系統應只從 `recipe_catalog` 與（啟用時）外部食譜取得候選，不得讓 LLM 自行編造食譜。
8. 系統應在 `allow_missing=true` 且用得到庫存的菜不足 `count` 道時，補上「沒有庫存食材」的菜湊滿道數，補的菜排在最後並在 `reason` 註明「庫存能做的不夠多，補上這道湊滿道數」。
9. 系統應在 `allow_missing=false` 時只列食材齊全的菜；沒有符合者回空陣列（200）。
10. 系統應在 `difficulty` 不為 `all` 時只回傳該難度的食譜。
11. 系統應在 `exclude_titles` 有值時先列沒看過的菜；沒看過的不夠時才補看過的，排最後並在 `reason` 註明「沒看過的不夠了，這道剛才推薦過」；同一次推薦中同名的菜只出現一道。
12. 系統應將每次推薦存檔（`recipe_recommendations`、`recipes` 及其食材／步驟／廚具），回傳每道菜的 `id`；推薦不得扣減庫存。
13. 系統應在每筆回應附 `reason`、`source`、`source_url`、`ranked_by`、`cuisine`、`preferences`、`missing_ingredients`、`missing_kitchenware`、`base_servings`；其中 `reason`、`source`、`source_url`、`ranked_by`、`cuisine`、`preferences` 不得存進資料庫，`GET /recipes/{id}` 與 `GET /recipes/history` 因此沒有這些欄位。
14. 系統應在規則推薦的 `warnings` 附食譜來源說明（預設「此食譜來自食譜資料庫（非 AI 生成），份量與時間請依實際情況調整。」），並附人工核對成分的固定提醒。
15. 系統應在 `primary_ingredient_id` 出現時接受但完全忽略（不過濾、不排序、不傳給 LLM、不記錄）。
16. 系統應在 LLM 等待結束後重新讀取庫存、限制與廚具並再檢查一次，才存檔。

**驗收準則**
- Given AI 與 LLM 都未設定、會員有庫存與家庭設定 When 送出 `POST /recipes/recommendations` Then 回 200，`ranked_by=rule`，結果來自 `recipe_catalog`，`warnings` 含「此食譜來自食譜資料庫（非 AI 生成）」類說明，且庫存數量未改變（`tests/test_pg_catalog_recommend.py`、`tests/test_catalog_recommend.py`）。
- Given `count=11` When 送出 Then 回 400 `VALIDATION_ERROR`；`count` 為 1 與 10 時回 200（`tests/test_m4_w2.py::test_one_to_ten`、`test_pg_m4_w2.py::test_pick_eight_returns_eight`）。
- Given 庫存能做的菜不足 `count` 且 `allow_missing=true` When 推薦 Then 回傳 `count` 道，補足的菜排最後並帶 `reason` 說明（`tests/test_m4_w2.py::test_refresh_tops_up_to_count`）。
- Given `exclude_titles` 帶上前一批的菜名 When 推薦 Then 新結果優先為沒看過的菜（`tests/test_pg_m4_w2.py::test_another_batch`）。
- Given 帶 `primary_ingredient_id` When 推薦 Then 結果與不帶時相同且不報錯（`tests/test_recipe_schemas.py::test_primary_ingredient_ignored`、`tests/test_catalog_recommend.py::test_kitchenware_not_excluded_difficulty_and_no_primary`）。
- Given LLM 回答期間有食材被用完 When 存檔前 Then 存檔內容依最新庫存重新計算缺料與理由（`tests/test_pg_llm_refresh.py`）。
- Given 會員在畫面勾選「我確認可傳送上述資料給設定的 AI」並送出 When 瀏覽器端到端 Then 回 200 且可「換一批」（`e2e/browser_workflow.py` E2E-06）。

**備註**
- 原契約 YAML（API-036）寫「模型不可用回 503」、`count` 最大 5；現行實作為「失敗改規則推薦回 200」、`count` 最大 10，已登記於 `docs/api_extensions.md`（擴充選填欄位與行為），本檔以現行實作為準。
- `docs/api_extensions.md`「AI 未設定時改由食譜資料庫推薦」一節仍寫「AI 停用（`AI_ENABLED` 不是 1）…」；今日推薦現已不讀 `AI_*`（該組設定只給食材辨識），改由 `OLLAMA_*`／`GEMINI_LLM_*` 控制（`backend/integrations/llm/client.py`）。
- 食譜說明文字隨來源而異：FreshChef 自編庫與官方食譜庫另有「AI 撰寫、尚未試做」類說明（`backend/recipes/domain/rules.py` `catalog_note`），PRD US-M4-01 只列預設那句；驗收時以來源對應的說明為準。
- 前端送出前必須勾選「我確認可傳送上述資料給設定的 AI」（`recipePayload` 缺 `consent` 即丟錯），此欄位不會送到後端，僅為用戶端告知；即使規則推薦模式仍需勾選（W1 筆記已知限制）。

#### FR-M4-02　推薦排序、缺料與缺廚具標示

| 屬性 | 內容 |
|---|---|
| 優先級 | P0 |
| 狀態 | 完成 |
| PRD | §6.4 |
| 介面 | API-036 `POST /recipes/recommendations`、API-037 `GET /recipes/{id}` |
| 實作 | `backend/recipes/domain/rules.py`（`rank_group`、`rank_recipes`、`STAPLES`、`AROMATICS`、`kitchenware_note`、`usable_tools`、`spread`）、`backend/recipes/application/candidates.py`（`finish`、`priority_foods`、`refresh`）、`backend/recipes/application/rerank.py`（`rule_reason`）、`frontend/src/recipes.ts` |
| 驗證 | `tests/test_catalog_recommend.py`、`tests/test_recipe_schemas.py`、`tests/test_m4_w2.py`、`tests/test_pg_m4_w2.py`、`tests/test_pg_main_ingredients.py`、`tests/test_pg_catalog_recommend.py`、`tests/test_reason_and_dislikes.py`、`tests/test_llm_realrun_fixes.py` |

**規格**
1. 系統應將推薦依下列順序分組，組別在前者一定排在後者之前：（a）食材齊全且廚具齊全；（b）只缺提味食材（`AROMATICS`）且廚具齊全；（c）食材（幾乎）齊全但缺廚具；（d）缺主要食材。
2. 系統應將「食材齊全」定義為：除常備調味料（`STAPLES`）、蛋類（`EGGS`）與提味食材外，食譜所需食材皆有可用庫存。
3. 系統應將常備調味料與蛋類一律視為 `available=true`，不列入 `missing_ingredients`，也不計入「已有食材比例」。
4. 系統應在食譜只缺提味食材時，仍於 `missing_ingredients` 與 `reason` 列出缺的項目，但不得因此把該菜排到「缺主要食材」組；菜名本身含該辛香料（例：蔥爆牛肉的蔥）者視為主要食材。
5. 系統應在同組內依序比較：完全不缺者在前 → 主要食材已有比例（高→低）→ 勾選 `prioritize_expiring` 時 3 天內到期的庫存食材數 → 非調味料已有食材數 → 用到的庫存數（含蛋）→ 難度（easy→hard）；同分維持原順序。
6. 系統應將可用廚具定義為「使用者擁有且在本次 `kitchenware_ids` 勾選」；未勾選任何廚具（不帶或 `[]`）時等於擁有的全部廚具。
7. 系統不得因缺廚具而排除食譜；缺廚具的食譜應排在較後，並在 `warnings` 末尾加一句「需要：<廚具>（你目前沒有）」或「需要：<廚具>（未勾選）」，多個廚具以「、」連接。
8. 系統應在 `kitchenware_ids` 含不存在的廚具 ID 時回 400。
9. 系統應在使用者勾選 `ingredient_ids`（或對話提到庫存）時，將「用到任一主食材」的菜全部排在沒用到的菜之前；用到主食材者之間再依上列四組排序；同組內用到越多種主食材者越前面。
10. 系統應在用到主食材的菜不足 `count` 道時，以其他菜補足並於 `reason` 說明（例：「用到豆腐的只有 2 道，其餘為其他推薦」；一道都沒有時為「沒有用到豆腐的菜，這是其他推薦」）。
11. 系統應將庫存食材視為與食譜食材「標準名相同」即有（同義詞雙向），同一組有多筆庫存時取最早到期的一筆；`ingredients[].name` 顯示庫存名稱。
12. 系統應在同組內把菜名開頭或結尾相同的菜每 2 道後往後排（做法分散），且不改變不同組之間的先後。
13. 系統應產生 `reason`：3 天內到期的庫存（最早的 2 樣，「今天／明天／N 天後到期」）、缺料數量與前 3 樣名稱（或「食材齊全」）、缺廚具提醒，以「；」分段。
14. 系統應在 `primary_ingredient_id` 出現時完全忽略（見 FR-M4-01 第 15 項）。

**驗收準則**
- Given 兩道菜，一道食材與廚具齊全、另一道缺烤箱 When 推薦 Then 齊全者在前，缺廚具者 `warnings` 末尾含「需要：烤箱（你目前沒有）」（`tests/test_catalog_recommend.py::test_kitchenware_not_excluded_difficulty_and_no_primary`、`tests/test_recipe_schemas.py::test_kitchenware_never_excludes_and_four_groups`）。
- Given 一道菜只缺青蔥、另一道食材齊全但缺廚具 When 推薦 Then 只缺青蔥者排在前面，且 `missing_ingredients` 仍列出青蔥（`tests/test_m4_w2.py::test_missing_garlic_does_not_push_a_dish_back`）。
- Given 菜名「蔥爆牛肉」缺青蔥 When 推薦 Then 該菜視為缺主要食材（`tests/test_m4_w2.py::test_aromatic_in_the_title_is_a_main_ingredient`）。
- Given 蛋不在庫存 When 推薦含蛋的菜 Then 蛋不計為缺料（`tests/test_m4_w2.py::test_egg_is_like_seasoning`）。
- Given 只勾豆腐 When 推薦 Then 用到豆腐的菜（含只缺花椒者）都在沒用到豆腐的菜之前（`tests/test_pg_main_ingredients.py`）。
- Given 庫存 3 天內到期的板豆腐 When 取得 `reason` Then 文字為「用掉今天／明天／N 天後到期的板豆腐；…」且 LLM 回答的理由不出現（`tests/test_reason_and_dislikes.py::test_days_are_stated_exactly`、`test_llm_reason_never_reaches_user`）。
- Given 同組內有一整排「照燒○○」 When 推薦 Then 同開頭的菜每 2 道後往後排（`tests/test_recipe_library.py::test_spread_mixes_cooking_styles_within_a_group`）。

**備註**
- 歸檔筆記 `ai-recipes-chat.md` 與 `w1-expiry-mvp.md` 的「四組排序」（食材齊全不分提味與否一律先於缺料）已被 W2 決定 4 取代：缺廚具的齊全菜現在排在只缺提味食材的菜之後。以 PRD 與程式為準（`rank_group` 第三個鍵）。
- PRD 此列的排序敘述未提「用到主食材者先排」與「套用偏好者先排」兩項前置鍵，二者見 `docs/api_extensions.md` 與 `candidates.py` `finish`，本檔列為第 9、10 項。

#### FR-M4-03　過敏從嚴

| 屬性 | 內容 |
|---|---|
| 優先級 | P0 |
| 狀態 | 完成；只做文字比對，看不出隱藏成分與交叉接觸 |
| PRD | §6.4 |
| 介面 | API-036 `POST /recipes/recommendations`、`POST /recipes/chat`（operationId `post_recipes_chat`）、API-038 `POST /recipes/{id}/complete` |
| 實作 | `backend/recipes/domain/rules.py`（`conflict`、`blocked`、`disliked`、`animal`、`oil_allergy_note`）、`backend/food_knowledge/domain/allergens.py`、`backend/food_knowledge/domain/synonyms.py`、`backend/food_knowledge/domain/reference_lists.py`、`backend/recipes/application/validation.py`（`catalog_recipes`） |
| 驗證 | `tests/test_synonyms.py`、`tests/test_pg_synonyms.py`、`tests/test_allergen_meat.py`、`tests/test_dislike_scope.py`、`tests/test_pg_external_dislikes.py`、`tests/test_pg_chat_blocked_main.py`、`tests/test_llm_review_fixes.py`、`tests/test_official_recipes.py`、`tests/test_recipe_library.py` |

**規格**
1. 系統應以本次請求適用的家庭成員（`member_ids`；不帶＝全部成員）之過敏、忌口、不喜歡設定篩選推薦與對話結果。
2. 系統應將過敏詞先展開同義詞整組與衍生品別名，再與食材名稱、菜名、步驟做包含比對，從嚴整類擋（例：過敏蛋，擋雞蛋、蛋黃、皮蛋、鹹蛋；過敏皮蛋，也擋食材寫「雞蛋」或「蛋」的菜）。
3. 系統應在成員選擇過敏整類（固定清單 11 類）或上層品種時，連類別底下的品種與補充品項（`allergens.py`）一併擋；補充品項只會讓比對更嚴，不得放寬。
4. 系統應在家庭成員對芝麻過敏時，排除食材含香油、麻油、黑麻油、芝麻油的食譜。
5. 系統應在家庭成員對花生或芝麻過敏、且食譜只寫一般食用油（食用油、油、沙拉油、植物油、調和油、蔬菜油）時，保留食譜並在 `warnings` 加「家庭成員有花生過敏：請確認食用油不是花生油。」（芝麻、或兩者皆有時依此類推）。
6. 系統應同時比對食譜庫標記「過敏原:X」，且類別標記（例：堅果類）也應擋到成員單選的品種（例：核桃）。
7. 系統應在過敏為某一種肉（豬肉、雞肉、牛肉、羊肉、鴨肉、鵝肉）時擋該肉的品種與加工品，但不得因通用詞（肉絲、里肌肉）誤擋別種肉；看不出是哪種肉的食材（絞肉、肉絲、瘦肉片）照舊從嚴擋。
8. 系統不得因 `exclude_dislikes=false` 或 `apply_preferences=true` 而放寬過敏；過敏永遠優先於偏好與評價。
9. 系統應將「不喜歡」與「忌口」只擋該食材本身、其同義詞、可代替品與以其為名的品種，不擋同一大類的其他食材（例：不喜歡皮蛋不擋雞蛋；不喜歡豆腐不擋豆漿、黃豆）。
10. 系統應在每筆推薦的 `warnings` 附固定提醒「食材存在不代表份量足夠或可安全食用；過敏原比對有限，請人工核對成分、調味料與交叉接觸。」
11. 系統應在完成料理（FR-M4-11）時，若食譜或所選食材與家庭過敏衝突，拒絕完成。
12. 系統應在對話中符合描述的菜因忌口或過敏被擋掉時，於 `note` 說明道數與限制名稱，不得列出被擋的菜，也不得指出是哪位成員。

**驗收準則**
- Given 家庭成員過敏「蝦」 When 推薦或對話 Then 結果不含任何含蝦或其衍生詞（蝦米、蝦仁、蝦醬）的食譜（`tests/test_pg_synonyms.py`、`tests/test_official_recipes.py::test_shrimp_allergy_blocks_official_recipes`）。
- Given 家庭成員過敏「芝麻」 When 推薦 Then 含香油、麻油的食譜不出現（`tests/test_synonyms.py::test_sesame_oils_excluded_for_sesame_allergy`）。
- Given 成員過敏花生、食譜只寫「沙拉油」 When 推薦 Then 食譜保留且 `warnings` 含「請確認食用油不是花生油」（`tests/test_synonyms.py::test_generic_oil_warns_but_keeps_recipe`、`tests/test_allergen_meat.py::test_oil_allergy_note_unchanged`）。
- Given 成員過敏牛肉 When 推薦含豬絞肉的食譜 Then 該食譜保留；含牛絞肉者被擋（`tests/test_allergen_meat.py::test_other_meat_not_blocked`、`test_same_meat_and_ambiguous_still_blocked`、`tests/test_pg_chat_blocked_main.py::test_allergen_beef_keeps_pork_dishes`）。
- Given 成員不喜歡皮蛋 When 推薦 Then 含雞蛋的菜保留（`tests/test_dislike_scope.py::test_dislike_and_avoid_scope`、`tests/test_pg_chat_blocked_main.py::test_dislike_pidan_keeps_egg_dishes`）。
- Given 成員過敏雞蛋 When 推薦 Then 所有含蛋（含皮蛋）的菜都被擋（`tests/test_dislike_scope.py::test_allergen_still_group_wide`、`tests/test_pg_chat_blocked_main.py::test_allergen_blocks_every_egg`）。
- Given 某菜被評 5 星但含家人過敏食材 When 套用偏好推薦 Then 該菜仍不出現（`tests/test_m4_w2.py::test_five_star_dish_still_blocked_by_allergy`）。
- Given 對話描述的菜全被忌口擋下 When 對話 Then `note` 只說道數與限制名稱，不列菜名（`tests/test_pg_m4_w2.py::test_chat_says_when_restrictions_hide_dishes`）。

**備註**
- PRD 證據欄將 `allergens.py` 列了兩次，實際的衝突判斷在 `backend/recipes/domain/rules.py`；本檔已補列。
- 依固定清單 §3.2，調味料不比對過敏（醬油不會觸發大豆／麩質），但香油、麻油對芝麻過敏仍排除（`w2-today-recommendation.md`「還要知道的事」第 2 項）。
- 花枝、蛤蜊等軟體海鮮不屬 11 類的甲殼類，選「甲殼類」時仍會出現（`w2-today-recommendation.md`「還要知道的事」第 4 項）。

#### FR-M4-04　LLM 重排與推薦理由

| 屬性 | 內容 |
|---|---|
| 優先級 | P1 |
| 狀態 | 完成 |
| PRD | §6.4 |
| 介面 | API-036 `POST /recipes/recommendations`（回應選填欄位 `ranked_by`、`reason`）、`POST /recipes/chat` |
| 實作 | `backend/recipes/application/rerank.py`、`backend/recipes/application/recommend.py`、`backend/recipes/application/candidates.py`（`refresh`、`ranked_by`）、`backend/recipes/application/translate.py`、`backend/integrations/llm/client.py`、`frontend/src/recipes.ts`（`rankedBanner`） |
| 驗證 | `tests/test_llm_recommend.py`、`tests/test_llm_fallback.py`、`tests/test_llm_review_fixes.py`、`tests/test_llm_realrun_fixes.py`、`tests/test_reason_and_dislikes.py`、`tests/test_pg_llm_refresh.py` |

**規格**
1. 系統應先由程式篩出候選（忌口、過敏、難度、廚具都在此時檢查），依四組排序取前 `max(12, count+5)` 道，再交給 LLM。
2. 系統應只傳給 LLM：`count`、偏好設定（`servings`、`difficulty`、`low_oil_low_salt`、`prioritize_expiring`、`exclude_dislikes`、`allow_missing`）、庫存名稱與剩餘天數、候選的編號／菜名／難度／時間／用到與缺少的食材名；不得含使用者 ID、姓名或帳號。
3. 系統應要求 LLM 只回候選編號，並以 Pydantic（`extra=forbid`）驗證；不存在或重複的編號應略過，挑太多只取前 `count` 道。
4. 系統應在 LLM 一個有效編號都沒有、或回答含多餘欄位時，整份作廢並退回規則推薦。
5. 系統應以（四組組別、［偏好分數］、LLM 名次、規則名次）排序後取前 `count` 道；LLM 不得使較差組別的菜排在較好組別之前，也不得把較好組別的菜剔除。
6. 系統應在 LLM 挑的道數少於 `count` 時接受，並由規則補齊。
7. 系統應由程式依庫存效期、缺料與廚具產生 `reason`；LLM 回答中的理由一律不得顯示給使用者。
8. 系統應在 `GEMINI_LLM_ENABLED=1` 且有 `GEMINI_API_KEY` 時先呼叫 Gemini；回 429、503 或逾時時改用 Ollama Qwen，並使該 Gemini 模型冷卻 300 秒（跨請求共用）；回答格式不對時只改用 Qwen、不冷卻。
9. 系統應在所有 LLM 失敗或未設定時用程式四組排序取前 `count` 道，`ranked_by=rule`，不得回 503。
10. 系統應在回應每筆附 `ranked_by`（`ai`｜`rule`），同一次回應每筆相同。
11. 系統應在 `recipe_recommendations` 記錄實際回答的模型與提示詞版本：規則模式為 `recipe-catalog`／`catalog-v1`；LLM 推薦為 `ollama:<模型>` 或 `gemini:<模型>`／`rerank-v3`；對話為 `chat-v3`。
12. 系統應在 LLM 等待結束後重新讀取庫存、限制與廚具，只保留仍在新候選中的菜，並依最新庫存重新產生 `reason` 與重新分組。
13. 系統應在外部（英文）食譜被挑中時，請同一 LLM 翻譯菜名與步驟；步驟數不同或失敗時保留英文並在 `warnings` 加「翻譯暫時無法使用，以下為英文原文。」；食材名稱不得交給 LLM 翻譯。
14. 系統應在 LLM 失敗時只在後端 log 記錯誤類別與第一行訊息（不超過 120 字），不得記候選或使用者資料；每次呼叫另記一行固定欄位的 `llm` 事件（模型、工作、成功或失敗、耗時）。

**驗收準則**
- Given LLM 回傳順序 [2,0,1] 且候選同組 When 推薦 Then 結果依該順序，`reason` 為程式文字、不含 LLM 回答的理由（`tests/test_llm_recommend.py::test_llm_order_is_used_but_not_its_reason`）。
- Given LLM 把第 4 組的菜排第一 When 推薦 Then 第 1 組的菜仍在最前面（`tests/test_llm_review_fixes.py::test_llm_putting_group4_first_is_regrouped`、`tests/test_llm_realrun_fixes.py::test_group1_dish_stays_first_even_if_llm_skips_it`）。
- Given LLM 逾時、回非 JSON、欄位多餘或全是不存在的編號 When 推薦 Then 回 200 且 `ranked_by=rule`（`tests/test_llm_recommend.py::test_bad_llm_answers_fall_back_to_score_order`、`test_no_llm_configured`）。
- Given 候選只有 1～3 道、LLM 部分編號不存在 When 推薦 Then 仍採用有效編號（`tests/test_llm_realrun_fixes.py::test_few_candidates_with_bad_indices_still_use_llm`）。
- Given Gemini 回 429 When 呼叫 Then 改用 Qwen 並使 Gemini 冷卻；回答格式錯時不冷卻（`tests/test_llm_fallback.py::test_quota_falls_back_and_cools_down`、`test_bad_answer_falls_back_without_cooldown`）。
- Given LLM 失敗 When 查後端 log Then 只有錯誤類別與短訊息，沒有候選或使用者資料（`tests/test_llm_realrun_fixes.py::test_fallback_is_logged_without_candidate_data`、`tests/test_llm_fallback.py::test_each_call_is_logged_without_content`）。
- Given LLM 等待期間庫存有食材用完 When 存檔 Then 已用完食材所屬菜不入選或組別重算（`tests/test_llm_review_fixes.py::test_refresh_regroups_after_inventory_change`、`tests/test_pg_llm_refresh.py`）。

**備註**
- 歸檔筆記寫推薦排序提示詞為 `rerank-v2`、對話解析為 `chat-v1`（後又提 `chat-v2`）；現行程式為 `rerank-v3`（道數 1–10、帶入勾選條件）與 `chat-v3`（加入 `diets`，`backend/recipes/application/chat.py` `CHAT_PROMPT_VERSION`）。規則模式的值 `catalog-v1` 不得更動（NFR-COMP-02）。
- 歸檔筆記寫「本機 Qwen 排序」、橫幅為「🤖 本次由本機 AI（Qwen）…」、「AI 在自己的電腦上跑」；現行 Gemini 可先於 Qwen 回答（開啟後資料會送到 Google），橫幅文字為「本次由 AI 依你的庫存與效期排序」。以程式與 `docs/api_extensions.md` 為準。
- 歸檔筆記寫「挑了不存在的菜就改規則排序」；現行行為是略過無效編號、全無效才退回（見規格第 3、4 項）。

#### FR-M4-05　對話找食譜

| 屬性 | 內容 |
|---|---|
| 優先級 | P1 |
| 狀態 | 完成 |
| PRD | §6.4 |
| 介面 | 擴充 `POST /recipes/chat`（operationId `post_recipes_chat`） |
| 實作 | `backend/recipes/interface/router.py`（`chat`）、`backend/recipes/interface/schemas.py`（`ChatRequest`）、`backend/recipes/application/chat.py`、`backend/recipes/domain/chat_settings.py`、`backend/food_knowledge/domain/matching.py`、`frontend/src/recipes.ts` |
| 驗證 | `tests/test_recipe_chat.py`、`tests/test_pg_recipe_chat.py`、`tests/test_chat_mentioned_ingredients.py`、`tests/test_pg_chat_mentioned_ingredients.py`、`tests/test_pg_chat_blocked_main.py`、`tests/test_pg_m4_w2.py`、`tests/test_m4_w2.py` |

**規格**
1. 系統應提供 `POST /api/v1/recipes/chat`，請求含 `POST /recipes/recommendations` 的全部欄位，另加 `message`（必填，去頭尾空白後 1～200 字）、`history`（選填，最多 5 則，每則 1～200 字，只含使用者說的話，由舊到新）、`diets`（見 FR-M4-06）。
2. 系統應在 `message` 為空、超過長度、`history` 超過 5 則或含未定義欄位時回 400 `VALIDATION_ERROR`。
3. 系統應請 LLM 把 `message` 與 `history` 解析成 `keywords_zh`（≤5）、`styles`（≤3）、`keywords_en`（≤3，僅英文字母、空白、連字號）、`max_minutes`（1～600 整數或 null）、`avoid`（≤5）、`diets`（≤5）、`intent`；LLM 不得回自由文字。
4. 系統應在合併 `history` 時以最新一句為準：換了新的菜或主要食材就丟掉舊的；條件衝突照最新；沒有衝突的條件保留。
5. 系統應在 LLM 未設定或解析失敗時，改用程式關鍵字比對（`note` 為「AI 暫時無法使用，改用關鍵字比對；…」）；連關鍵字都認不出時改為一般推薦（`note` 為「AI 暫時無法使用，以下是一般推薦」）。
6. 系統應先在食譜庫比對關鍵字：命中菜名、標籤（不含「過敏原:X」「可能含:X」）、食材或步驟即算命中；單字關鍵字不比對步驟；關鍵字之間為「任一命中」，完全找不到食譜的關鍵字視為軟條件。
7. 系統應讓 `styles` 只影響同組內排序，不決定是否命中。
8. 系統不得要求指名的菜有庫存食材（例：豆腐過期了，想吃豆腐仍列出豆腐料理並標「還缺」）。
9. 系統應在 `max_minutes` 有值時排除超過上限的食譜；沒標時間的食譜算符合，同組內排在有標時間者之後，`note` 加「；部分食譜未標示時間」。
10. 系統應讓 `avoid` 只看菜名、標籤、食材且只縮小範圍；過敏與忌口不得因對話而放寬。
11. 系統應將程式從最新一則 `message` 認出的人數與道數（例：「4 人份」「5 道」）套用到本次，並在回應 `applied` 回傳（`servings` 限 1～12、`count` 限 1～10；「一道」不改道數）。
12. 系統應在最新一則訊息說到可用庫存食材時，以其為本次主食材（取代表單勾選），`note` 加「；以你說的鮭魚為主」；否定句、過去式、`avoid` 中的食材與單獨的大類（肉、菜、魚、海鮮、蔬菜）不算。
13. 系統應在訊息為「用冰箱有的食材」類說法時，只給食材齊全的菜（本次 `allow_missing=false`）。
14. 系統應在訊息詢問目前設定（例：「我現在勾了什麼」）時回 `recipes: []`，`note` 由程式列出目前開關、道數、人數、食材與廚具，不呼叫 LLM。
15. 系統應在食譜庫命中少於 `count` 時，依 FR-M4-10 與 FR-M4-09 補外部食譜；仍無命中時回一般推薦，`note` 為「找不到符合「…」的食譜，以下是一般推薦」。
16. 系統應回傳 `data.recipes`、`understood`（由程式用關鍵字組成）、`note`、`ranked_by`、`preferences`、`applied`、`diets`。
17. 系統不得把 `message`、`history`、`diets` 寫入 `recipe_recommendations.request_json` 或後端 log。
18. 系統應在 UI 提供「重新開始對話」，清空前端記憶的 `history`、`diets` 與看過的菜名；前端只保留最近 5 句。

**驗收準則**
- Given 輸入「想吃豆腐，清淡一點」 When 送出 Then 回應 `understood` 含豆腐與清淡，列出含豆腐的食譜，`note` 為「從你的食譜庫找到 N 道」（`tests/test_pg_recipe_chat.py`、`tests/test_recipe_chat.py::test_understood_and_matched`）。
- Given `message` 為 201 字、空字串、`history` 有 6 則、單則 201 字或帶未定義欄位 When 送出 Then 皆回 400 `VALIDATION_ERROR`（`tests/test_pg_recipe_chat.py::test_recipe_chat`）。
- Given 先說豆腐、`history` 含舊句，再說「想做咖哩」 When 解析 Then `keywords_zh` 只含咖哩（`tests/test_recipe_chat.py::test_new_dish_drops_the_old_food`、`test_latest_mention_wins`）。
- Given 說「番茄可以做什麼」而 LLM 回番茄醬 When 解析 Then 改回番茄，結果不含只用番茄醬的菜（`tests/test_pg_m4_w2.py::test_chat_tomato_is_not_ketchup`、`tests/test_m4_w2.py::test_only_real_tomato_dishes`）。
- Given 輸入「我現在勾了什麼」 When 送出 Then `recipes` 為空陣列、`note` 列出設定、LLM 呼叫次數為 0（`tests/test_pg_m4_w2.py::test_chat_knows_current_settings`、`tests/test_m4_w2.py::test_answer_lists_what_is_ticked`）。
- Given 說「5 個人」「7 道」 When 送出 Then `applied` 為 `{servings:5,count:7}`（`tests/test_recipe_chat.py::test_servings_and_count_are_read`）。
- Given 只想吃的食材全被家人的忌口擋下 When 對話 Then `note` 以「用到○○的菜都因為家人…沒有列出，以下是其他推薦」開頭（`tests/test_pg_chat_blocked_main.py::test_all_main_dishes_blocked`）。
- Given 送出對話後查 `recipe_recommendations.request_json` Then 不含 `message`、`history`、`diets`（`tests/test_pg_diets.py::test_not_stored`）。
- Given LLM 解析失敗（自由文字或逾時）、輸入含「湯」的描述 When 送出 Then `ranked_by=rule`、`understood` 為「湯」，`note` 以「AI 暫時無法使用，改用關鍵字比對；」開頭（`tests/test_pg_recipe_chat.py::test_recipe_chat`、`tests/test_pg_m4_w2.py`；程式關鍵字比對見 `tests/test_m4_w2.py::test_understands_simple_sentences`）。

**備註**
- PRD 寫「記住最近 5 句」：後端無狀態，由前端把最近 5 句放入 `history`；上限由請求結構強制。「重新開始」是前端行為，沒有對應端點。
- 歸檔 `ai-recipes-chat.md` 寫「不夠再找 TheMealDB」；現行對話在食譜庫不夠時還會上網找（FR-M4-09），且有任何飲食限制時不查 TheMealDB（FR-M4-10）。
- 歸檔 `w2-today-recommendation.md`「A-M4-2」寫提示詞 `chat-v2`；現行為 `chat-v3`。

#### FR-M4-06　對話飲食限制

| 屬性 | 內容 |
|---|---|
| 優先級 | P1 |
| 狀態 | 完成；清真、潔食不等於認證 |
| PRD | §6.4 |
| 介面 | `POST /recipes/chat`（請求 `diets`、回應 `diets`） |
| 實作 | `backend/food_knowledge/domain/diets.py`、`backend/recipes/application/validation.py`（`catalog_recipes` 的 `diets.suits`／`diets.limits`）、`backend/recipes/interface/schemas.py`（`ChatRequest.known_diets`）、`frontend/src/recipes.ts` |
| 驗證 | `tests/test_diets.py`、`tests/test_pg_diets.py`、`tests/test_recipe_chat.py`、`tests/test_pg_chat_blocked_main.py` |

**規格**
1. 系統應支援 20 種對話飲食限制代號：`plain`、`vegan`、`allium`、`ovo_lacto`、`ovo`、`lacto`、`pesc`、`jain`、`halal`、`kosher`、`no_beef`、`no_pork`、`no_alcohol`、`pregnant`、`gout`、`low_sugar`、`low_salt`、`gluten_free`、`dairy_free`、`kidney`；各代號的規則見 BR-M4-09。
2. 系統應接受請求 `diets` 最多 20 個，每個長度 ≤30，且須為上述代號或 `allergy:<詞>`／`no:<詞>`（詞 1～20 字、不含空白與冒號）；不認得者回 400 `VALIDATION_ERROR`。
3. 系統應允許限制疊加（例：清真＋對蝦過敏），取消一種不得影響其他；素食類（`plain`、`vegan`、`allium`、`ovo_lacto`、`ovo`、`lacto`、`pesc`）同時只有一種，後說的取代先說的。
4. 系統應把「不能吃X」「對X過敏」記為持久限制（`no:X`、`allergy:X`），把「不要X」「不想吃X」只當成這一次的 `avoid`。
5. 系統應在回應 `diets` 回傳目前生效的限制，由前端下次請求原樣帶回；後端不得跨請求保存。
6. 系統不得把 `diets` 或對話原文寫入資料庫（`recipe_recommendations.request_json`）或 log。
7. 系統應優先用程式規則認出說法；程式認不出時才採用 LLM 的 `diets`，且 LLM 只能使限制更嚴、不得取消使用者已說的限制，也不得加回使用者明確否定的限制；對話中沒有任何相關字詞時不採信 LLM 的 `diets`。
8. 系統應在 `diets` 非空時，一般推薦與補滿道數的菜也須符合限制，且與 `exclude_dislikes` 開關無關。
9. 系統應對英文外部食譜（`needs_translation`）在任何 TABLE 限制下一律不列出。
10. 系統應把對話中說的過敏另外擋「一般配方含該過敏原的醬料」（例：蝦過敏擋沙茶、XO 醬、泡菜、蝦醬），且 `gluten_free`、`dairy_free` 另以過敏規則再擋一次。
11. 系統應在 `kidney` 時不做篩選，並於說明中明示無法篩選。
12. 系統應在 `note` 附上各生效限制的說明與提醒；清真、潔食須註明不等於認證，孕期、痛風、控糖、少鹽、腎臟病須註明不是醫療建議。
13. 系統不得把 `diets` 套用到 `POST /recipes/recommendations`（該端點不接受此欄位，帶入回 400）；今日推薦仍只使用家庭成員的飲食限制設定。

**驗收準則**
- Given 對話說「我是穆斯林，不碰酒」 When 解析 Then `diets` 含 `halal`；結果不含豬肉、酒、米酒、味醂與血製品（`tests/test_diets.py::test_understand`、`test_recipe_level_checks`）。
- Given 已有 `plain`、再說「改成全素」 When 解析 Then `diets` 只有 `vegan`（素食類後說的取代先說的）；Given 已有 `halal` 與 `allergy:蝦`、再說「我不是穆斯林」 When 解析 Then 只剩 `allergy:蝦`（`tests/test_diets.py::test_stack_cancel_and_carry_over`）。
- Given 先說「我不能吃牛肉」、再說「我可以吃牛肉了」 When 解析 Then 限制被取消；Given 已有 `no_beef`、說「想吃牛肉」或「可以吃牛肉嗎」 When 解析 Then 限制不變（`tests/test_diets.py::test_stack_cancel_and_carry_over`）。
- Given `diets` 含 `"keto"`（不認得的代號） When 送出 Then 回 400（`tests/test_pg_diets.py::test_carry_over_cancel_and_validation`）。
- Given LLM 回 `diets:["halal"]` 但對話沒有任何宗教或限制字詞 When 解析 Then 不採信（`tests/test_diets.py::test_model_only_tightens_and_needs_a_hint`）。
- Given 對話說「我不能吃牛肉」 When 解析 Then 牛肉進入 `avoid`，不成為想吃的關鍵字；「我對海鮮過敏」「我是穆斯林不能吃豬肉」說法被先從描述中拿掉（`tests/test_diets.py::test_forbidden_food_is_never_a_wish`）。
- Given 對話送出後 When 查資料庫與 log Then 沒有 `diets` 與對話原文（`tests/test_pg_diets.py::test_not_stored`）。
- Given 20 個代號 When 查標籤與說明 Then 每個都有名稱與提醒（`tests/test_diets.py::test_every_diet_has_label_and_note`）。
- Given 設有 `allergy:蝦` When 推薦含沙茶醬的菜 Then 該菜被擋（`tests/test_diets.py::test_allergy_sauces`）。

**備註**
- PRD 寫「素食五類」；程式的素食類代號為 7 個（含 `vegan`、`allium`、`pesc`），`jain` 不屬此組但視為無肉。以「同時只有一種」的 7 個代號為準（`MEATLESS`）。
- 歸檔 `diets.md` 末段註明：控糖、少鹽、乳製品與醬油／味噌含小麥的部分沒有逐項找到官方文件，「請團隊確認後再對外使用」；PRD 與程式未顯示已確認，列於 4.4.7。
- `docs/features/archive/recommendation/diets.md` 已移至 `docs/features/archive/recommendation/diets.md`；`docs/api_extensions.md` 仍引用舊路徑。

#### FR-M4-07　依人數換算份量

| 屬性 | 內容 |
|---|---|
| 優先級 | P1 |
| 狀態 | 完成 |
| PRD | §6.4 |
| 介面 | API-036 `POST /recipes/recommendations`、API-037 `GET /recipes/{id}`、API-039 `GET /recipes/history`、`POST /recipes/chat` |
| 實作 | `backend/recipes/domain/rules.py`（`scale_quantity`、`scale_recipe`、`TO_TASTE`）、`backend/recipes/application/candidates.py`（`details`）、`backend/recipes/infrastructure/models.py`（`recipes.base_servings`）、`alembic/versions/0007_recipe_base_servings.py`、`frontend/src/recipes.ts` |
| 驗證 | `tests/test_quantities.py`、`tests/test_pg_quantities.py` |

**規格**
1. 系統應在回應附 `servings`（本次請求人數）與 `base_servings`（食譜庫原始份量）。
2. 系統應以 `原始數量 × servings / base_servings` 換算食材 `quantity`，再依單位取整（見 BR-M4-10）。
3. 系統應在單位為「適量」時不換算，回應 `quantity` 為 `null`，資料庫仍保存原始數字。
4. 系統應對外部（TheMealDB）食譜不換算，`base_servings` 為 `null`。
5. 系統應在存檔前完成換算，使推薦結果、`GET /recipes/{id}` 與料理日記的數量一致。
6. 系統應在 `servings` 與 `base_servings` 不同時，於 UI 顯示「已依 N 人份換算（原食譜 M 人份）」；相同時顯示「N 人份」。
7. 系統應使 `POST /shopping/from-recipe` 的 `quantity` 仍須為大於 0 的數字（遇「適量」由使用者輸入，畫面預設 1；該端點屬 M7）。

**驗收準則**
- Given 原食譜 2 人份、蛋 3 顆、豬肉 150 克、板豆腐 1 塊 When 以 4 人份取得 Then 蛋 6 顆、豬肉 300 克、豆腐 2 塊，並標「已依 4 人份換算（原食譜 2 人份）」（`tests/test_quantities.py::test_catalog_scaled_by_servings`、`tests/test_pg_quantities.py`）。
- Given 3 顆蛋、1 塊豆腐 When 以 3 人份取得（原 2 人份） Then 4.5 顆、1.5 塊（`tests/test_quantities.py::test_scale_rounding`）。
- Given 鹽「適量」 When 換算 Then `quantity` 為 `null`、畫面顯示「適量」（`tests/test_quantities.py::test_unscaled_cases_keep_original`）。
- Given 外部食譜 When 以任意人數 Then `base_servings` 為 `null` 且數量不變（`tests/test_quantities.py::test_external_not_scaled`）。

**備註**
- PRD 摘要寫「克、毫升取 5 的倍數，顆、匙取 0.5」；實際規則更細（克／毫升小於 10 取整數；可數單位含顆、個、塊、片、匙等；其他單位取小數 1 位），見 BR-M4-10。
- 歸檔另記「食譜庫有 191 筆主要食材寫『適量』所以無法換算」，該數字屬 94 筆時期，現況來源未載明。

#### FR-M4-08　共用食譜庫查詢與分批載入

| 屬性 | 內容 |
|---|---|
| 優先級 | P0 |
| 狀態 | 完成；W2 食譜庫 1,585 道＋官方來源 1,011 道（需執行匯入腳本），食譜未經人工試做 |
| PRD | §6.4 |
| 介面 | 擴充 `GET /recipe-catalog`（operationId `get_recipe_catalog`） |
| 實作 | `backend/recipes/interface/router.py`（`catalog`）、`backend/recipes/infrastructure/repositories.py`（`SqlCatalogRepository.page`）、`backend/recipes/infrastructure/models.py`（`RecipeCatalog`）、`backend/recipes/infrastructure/library.py`、`scripts/import_recipe_library.py`、`scripts/import_official_recipes.py`、`data/recipes/recipe_library_w2.json`、`data/recipes/official_recipes.json`、`frontend/src/recipes.ts`（UI-008/catalog） |
| 驗證 | `tests/test_recipe_library.py`、`tests/test_official_recipes.py`、`tests/test_pg_recipe_preferences.py` |

**規格**
1. 系統應提供 `GET /api/v1/recipe-catalog`，僅限已登入會員，回傳共用食譜（不綁定會員）。
2. 系統應接受查詢參數 `cuisine`（依菜系篩選）、`limit`（整數 1～1000，預設 100）、`offset`（≥0，預設 0）、`q`（菜名搜尋，長度 ≤80，不分大小寫的子字串比對），並依 `id` 排序。
3. 系統應在 `q` 含 NUL 字元時回 400，在 `limit`／`offset` 超出範圍時回 400 `VALIDATION_ERROR`。
4. 系統應在每筆回應含 `id`、`title`、`cuisine_tag`、`tags`、`ingredients`、`steps`、`source_text`、`required_kitchenware`、`servings`、`minutes`、`difficulty`、`source`、`source_url`、`source_license`、`preference_key`、`rating`（本人星等，未評價為 null）。
5. 系統應使前端食譜庫頁一次顯示 100 道，並以「顯示更多」依 `offset` 繼續載入。
6. 系統應使匯入腳本預設只檢查不寫入，加 `--apply` 才寫入，重跑只更新不重複；`import_recipe_library.py` 另要求：至少 800 道不重複、主食材皆在食材主檔 200 樣內（調味料與蛋除外）、主檔每樣食材至少 10 道、菜系與廚具在固定清單內。
7. 系統應使 `import_official_recipes.py` 預設只匯入食材都在主檔 200 樣內者，並略過與現有食譜同名且主要食材相同者。
8. 系統應對 AI 撰寫、未經人工試做的食譜來源，在回應 `warnings` 照實標示尚未試做。
9. 系統不得使 migration、seed 或部署流程自動匯入食譜或營養資料；匯入須由維運者手動執行。

**驗收準則**
- Given 已匯入 W2 食譜庫 When 執行 `test_library_meets_acceptance` Then 食譜 ≥800 道、不重複、主檔 200 樣每樣 ≥10 道、6 個菜系皆有、廚具皆在固定 8 項內（`tests/test_recipe_library.py::test_library_meets_acceptance`）。
- Given `data/recipes/official_recipes.json` 的 1,723 道 When 預設匯入篩選 Then 保留 1,011 道，且皆不含主檔外食材（`tests/test_official_recipes.py::test_default_import_only_uses_master_ingredients`、`test_duplicates_with_existing_recipes_are_skipped`）。
- Given 匯入兩次 When 重跑 Then 只更新、不重複新增（`tests/test_recipe_library.py::test_import_twice_updates_instead_of_duplicating`）。
- Given 食譜庫每一筆 When 通過推薦驗證 Then 皆可被推薦（`tests/test_recipe_library.py::test_every_recipe_passes_recommend_validation`、`tests/test_official_recipes.py::test_file_is_valid_and_every_recipe_can_be_recommended`）。
- Given 會員登入、`limit=1` `offset=1` When `GET /recipe-catalog` Then 回第 2 筆（依 `id` 排序），含 `rating` 欄位（`tests/test_pg_recipe_preferences.py::test_rating_round_trip`，分頁行為細節來源未載明於測試名，以 `repositories.py` `page` 為準）。

**備註**
- `data/recipes/recipe_library_w2.json` 實際含 1,585 筆、`data/recipes/official_recipes.json` 含 1,723 筆（已核對 repo 檔案）；「1,011」由測試斷言（`tests/test_official_recipes.py`）核對。實際資料庫筆數取決於是否執行匯入腳本，來源未載明。
- 歸檔 `ai-recipes-chat.md`、`w1-expiry-mvp.md` 寫食譜庫「94 筆」，已被 W2 取代（W2 決定 3：原 94 道 Wikibooks 食譜全部保留，匯入時不加 `--replace`）。
- 公開上線前須確認 TheMealDB 與政府教材的授權（NFR-DATA-01）。

#### FR-M4-09　食譜庫不足時上網找食譜

| 屬性 | 內容 |
|---|---|
| 優先級 | P2 |
| 狀態 | 部分：預設關閉；`compose.full.yaml` 已傳入 `WEB_RECIPES_ENABLED`、`TAVILY_API_KEY`、`OLLAMA_*`（預設仍關閉，在 `.env` 開啟才生效）；僅單機少量實測 |
| PRD | §6.4 |
| 介面 | API-036 `POST /recipes/recommendations`、`POST /recipes/chat` |
| 實作 | `backend/recipes/infrastructure/web_recipes.py`、`backend/recipes/infrastructure/library.py`（`save_web_recipes`）、`backend/recipes/application/recommend.py`（`general_external`）、`backend/recipes/interface/router.py`、`compose.full.yaml`、`.env.example` |
| 驗證 | `tests/test_web_recipes.py`、`tests/test_pg_m4_w2.py`、`tests/test_docker_deployment.py` |

**規格**
1. 系統應預設關閉此功能；僅在 `WEB_RECIPES_ENABLED=1`、有 `TAVILY_API_KEY`、且 `GEMINI_API_KEY` 或本機 Qwen（`OLLAMA_*`）至少一項可用時啟用。
2. 系統應在符合的菜不足 `count` 道、或有菜但沒有一道符合使用者說的全部條件（籠統說法「簡單、快速、好吃、家常、方便、美味」不算）時，才上網找。
3. 系統應以 Tavily 搜尋，只送食材名稱、菜名或口味；不得送使用者資料、忌口或對話原文。
4. 系統應以 Gemini 讀取 Tavily 回傳的網頁並整理成食譜；Gemini 沒有金鑰、冷卻中、額度用完、忙碌、逾時或答錯時，改用本機 Qwen 一頁一頁整理（整理出 2 道即停）。
5. 系統應要求每道菜的 `source_url` 必須是本次 Tavily 回傳的網址之一（且為 https、無帳密），否則整道丟掉。
6. 系統應丟掉菜系不在固定 6 項、廚具不在固定 8 項的食譜，並丟掉使用者沒有的廚具所需的食譜。
7. 系統應以與食譜庫相同的程式檢查忌口與過敏，不得交給 AI；Qwen 整理者應另以網頁原文檢查忌口與過敏（寧可多擋），並丟掉網頁中沒出現的食材（超過三分之一即整道丟掉）與大多不是出自網頁的步驟。
8. 系統應在 `allow_missing=false` 且找到的菜缺料時不列出，改於 `note` 寫「上網找到 N 道，但都缺食材…」。
9. 系統應將符合收錄規則（主要食材皆在主檔 200 樣內、同菜名＋同主要食材只留一筆、菜系與廚具在固定清單內）的網路食譜存進 `recipe_catalog`（`source=web_search`，附來源網址）；不符者本次照樣推薦但不存；食譜庫不得記錄是誰找的或其忌口。
10. 系統應在任一步驟失敗（逾時、額度用完、格式不對）時回空清單，改用規則推薦，不得讓請求失敗。
11. 系統應對同一組搜尋詞 10 分鐘內重用結果；失敗的結果不快取。
12. 系統應在回應標示來源：本次找到者 `source=web_search`、已收進食譜庫者 `source=web_library`，`source_url` 為原網頁。

**驗收準則**
- Given `WEB_RECIPES_ENABLED` 未設定、或缺 Tavily 金鑰、或 Gemini 金鑰與本機 Qwen 皆無 When 建立來源 Then 回 None，不啟用網路食譜（`tests/test_web_recipes.py::test_env`）。
- Given Tavily 回傳網頁、Gemini 整理出食譜 When 搜尋 Then 每道菜的 `source_url` 為搜尋結果之一，否則被丟掉（`tests/test_web_recipes.py::test_source_must_be_a_searched_page`、`test_search_then_structure`）。
- Given Gemini 額度用完 When 整理 Then 改用本機 Qwen 並使 Gemini 冷卻（`tests/test_web_recipes.py::test_quota_uses_local_and_cools_down`）。
- Given Qwen 漏寫過敏食材、網頁原文含蝦 When 成員蝦過敏 Then 該食譜仍被擋（`tests/test_web_recipes.py::test_omitted_allergen_is_still_blocked`）。
- Given 搜尋失敗 When 推薦 Then 回空清單、推薦仍回 200（`tests/test_web_recipes.py::test_errors_return_empty`）。
- Given 食譜庫沒有「佛跳牆」類菜 When 對話且已啟用 Then 上網找到的菜被存進食譜庫且下次不必上網（`tests/test_pg_m4_w2.py::test_web_recipes_when_library_is_not_enough`、`test_found_recipes_are_saved_once_and_reused`）。
- Given 同一組食材 10 分鐘內再查 When 呼叫 Then 使用快取，失敗不快取（`tests/test_web_recipes.py::test_same_foods_use_cache_but_failures_do_not`）。
- Given `compose.full.yaml` When 檢查環境變數 Then 含 `WEB_RECIPES_ENABLED`、`TAVILY_API_KEY`、`OLLAMA_*`，且 `WEB_RECIPES_ENABLED`、`MEALDB_ENABLED`、`GEMINI_LLM_ENABLED` 預設為 0（`tests/test_docker_deployment.py`）。

**備註**
- 狀態維持 PRD 的「部分」：真實 Tavily、Gemini、Qwen 2.5 3B 只在一台電腦（2026-12-22）以少數語句試過（`w2-today-recommendation.md`「沒有測到的」）。
- Tavily 與 Gemini 文字用量目前沒有每會員或全站每日上限（PRD NFR-COST-01），見 4.4.6、4.4.7。
- PRD 此列的說明「Gemini（失敗改本機 Qwen）整理」與程式一致；Tavily 免費額度（每月 1,000 次）為歸檔筆記敘述，程式未檢查。

#### FR-M4-10　TheMealDB 外部食譜與 AI 翻譯

| 屬性 | 內容 |
|---|---|
| 優先級 | P2 |
| 狀態 | 完成；預設關閉（`MEALDB_ENABLED=0`） |
| PRD | §6.4 |
| 介面 | API-036 `POST /recipes/recommendations`、`POST /recipes/chat` |
| 實作 | `backend/recipes/infrastructure/mealdb_source.py`、`backend/recipes/application/translate.py`、`backend/recipes/application/candidates.py`（`use_external`）、`backend/recipes/application/recommend.py`（`general_external`） |
| 驗證 | `tests/test_llm_review_fixes.py`、`tests/test_pg_recipes.py`、`tests/test_recipe_chat.py`、`tests/test_llm_recommend.py`、`tests/test_reason_and_dislikes.py`、`tests/test_pg_external_dislikes.py` |

**規格**
1. 系統應預設不查 TheMealDB；僅在 `MEALDB_ENABLED=1` 時啟用。
2. 系統應在本次推薦適用的成員（`member_ids`；不帶＝全部成員）有任何過敏、忌口或不喜歡時完全不查 TheMealDB，不論 `exclude_dislikes` 為何；對話並應在 `note` 說明「家中有過敏／忌口設定，為了安全沒有搜尋外部食譜」。
3. 系統應只送庫存食材的英文名稱（依效期排序，最多 3 個）或對話的英文菜名（最多 3 個）給 TheMealDB，不得送任何使用者資料。
4. 系統應將外部食譜轉成與 `recipe_catalog` 相同格式，並走同一套過敏、忌口、難度、少油少鹽、廚具檢查；英文食材另以英文關鍵字標成 11 類過敏原。
5. 系統應將外部食譜的食材以 `EN_TO_ZH` 對照成中文；對不到中文者保留英文並算缺料。
6. 系統應請 LLM 翻譯被挑中的外部食譜的菜名與步驟；翻譯失敗或步驟數不同時保留英文並在 `warnings` 加「翻譯暫時無法使用，以下為英文原文。」
7. 系統應在外部食譜的 `warnings` 加「此食譜來自 TheMealDB（英文食譜，經翻譯），份量與步驟請自行確認。」，`minutes` 為 null，`base_servings` 為 null（不換算份量）。
8. 系統應在 TheMealDB 逾時、連不上或格式不對時視為空清單，只用食譜庫結果，不得讓請求失敗。
9. 系統應使連線不走環境代理、不跟隨轉址、單次回應上限 2 MiB，搜尋字串先做 URL 編碼。
10. 系統應在回應標示 `source=themealdb` 與原始 `source_url`，且前端只允許 http(s) 來源連結。

**驗收準則**
- Given `MEALDB_ENABLED` 未設為 1 When 建立外部來源 Then 回 None（不查 TheMealDB）；設為 1 時才建立（`tests/test_llm_recommend.py::test_config_from_env`、`tests/test_docker_deployment.py`）。
- Given 成員有任何過敏、忌口或不喜歡 When 推薦或對話 Then TheMealDB 呼叫次數為 0（`tests/test_pg_external_dislikes.py::test_restrictions_skip_external_recipes`、`tests/test_reason_and_dislikes.py::test_any_restriction_disables_external`）。
- Given 外部食譜英文食材含 Prawn 且成員蝦過敏 When 推薦 Then 該食譜不出現（`tests/test_llm_review_fixes.py::test_variety_allergy_blocks_untranslated_external_recipe`）。
- Given 外部食譜為油炸 When 勾選少油少鹽 Then 不出現（`tests/test_llm_review_fixes.py::test_deep_fried_external_recipe_is_not_low_oil`）。
- Given 網址含特殊字元 When 查詢 Then 查詢字串經 URL 編碼且回傳列去重（`tests/test_recipe_chat.py::test_names_are_url_encoded_and_rows_deduplicated`）。
- Given TheMealDB 連線錯誤 When 推薦 Then 外部清單為空、推薦仍成功（`tests/test_llm_recommend.py::test_search_failure_returns_empty`、`tests/test_recipe_chat.py::test_errors_return_empty`）。
- Given 翻譯失敗 When 外部食譜入選 Then 保留英文並附提醒（`tests/test_llm_review_fixes.py::test_keeps_translation_failed_note_and_drops_gone_recipes`、`tests/test_llm_recommend.py::test_failures_keep_english`）。
- Given 重新導向回應或超過 2 MiB 回應 When 連線 Then 被拒絕（`tests/test_llm_review_fixes.py::test_redirect_is_not_followed`、`test_oversized_response_is_rejected`）。

**備註**
- PRD 寫「家中任何人」；實作以請求適用的成員為準（`member_ids` 可縮小範圍）。
- 歸檔筆記已知限制第 5 項：「一有忌口就不用外部食譜」使多數家庭幾乎用不到 TheMealDB，是為安全的取捨。
- 免費金鑰 `1` 僅限開發與學習；正式上線須換付費金鑰（`.env.example` 的 `MEALDB_API_KEY`），授權見 NFR-DATA-01。

#### FR-M4-11　食譜詳細、完成料理與料理日記

| 屬性 | 內容 |
|---|---|
| 優先級 | P0 |
| 狀態 | 完成 |
| PRD | §6.4 |
| 介面 | API-037 `GET /recipes/{id}`、API-038 `POST /recipes/{id}/complete`、API-039 `GET /recipes/history` |
| 實作 | `backend/recipes/interface/router.py`、`backend/recipes/application/completion.py`、`backend/recipes/domain/cooking.py`、`backend/recipes/domain/rules.py`（`completion_hash`）、`backend/recipes/infrastructure/repositories.py`、`backend/recipes/interface/schemas.py`（`CompleteRecipe`）、`frontend/src/recipes.ts`（UI-010、011、021） |
| 驗證 | `tests/test_pg_recipes.py`、`tests/test_recipe_schemas.py`、`e2e/browser_workflow.py` |

**規格**
1. 系統應提供 `GET /api/v1/recipes/{id}`，只回傳本人推薦或日記快照；他人或不存在的食譜回 404 `NOT_FOUND`。
2. 系統應使食譜詳細與推薦回應欄位一致（共用同一序列化函式），並依推薦當時的廚具勾選加上目前擁有的廚具計算 `missing_kitchenware`。
3. 系統應提供 `POST /api/v1/recipes/{id}/complete`，請求含 `consumptions`（1～1000 筆，每筆 `ingredient_id`、`stock_status`）與 `request_id`（標準 UUID）；食材 ID 重複或 `request_id` 非 UUID 回 400 `VALIDATION_ERROR`。
4. 系統應在同一資料庫交易中逐筆檢查並更新食材狀態、寫入料理紀錄；任一筆失敗整筆回滾。
5. 系統應拒絕（回 400）：所選批次不屬於食譜、已用完、已過期或無到期日；食譜或所選食材與家庭過敏衝突。
6. 系統應在所選食材屬於他人或不存在時回 404。
7. 系統應使相同 `request_id` 且內容相同的重送回傳原結果、不重複寫入料理紀錄與庫存變更；內容不同時回 409 `CONFLICT`；請求內容的比對與 `consumptions` 順序無關。
8. 系統應允許以庫存的同義詞或可代替品完成（例：用「鮮奶」完成「牛奶」的食譜、鮪魚罐頭完成「鮪魚」的食譜）。
9. 系統應提供 `GET /api/v1/recipes/history`，回傳本人料理紀錄；已評價料理依最新評價排序、每道一筆，已完成但未評價者另列；與已評價重疊時合併為一筆並以 `cooked`、`cooked_count` 標示是否曾煮過。
10. 系統應使會員之間資料互相隔離：他人的料理日記與詳細不可見。
11. 系統應在前端完成料理失敗（網路錯誤等）時保留待送請求，以同一 `request_id` 安全重送；回 400 或 404 時清除待送請求。

**驗收準則**
- Given 同一 `request_id` 與內容送兩次 When 第二次送出 Then 回原結果、料理紀錄與庫存不重複變更（`tests/test_pg_recipes.py::test_recipe_workflow`）。
- Given 同一 `request_id` 但 `consumptions` 不同 When 送出 Then 回 409（`tests/test_pg_recipes.py::test_recipe_workflow`）。
- Given `consumptions` 含已過期食材 When 送出 Then 回 400，庫存不變（`tests/test_pg_recipes.py::test_recipe_workflow`）。
- Given 他人食譜 ID 或他人食材 ID When 送出 Then 回 404（`tests/test_pg_recipes.py::test_recipe_workflow`、`e2e/browser_workflow.py`）。
- Given 食材 ID 重複或 `request_id` 非標準 UUID When 建立請求 Then 驗證失敗（HTTP 層回 400）；大寫 UUID 會被正規化為小寫（`tests/test_recipe_schemas.py` 中 `CompleteRecipe` 驗證案例）。
- Given 另一位會員 When `GET /recipes/history` Then 回空陣列（`tests/test_pg_recipes.py::test_recipe_workflow`）。
- Given 已完成一道料理 When `GET /recipes/history` Then 含該筆且 `cooked=true`（`tests/test_pg_recipes.py::test_recipe_workflow`）。
- Given 瀏覽器操作推薦、完成料理 When 端到端 Then 完成料理回 200 且庫存狀態更新（`e2e/browser_workflow.py` E2E-06 附近）。

**備註**
- 原契約 YAML 將 API-039（料理日記）標為 P2／deferred，而 PRD 將本需求整體標為 P0；依規則保留 PRD 的 P0，並於 4.4.7 記錄。
- 食譜詳細回應的 `warnings` 是推薦當下存檔的內容；缺廚具提醒不會更新（`docs/api_extensions.md`）。

#### FR-M4-12　少油少鹽

| 屬性 | 內容 |
|---|---|
| 優先級 | P2 |
| 狀態 | 完成 |
| PRD | §6.4 |
| 介面 | API-036 `POST /recipes/recommendations`（請求欄位 `low_oil_low_salt`）；對話亦可由 `diets` 代號 `low_salt` 啟用 |
| 實作 | `backend/food_knowledge/domain/health.py`、`backend/recipes/application/validation.py`（`catalog_recipes`）、`backend/food_knowledge/domain/diets.py`（`low_salt`）、`frontend/src/recipes.ts` |
| 驗證 | `tests/test_health_rules.py`、`tests/test_pg_low_oil_salt.py`、`tests/test_reason_and_dislikes.py`、`tests/test_llm_review_fixes.py` |

**規格**
1. 系統應在 `low_oil_low_salt=true` 時只保留判定為少油少鹽的食譜（食譜庫與 TheMealDB 食譜皆適用）；篩完沒有符合者回空陣列（200），回應欄位不變。
2. 系統應將「少油少鹽」定義為：每人份油 ≤10 毫升、每人份鹽（含醬料換算）≤2 克，且沒有油炸或大量用油的步驟。
3. 系統應將「油炸或大量用油」定義為：食譜標籤含「料理方式:炸」，或步驟提到「炸」（「炸醬」除外）或「多點油」「大量油」「半鍋油」「寬油」。
4. 系統應在份量寫「適量」等沒有數字時，以整道菜油 1 大匙、鹽約 3 克、醬料 1 大匙估算。
5. 系統應將醬油類以約 15% 鹽、甜辣類醬料以約 5% 鹽換算；奶油、鮮奶油、奶油乳酪依約略脂肪比例換算成油。
6. 系統應在判定時於讀取當下計算，不改資料庫。
7. 系統應在說明中註明門檻為參考值、不是醫學或營養標準。

**驗收準則**
- Given 2 人份食譜用油 20 mL、鹽 4 g（每人份剛好 10 mL、2 g） When 判定 Then 通過（等於門檻仍算少油少鹽）；Given 用油 21 mL（每人份 10.5 mL） When 判定 Then 不通過，理由為「每人份油約 10.5 毫升，超過 10」（`tests/test_health_rules.py::test_thresholds_are_per_serving`）。
- Given 步驟有「炸」或標籤「料理方式:炸」 When 判定 Then 不通過；「炸醬」與「炒」不算（`tests/test_health_rules.py::test_frying`、`tests/test_llm_review_fixes.py::test_stir_fry_is_not_deep_frying`）。
- Given 鹽「適量」 When 判定 Then 以約 3 克估算（`tests/test_health_rules.py::test_units_and_unspecified_amounts`）。
- Given `low_oil_low_salt=true` When 推薦 Then 回傳的食譜皆判定為少油少鹽（`tests/test_health_rules.py::test_only_low_oil_low_salt_kept_when_requested`、`tests/test_pg_low_oil_salt.py`）。
- Given 英文食材含 butter、salt、soy sauce When 判定 Then 計入油或鹽，`salted` 與 `butter beans` 不算（`tests/test_reason_and_dislikes.py::test_butter_and_margarine_count_as_fat`、`test_salted_is_not_salt`）。

**備註**
- `docs/api_extensions.md` 的「POST /recommendations：AI 未設定時改由食譜資料庫推薦」一節仍寫「`low_oil_low_salt` 在資料庫推薦中不影響結果」，與同檔「少油少鹽在食譜資料庫模式生效」一節及程式（`catalog_recipes` 會依此過濾）矛盾；以程式與測試為準，列於 4.4.7。
- 少油少鹽未計入火腿、起司、泡菜等本身含鹽的食材（W1 筆記已知限制，現況未見修正）。
- 歸檔筆記的「資料庫 94 筆中 43 筆符合」屬舊資料量，現況來源未載明。

#### FR-M4-13　推薦比對份量是否足夠

| 屬性 | 內容 |
|---|---|
| 優先級 | P1（假設） |
| 狀態 | 未做 |
| PRD | §6.4 |
| 介面 | API-036 `POST /recipes/recommendations`（目前無對應行為） |
| 實作 | 無（庫存可用性只看「有沒有」，見 `backend/recipes/application/validation.py` 的 `available`） |
| 驗證 | 無自動化測試 |

**規格**
1. 系統應在推薦時比對庫存數量與食譜所需份量（含依人數換算後的數量），數量不足時不得顯示為「食材齊全」。（目標需求，現未實作）
2. 系統應在份量不足時於 `missing_ingredients` 或 `warnings` 標示不足的食材與不足量。（目標需求，現未實作；表示方式 TBD）

**驗收準則**
- Given 食譜需要 10 顆洋菇、庫存只有 1 盒 When 推薦 Then 該菜不得標示為食材齊全，且標示洋菇份量不足（目標；現況回「食材齊全」，無自動化測試）。
- 單位換算規則（盒與顆的對應、庫存數量欄位來源）：來源未載明，TBD。

**備註**
- 現況由 `ingredients[].available` 僅表示「有有效食材」，並由固定提醒「食材存在不代表份量足夠」告知使用者（`rules.py` `WARNING`）；原契約 YAML 亦寫明「available 僅表示有有效食材，不保證用量足夠」。
- 庫存沒有數量欄位（原契約不存數量，M6 以備註文字「庫存：300克」代替，PRD FR-M3-09），是此需求的前置缺口。
- 證據原指向 `docs/features/archive/recommendation/ai-recipes-chat.md`「已知限制」第 1 點，該檔已移至 `docs/features/archive/recommendation/ai-recipes-chat.md`。

## 4.4.4 業務規則與資料需求

**業務規則**

| 編號 | 規則 | 來源／實作 |
|---|---|---|
| BR-M4-01 | 可用庫存＝有剩餘、未過期、有到期日的批次；食譜庫食材只要標準名（含同義詞，雙向）與庫存相同即算「有」，同組多筆取最早到期者 | `candidates.py` `stock_pool`；`api_extensions.md`「食材同義詞」 |
| BR-M4-02 | 四組排序鍵為（缺主要食材, 缺廚具, 缺任何食材），False 在前；順序：齊全且廚具齊 → 只缺提味且廚具齊 → 齊全但缺廚具 → 只缺提味且缺廚具 → 缺主要食材且廚具齊 → 缺主要食材且缺廚具；LLM 不得改變組別 | `rules.py` `rank_group`、`rank_recipes`；`w2-today-recommendation.md` 已決定 4 |
| BR-M4-03 | 組內鍵：完全不缺 → 主要食材已有比例 → 3 天內到期食材數（僅 `prioritize_expiring`）→ 非調味料已有食材數 → 用到的庫存數 → 難度（easy, medium, hard） | `rules.py` `rank_recipes`（`EXPIRING_DAYS=3` 見 `rerank.py`） |
| BR-M4-04 | 常備調味料＝`STAPLES`（NFKC＋casefold 比對；基礎清單含水、鹽、醬油、油、醋、米酒、糖、胡椒等，W2 起擴充食譜庫與官方食譜用到的醬料、香料、粉類、高湯，完整清單以程式為準）；蛋類＝`EGGS`；二者視為家中都有，不列缺料。起司、牛奶、堅果、水果、米麵不算調味料 | `rules.py`；`api_extensions.md`「常備調味料」 |
| BR-M4-05 | 提味食材＝`AROMATICS`：青蔥、珠蔥、大蒜、蒜苗、老薑、嫩薑、辣椒、香菜、九層塔、紅蔥頭；缺這類不使菜降到「缺主要食材」組，但仍列缺料；菜名本身含該詞者為主要食材 | `rules.py` `AROMATICS`、`is_aromatic` |
| BR-M4-06 | 食材同義詞唯一一份表為 `SYNONYMS`（標準名 ← 別名），先 NFKC＋casefold 再以整個名稱對照，不做部分字串比對；可代替品 `SUBSTITUTES`：鮪魚罐頭↔鮪魚、甜椒↔青椒，只看直接配對、不連鎖，過敏與忌口兩邊都擋，並在 `warnings` 與 `reason` 告知 | `synonyms.py`；`api_extensions.md`「可以代替的食材」 |
| BR-M4-07 | 過敏照整類擋：同義詞整組＋衍生品別名＋類別品種＋補充品項，包含比對；選整類（11 類）連品種一併擋；補充品項只會更嚴；調味料不比對過敏（醬油不觸發大豆／麩質），芝麻過敏仍擋香油、麻油 | `rules.py` `blocked`、`terms`；`allergens.py`；W2 筆記「還要知道的事」第 2 項 |
| BR-M4-08 | 不喜歡與忌口範圍較窄：只擋該食材本身、同義詞、可代替品與其品種／加工品；不擋同大類其他食材與其原料；過敏的肉只擋同一種肉，看不出哪種肉的詞（絞肉、肉絲、瘦肉片、肉片、肉丁、肉末）照擋 | `rules.py` `disliked`、`animal`、`AMBIGUOUS_MEAT`；`api_extensions.md`「不喜歡與忌口的範圍」（主管 2026-12-24 決定） |
| BR-M4-09 | 對話飲食限制 20 代號與規則見下表「對話飲食限制」 | `diets.py` `TABLE`；`diets.md` |
| BR-M4-10 | 份量換算取整：克、公克、毫升、g、ml——≥10 取 5 的倍數、否則取整數（至少 1）；顆、個、根、條、片、塊、瓣、朵、粒、隻、支、盒、包、碗、杯、份、大匙、小匙、湯匙、茶匙、匙——取 0.5（至少 0.5）；其他單位——取小數 1 位（至少 0.1）；上限 999999；「適量」不換算；外部食譜不換算 | `rules.py` `scale_quantity`、`scale_recipe` |
| BR-M4-11 | 少油少鹽門檻：油 ≤10 mL／人、鹽 ≤2 g／人（參考值，非醫學標準）；「適量」估算油 15、鹽 3、醬料 15；單位換算匙＝15（大匙）、茶匙＝5；油脂換算比例植物油與豬油 1、奶油 0.8、鮮奶油 0.35、奶油乳酪 0.33；醬油類含鹽 15%、甜辣類 5% | `health.py` |
| BR-M4-12 | 候選數量：`max(12, count+5)`；道數上限 `MAX_COUNT=10`；LLM 回答最多採用 3×10 個編號；`exclude_titles` 最多 200 個 | `candidates.py`、`schemas.py`、`rerank.py` |
| BR-M4-13 | 提示詞與模型記錄：規則模式 `model=recipe-catalog`、`prompt_version=catalog-v1`；LLM 推薦 `rerank-v3`；對話 `chat-v3`；`RecipeCatalog.source` 與 `prompt_version` 的值不得更動（NFR-COMP-02） | `rerank.py`、`chat.py`、`rules.py` `CATALOG_*` |
| BR-M4-14 | `apply_preferences=true` 時：4～5 星與喜歡的菜系排在四組之前，1～2 星的菜不出現；`false` 時不影響排序或排除，但仍顯示會員星等；過敏與忌口不受此開關影響 | `taste.py`；`api_extensions.md`「M5」；W2 已決定 1（偏好本體屬 M5） |
| BR-M4-15 | 食譜庫收錄規則：主要食材皆在食材主檔 200 樣內（調味料與蛋除外）、同菜名＋同主要食材只留一筆、菜系固定 6 項（台式、義式、日式、西式、韓式、東南亞）、廚具固定 8 項 | `library.py`；`import_recipe_library.py`；W2 筆記 |
| BR-M4-16 | 食材與推薦不得使用「換一批」以外的跨請求狀態：對話狀態（`history`、`diets`、`exclude_titles`）一律由前端帶回，後端不保存 | `router.py`；`Recommendation.of` 排除 `exclude_titles`、`diets` |

**對話飲食限制（BR-M4-09 明細，皆為文字比對）**

| 代號 | 名稱 | 規則（畫面說明） | 提醒 |
|---|---|---|---|
| `plain` | 素食 | 排除肉、海鮮與葷高湯，可能含蛋、奶、蔥蒜 | 加工品自行看成分標示 |
| `vegan` | 全素 | 排除肉、海鮮、蛋、奶、蔥蒜韭（程式另排除蜂蜜） | 同上 |
| `allium` | 五辛素 | 排除肉、海鮮、蛋與奶，可能含蔥蒜 | 同上 |
| `ovo_lacto` | 蛋奶素 | 排除肉、海鮮與蔥蒜韭 | 同上 |
| `ovo` | 蛋素 | 排除肉、海鮮、奶與蔥蒜韭 | 同上 |
| `lacto` | 奶素 | 排除肉、海鮮、蛋與蔥蒜韭 | 同上 |
| `pesc` | 海鮮素 | 排除肉類與肉高湯，可能含海鮮、蛋、奶 | 同上 |
| `jain` | 耆那教飲食 | 排除肉、海鮮、蛋、酒、蜂蜜、菇類、蔥蒜與根莖類 | 同上 |
| `halal` | 清真 | 排除豬肉、酒類（含米酒、味醂）、血製品與來源不明高湯 | 不等於清真認證；雞牛羊肉請用認證的，醬油、味噌可能含微量酒精，海鮮依教派不同 |
| `kosher` | 猶太潔食 | 排除豬肉、貝蝦蟹、花枝類、無鱗魚，且肉與奶不同道 | 不等於潔食認證；肉類與酒請用認證的，廚具也要分開 |
| `no_beef` | 不吃牛 | 排除牛肉與牛油類 | 同 `plain` |
| `no_pork` | 不吃豬 | 排除豬肉、豬肉加工品與來源不明高湯 | 同 `plain` |
| `no_alcohol` | 不含酒 | 排除酒類（含米酒、味醂） | 同 `plain` |
| `pregnant` | 孕期 | 排除酒類、生食與半熟蛋、生菜沙拉，以及旗魚、鮪魚等大型魚 | 不是醫療建議 |
| `gout` | 痛風 | 排除內臟、肉湯高湯、酒類、乾香菇與高普林魚貝 | 不是醫療建議 |
| `low_sugar` | 不加糖 | 排除加糖、蜂蜜與甜醬的菜；不計算飯麵醣量 | 不是醫療建議 |
| `low_salt` | 少油少鹽 | 只列估算後少油少鹽的菜（同 FR-M4-12 判定） | 不是醫療建議 |
| `gluten_free` | 無麩質 | 排除麵食、麵粉與一般含小麥的醬油、味噌、加工肉品 | 乳糜瀉患者請認明無麩質標示，並注意交叉接觸 |
| `dairy_free` | 無乳製品 | 排除牛奶、奶油、起司等 | 同 `plain` |
| `kidney` | 腎臟病（無法篩選） | 不篩選 | 不是醫療建議 |

**資料需求**

| 資料 | 讀／寫 | 說明 |
|---|---|---|
| `recipe_catalog` | 讀；網路食譜寫入 | 共用食譜（不綁定會員）；唯一索引（`source`, `external_id`）；欄位含 `title`、`cuisine_tag`、`tags`、`ingredients`、`steps`、`required_kitchenware`、`servings`、`minutes`、`difficulty`、`source_url`、`source_license`；`source` 值含 `web_search`、自編庫與官方庫之來源代號 |
| `recipe_recommendations` | 寫 | `user_id`、`request_json`（不含 `exclude_titles`、`diets`，對話另不含 `message`、`history`）、`model`、`prompt_version`、`status`（有結果 `success`、否則 `empty`） |
| `recipes`、`recipe_ingredients`、`recipe_steps`、`recipe_kitchenware` | 寫、讀 | 會員的推薦／日記快照；`recipes` 含 `servings`、`base_servings`（migration 0007，可空）、`preference_key`、`preference_features`、`warnings`、`recommendation_id` |
| `cooking_history` | 寫、讀 | 完成料理紀錄，含 `request_id` 與請求雜湊以支援冪等 |
| `recipe_ratings` | 讀 | M5 擁有；M4 讀取以套用偏好與顯示星等 |
| 庫存批次（`ingredients`）、家庭限制、廚具 | 讀；完成料理時寫庫存狀態 | 分屬 M3、M1；M4 經各 context 的 `api` 模組存取 |
| 食材主檔 200 樣、固定清單（菜系 6 項、廚具 8 項、過敏 11 類） | 讀 | `food_knowledge` context |

資料筆數（僅列來源有載明者）：W2 自編庫 1,585 道（`data/recipes/recipe_library_w2.json` 已核對）；官方來源檔 1,723 道，預設匯入 1,011 道（`tests/test_official_recipes.py` 斷言）；歷史 Wikibooks 食譜 94 道（歸檔筆記）；食藥署營養資料 2,213 筆屬營養章節。

## 4.4.5 介面需求

**使用者介面**（頁碼為前端 hash，`frontend/src/member.ts` `titles`；實作 `frontend/src/recipes.ts`）

| 頁 | 名稱 | M4 相關內容 |
|---|---|---|
| UI-008 | 智慧料理推薦 | 推薦設定表單（人數、道數、難度、食材、廚具、成員、排除忌口、允許缺料、優先即期、少油少鹽、套用偏好）、資料外送同意勾選、對話框（送出、換一批、重新開始對話）、食譜資料庫入口（`#8/catalog`） |
| UI-009 | 料理推薦結果 | `ranked_by` 橫幅、偏好橫幅、食譜卡（齊全標示、缺料、缺廚具、`reason`、來源連結）、「換一批」 |
| UI-010 | 料理詳細頁 | 食材（含份量換算說明）、步驟、`warnings`、完成料理入口 |
| UI-011 | 料理完成確認 | 逐筆確認食材狀態並送出；失敗時保留待送請求供安全重送 |
| UI-021 | 料理日記 | 已評價與已完成料理 |
| UI-008/catalog | 食譜資料庫 | 依菜系與菜名瀏覽，一次 100 道，「顯示更多」 |

介面應跳脫所有動態文字，來源連結只允許 http(s)（`safeSource`；NFR-SEC-05 屬部分達成，見 PRD）。

**軟體介面（API）**

| 方法與路徑（前綴 `/api/v1`） | operationId | 編號 | 成功 | 實作的錯誤狀態 |
|---|---|---|---|---|
| `POST /recipes/recommendations` | `post_recipes_recommendations` | API-036 | 200 | 400 `VALIDATION_ERROR`、401 `UNAUTHORIZED`、403 |
| `POST /recipes/chat` | `post_recipes_chat` | 擴充 | 200 | 400 `VALIDATION_ERROR`、401、403 |
| `GET /recipe-catalog` | `get_recipe_catalog` | 擴充 | 200 | 400 `VALIDATION_ERROR`、401、403 |
| `GET /recipes/{id}` | `get_recipes_id` | API-037 | 200 | 400、401、403、404 `NOT_FOUND` |
| `POST /recipes/{id}/complete` | `post_recipes_id_complete` | API-038 | 200 | 400 `VALIDATION_ERROR`、401、403、404、409 `CONFLICT` |
| `GET /recipes/history` | `get_recipes_history` | API-039 | 200 | 401、403 |

說明：
- 403 的來源為共用授權層（原契約），M4 程式碼未另行產生；正確性以原契約與共用層為準。
- 錯誤格式為 `{"success":false,"error":{code,message}}`（NFR-COMP-01）。
- 推薦與對話在 LLM／外部服務失敗時不回 503，而是回 200 並降級（與原契約 YAML 的 503 敘述不同，見 FR-M4-01 備註）。
- 回應選填欄位（`reason`、`source`、`source_url`、`ranked_by`、`cuisine`、`preferences`）只出現在 `POST` 推薦與對話的回應；對話另有 `understood`、`note`、`applied`、`diets`。
- 與 M5 共用但不屬本章：`PUT /recipes/{id}/rating`、`PUT /recipe-catalog/{id}/rating`；與 M7 共用：`POST /shopping/from-recipe`。

**外部服務**

| 服務 | 用途 | 環境變數與預設 | 失敗時行為 |
|---|---|---|---|
| Ollama（本機 Qwen） | 推薦重排、對話解析、外部食譜翻譯、（備援）整理網頁食譜 | `OLLAMA_BASE_URL`、`OLLAMA_MODEL`（兩者任一空白＝停用）；`OLLAMA_TIMEOUT_SECONDS` 範圍 1～120、預設 20（無效值視為停用）；`format=json`、`temperature=0.2`、`keep_alive=30m`；`OLLAMA_BASE_URL` 僅接受 http／https、不可含帳密 | 視為不可用，退回規則推薦／關鍵字比對 |
| Gemini（文字，先於 Qwen） | 同上 | `GEMINI_LLM_ENABLED`（預設 0，須為 1）、`GEMINI_API_KEY`、`GEMINI_LLM_MODEL`（預設 `gemini-3.5-flash-lite`，逗號分隔最多 3 個依序嘗試）、`GEMINI_LLM_TIMEOUT_SECONDS` 範圍 1～120、預設 15 | 429、503、逾時 → 改用 Qwen 並冷卻 300 秒；格式錯 → 改用 Qwen；皆失敗 → 規則模式 |
| Gemini（整理網頁） | 將 Tavily 網頁整理成食譜 | `GEMINI_API_KEY`（共用）、`GEMINI_MODEL`（預設 `gemini-3.5-flash-lite`） | 503 重試 1 次（間隔 1 秒）；仍失敗改用本機 Qwen；再失敗回空清單 |
| Tavily | 上網搜尋食譜 | `WEB_RECIPES_ENABLED`（預設 0）、`TAVILY_API_KEY`、`WEB_RECIPES_TIMEOUT_SECONDS`（預設 25，夾在 5～60）；每次最多 6 頁、5 道食譜、3 個詞；快取 600 秒 | 回空清單，改用規則推薦 |
| TheMealDB | 外部英文食譜 | `MEALDB_ENABLED`（預設 0）、`MEALDB_API_KEY`（預設 `1`）、`MEALDB_TIMEOUT_SECONDS`（預設 4，夾在 1～15）；最多 3 個搜尋詞、6 道 | 外部清單視為空，只用食譜庫 |

共通安全：所有外送呼叫不走環境代理、不跟隨轉址、限制回應大小（Ollama／Gemini 1 MiB、TheMealDB 2 MiB、Tavily 與網頁整理 4 MiB）、JSON 解析拒絕重複鍵與非法常數（`backend/integrations/http.py`）。外送內容只含食材名稱、菜名、口味、廚具、飲食限制與對話描述，不含姓名、帳密或使用者 ID。

## 4.4.6 模組非功能需求與限制

| 編號 | 需求 | 對應 PRD NFR／來源 |
|---|---|---|
| NFR-M4-01 | 系統應在任何外部服務（Gemini、Ollama、Tavily、TheMealDB）不可用時仍可取得規則推薦（回 200），不得因此回 503 | NFR-AVL-01；FR-M4-01 |
| NFR-M4-02 | 系統應使 LLM 逾時可設定：Ollama 預設 20 秒（1～120）、Gemini 預設 15 秒（1～120）、網路食譜預設 25 秒（5～60）、TheMealDB 預設 4 秒（1～15）；本機 Qwen 首次載入約 10～60 秒、之後每次約 2～3 秒（歸檔筆記），第一次可能超過逾時而退回規則推薦 | NFR-PERF-01（P95 基準 TBD，無量測） |
| NFR-M4-03 | 系統不得把使用者 ID、姓名、帳號傳給任何 LLM 或外部服務；對話原文與 `diets` 不得存進資料庫或 log | NFR-PRI-01 |
| NFR-M4-04 | 系統應在 log 只記 LLM 呼叫的固定欄位（模型、工作、結果、耗時）與錯誤類別，不記提示詞、回答、候選或使用者原文 | NFR-OBS-01；`tests/test_llm_fallback.py::test_each_call_is_logged_without_content` |
| NFR-M4-05 | 系統應使推薦理由具決定性：由程式依庫存效期、缺料與廚具產生，同一資料同一輸入得到相同文字；LLM 不得影響理由內容 | FR-M4-04；`tests/test_llm_recommend.py::test_rule_reason`、`test_fixed_clock` |
| NFR-M4-06 | 系統應使外送 HTTP 不走系統 proxy、不跟隨轉址、限制回應大小並對查詢字串做 URL 編碼；來源連結只允許 http(s)（網路食譜另要求 https） | NFR-SEC-04 |
| NFR-M4-07 | 系統不得讓 LLM 輸出直接成為資料：LLM 輸出一律經 Pydantic（`extra=forbid`）驗證，食材可用性、廚具、排序由伺服器決定 | FR-M4-04；`tests/test_recipe_schemas.py::test_model_cannot_supply_available` |
| NFR-M4-08 | 系統不得在資料庫交易內等待 LLM 或外部查詢；等待結束後重新取得憑證與資料再存檔 | `recommend.py` `run`、`general_external` |
| NFR-M4-09 | 付費或有額度的外部 API（Gemini 文字、Tavily）目前沒有每會員或全站每日上限；Gemini 只有失敗冷卻（300 秒） | NFR-COST-01（部分）；4.4.7 |
| NFR-M4-10 | 新增擴充只能是擴充端點或選填欄位，並登記於 `docs/api_extensions.md` 與 `scripts/check_structure.py`；原 60 項契約不得變更 | NFR-COMP-01 |
| NFR-M4-11 | 食譜與營養資料授權：TheMealDB 條款只限開發與個人專案、政府教材著作權屬各出版機關，公開上線前須確認並顯名 | NFR-DATA-01 |

## 4.4.7 已知限制與未完成項目

| 編號 | 項目 | 說明與來源 |
|---|---|---|
| LIM-M4-01 | 未比對份量（FR-M4-13，未做） | 食譜要 10 顆洋菇、冰箱只有 1 盒仍顯示「食材齊全」；`ai-recipes-chat.md` 已知限制第 1 點 |
| LIM-M4-02 | 食材比對為整個名稱比對（加同義詞表） | 沒列進同義詞的名稱不會互相對應；白米與白飯被視為不同食材（歸檔已知限制第 4、6 項；現況來源未載明是否修正） |
| LIM-M4-03 | 過敏與飲食限制只做文字比對 | 看不出商品隱藏成分與交叉接觸；清真、潔食不等於認證；孕期、痛風、控糖、少鹽、腎臟病不是醫療建議 |
| LIM-M4-04 | 飲食限制規則來源未全數確認 | `diets.md`：控糖、少鹽、乳製品與醬油／味噌含小麥的部分沒有逐項找到官方文件，請團隊確認後再對外使用；程式與 PRD 未顯示已確認 |
| LIM-M4-05 | 腎臟病（`kidney`）無法篩選 | 需計算鉀、磷、蛋白質 |
| LIM-M4-06 | 有任何忌口就不用 TheMealDB | 為安全的取捨，多數家庭幾乎用不到（歸檔已知限制第 5 項） |
| LIM-M4-07 | AI 翻譯的外部食譜可能出現簡體字 | 專案已有 `opencc-python-reimplemented` 可套用；現況是否已用於翻譯輸出來源未載明（歸檔已知限制第 3 項；對話解析已以 `traditional()` 轉繁） |
| LIM-M4-08 | 食譜庫無飯、麵類；軟體海鮮不屬甲殼類 | 米、麵不在主檔 200 樣；花枝、蛤蜊選「甲殼類」仍會出現（W2 筆記「還要知道的事」） |
| LIM-M4-09 | 食譜未經人工試做 | 自編庫為 AI 依主檔撰寫，官方庫份量有 16 道偏多、202 道未寫幾人份（其中查不到者先當 2 人份） |
| LIM-M4-10 | 網路食譜與 Qwen 整理僅單機少量實測 | 2026-12-22 只以數句試過；M5 評價的 PostgreSQL 整合須在隔離測試庫驗收（W2 筆記「沒有測到的」）；FR-M4-09 維持「部分」 |
| LIM-M4-11 | Gemini 文字與 Tavily 無每日用量上限 | NFR-COST-01；Gemini 開啟後對話內容、食材名稱、廚具與飲食限制會送到 Google |
| LIM-M4-12 | 資料外送同意只在前端 | 「我確認可傳送上述資料給設定的 AI」為前端必勾，後端不接收也不驗證；規則推薦模式仍須勾選（W1 筆記已知限制） |
| LIM-M4-13 | 少油少鹽未計入本身含鹽食材 | 火腿、起司、泡菜等（W1 筆記已知限制） |
| LIM-M4-14 | 外部英文食譜每次翻譯的菜名可能不同 | 「換一批」不保證不重複（`api_extensions.md`） |
| LIM-M4-15 | 無效能基準 | NFR-PERF-01 P95 TBD；無量測資料 |
| LIM-M4-16 | 食譜資料授權待確認 | NFR-DATA-01；TheMealDB、政府教材、Wikimedia 圖 |
| LIM-M4-17 | 文件與契約不一致（保留記錄） | （a）YAML API-036 寫「模型不可用回 503」「`count` 最大 5」，現行為降級 200 與最大 10；（b）YAML 將 API-039 標 P2／deferred，PRD 將 FR-M4-11 標 P0；（c）`api_extensions.md` 仍有 `AI_ENABLED`、`low_oil_low_salt 不影響結果`、舊 `docs/features/m4-recommendation/` 路徑等過時敘述；（d）PRD 多處證據仍指向 `docs/features/m4-recommendation/*.md`（已移至 `archive/`），且 FR-M4-03 的證據欄重複列出 `allergens.py`、漏列 `rules.py` |

## 4.4.8 來源對照

| 原始筆記段落 | 本檔位置 |
|---|---|
| `ai-recipes-chat.md` 標題、分支與前言（沒有 AI 也能完整使用；60 支 API 未改） | 4.4.1；FR-M4-01 規格第 6 項；NFR-M4-01 |
| `ai-recipes-chat.md` 提示（效期估算、到期分級、保鮮提醒、還有剩嗎、庫存數量、浪費統計已移除，改用 M3） | 屬 M3 章節（4.3）；本檔 4.4.1 範圍說明 |
| `ai-recipes-chat.md` 一、2 今日推薦：從食譜資料庫推薦 | FR-M4-01 |
| 同上：四組排序、齊全標示、常備調味料 | FR-M4-02；BR-M4-02、04 |
| 同上：AI 幫忙排序、AI／規則標示、推薦理由 | FR-M4-04；NFR-M4-05 |
| 同上：食材同義詞 | FR-M4-02 規格第 11 項；BR-M4-06 |
| 同上：少油少鹽 | FR-M4-12；BR-M4-11 |
| 同上：外部食譜（TheMealDB） | FR-M4-10 |
| `ai-recipes-chat.md` 一、3 用說的找食譜（理解、先找食譜庫、不夠再找外部、可以接著講、時間限制） | FR-M4-05 |
| `ai-recipes-chat.md` 一、4 依人數換算份量（自動換算、好讀的數字、適量） | FR-M4-07；BR-M4-10 |
| `ai-recipes-chat.md` 二 安全與正確性：資料不外流 | NFR-M4-03；4.4.5 外部服務；FR-M4-04 備註（Gemini 取代「僅本機」敘述） |
| 同上：過敏從嚴 | FR-M4-03；BR-M4-07 |
| 同上：外部食譜從嚴 | FR-M4-10 規格第 2 項 |
| 同上：AI 出錯也不會壞、用最新資料存檔 | FR-M4-04 規格第 3、4、9、12 項；FR-M4-01 規格第 16 項 |
| 同上：外部連線、連結安全 | NFR-M4-06；FR-M4-10 規格第 9、10 項 |
| `ai-recipes-chat.md` 三 修正的既有問題（健康檢查版本、優先即期食材、備份工具、`updated_at`、欄位一致、CI） | 歷史紀錄，未轉為需求：屬已修正的缺陷與工具／維運變更（健康檢查與備份屬維運，非 M4）；「推薦與詳細欄位一致」已納入 FR-M4-11 規格第 2 項；「優先即期」納入 FR-M4-02 規格第 5 項 |
| `ai-recipes-chat.md` 四 升級與啟動（指令、資料庫版本表 0002～0007、環境變數、營養資料不自動匯入、Node 22、模型載入時間） | 4.4.4 資料需求（`base_servings` 0007）；4.4.5 外部服務（環境變數）；FR-M4-08 規格第 9 項；NFR-M4-02；Node 版本與升級指令屬維運，歷史紀錄，未轉為需求 |
| `ai-recipes-chat.md` 五 資料來源與授權（保存期限規則、營養資料、TheMealDB） | 保存期限規則屬 M3 章節（4.3）；營養資料屬營養章節；TheMealDB 見 FR-M4-10、NFR-M4-11 |
| `ai-recipes-chat.md` 六 技術重點（新檔案、新 API、新欄位、依賴注入、Prompt 版本、前端、工具） | 4.4.3 各 FR 的「實作」欄；BR-M4-13；4.4.5 軟體介面 |
| `ai-recipes-chat.md` 七 測試結果（434 通過、前端檢查、結構檢查等） | 歷史紀錄，未轉為需求：特定日期的測試快照，已被後續變更取代；現行驗證以各 FR 的「驗證」欄為準 |
| `ai-recipes-chat.md` 八 已知限制 1～7 | LIM-M4-01、LIM-M4-08（第 2、4、7 項中的資料量已過時，見 FR-M4-08 備註）、LIM-M4-07、LIM-M4-02、LIM-M4-06 |
| `diets.md` 前言（程式位置、AI 只幫忙聽懂） | FR-M4-06 規格第 7 項 |
| `diets.md` 條列規則（疊加、記住 vs 只管這次、前端帶著、只用在對話、只做文字比對） | FR-M4-06 規格第 3～6、13 項；LIM-M4-03 |
| `diets.md` 代號表（20 項） | BR-M4-09 明細表；FR-M4-06 規格第 1、12 項 |
| `diets.md` 參考來源 | FR-M4-06 備註；LIM-M4-04 |
| `diets.md` 末段（控糖、少鹽、乳製品、醬油味噌含小麥未找到官方文件） | LIM-M4-04 |
| `w1-expiry-mvp.md` 標題與「2026-12-18 調整：移除效期與庫存（M3）」 | 屬 M3 章節（4.3）；今日推薦改讀 M3 庫存函式見 BR-M4-01 |
| `w1-expiry-mvp.md` 一 今日推薦：食譜資料庫推薦 | FR-M4-01 |
| 同上：推薦排序（組內依已有食材比例 → 即期 → 已有數量 → 難度） | FR-M4-02 規格第 5 項；BR-M4-03 |
| 同上：齊全標示、取消主要食材、常備調味料、食材同義詞 | FR-M4-02 規格第 3、14 項；FR-M4-01 規格第 15 項；BR-M4-04、06 |
| 同上：過敏從嚴判斷 | FR-M4-03 |
| 同上：少油少鹽（94 筆中 43 筆符合） | FR-M4-12；筆數為歷史資料，未轉為需求 |
| `w1-expiry-mvp.md` 一 其他：營養資訊（食藥署 2,213 種食品） | 屬營養章節（FR-NU）；不在本章 |
| `w1-expiry-mvp.md` 二 修正的既有問題（健康檢查、優先即期、`safeSource`、備份工具、欄位不一致、CI） | 歷史紀錄，未轉為需求：已修正缺陷；`safeSource` 見 4.4.5 使用者介面；其餘同 `ai-recipes-chat.md` 三 |
| `w1-expiry-mvp.md` 三 部署與資料匯入（升級到 0006、營養資料不自動匯入、Node 22） | 歷史紀錄，未轉為需求（`shelf_life_rules` 已於 0006 移除，屬 M3）；不自動匯入原則見 FR-M4-08 規格第 9 項 |
| `w1-expiry-mvp.md` 四 資料來源與授權（營養資料） | 屬營養章節 |
| `w1-expiry-mvp.md` 五 測試結果（需重新執行） | 歷史紀錄，未轉為需求：測試快照已過期 |
| `w1-expiry-mvp.md` 六 已知限制（整名比對、94 筆、少油少鹽、改接 M3、營養排序、同意勾選） | LIM-M4-02、LIM-M4-13、LIM-M4-12；94 筆為歷史資料；「改接 M3」已完成（`candidates.py` `stock_pool` 使用 `inventory.remaining_batches`）；營養排序屬營養章節 |
| `w1-expiry-mvp.md` 七 主要異動檔案 | 4.4.3 各 FR 的「實作」欄；歷史清單，未轉為需求 |
| `w2-today-recommendation.md` 對照任務表 A-M4-1 | FR-M4-09 |
| 同上 A-M4-2（對話修正、改提示詞不換模型、程式把關） | FR-M4-05 規格第 4、14 項；FR-M4-04 備註（`chat-v3` 取代 `chat-v2`）；「不換模型的理由」為設計決策，未轉為需求 |
| 同上 B-M4-1（食譜庫 ≥800 道） | FR-M4-08；BR-M4-15 |
| 同上 B-M4-2（道數 1–10） | FR-M4-01 規格第 2、8 項；BR-M4-12 |
| 同上 B-M4-3（套用偏好） | BR-M4-14（偏好本體屬 M5：FR-M5-03） |
| `w2-today-recommendation.md` 匯入食譜庫 | FR-M4-08 規格第 6 項 |
| 同上 官方食譜庫（1,011 道、份量、過敏原重算、補調味料清單） | FR-M4-08 規格第 7、8 項；BR-M4-04；LIM-M4-09 |
| 同上 上網找食譜的設定 | FR-M4-09；4.4.5 外部服務 |
| 同上 找到的食譜自動存進食譜庫 | FR-M4-09 規格第 9 項；BR-M4-15 |
| 同上 接上偏好（給 M1、M5） | BR-M4-14；屬 M5 章節（FR-M5-03） |
| 同上 忌口補充（補充品項只擋更嚴） | FR-M4-03 規格第 3 項；BR-M4-07 |
| 同上 沒有測到的 | LIM-M4-10 |
| 同上 已決定 1（1–2 星只在套用偏好時隱藏） | BR-M4-14 |
| 同上 已決定 2（補上「蒸籠」廚具） | 歷史紀錄，未轉為需求：種子資料（`scripts/seed.py`）變更，屬 M1 主檔 |
| 同上 已決定 3（94 道 Wikibooks 食譜保留） | FR-M4-08 備註 |
| 同上 已決定 4（只缺提味食材不往後排） | FR-M4-02 規格第 1、4 項；BR-M4-05 |
| 同上 還要知道的事 1（M5 使用穩定食譜識別碼） | 屬 M5 章節；`preference_key` 見 FR-M4-08 規格第 4 項 |
| 同上 還要知道的事 2、3、4 | FR-M4-03 備註；LIM-M4-08 |
