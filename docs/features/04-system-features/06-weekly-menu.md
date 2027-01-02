# 4.6 M6 一週菜單

> 文件控制：模組 M6 一週菜單｜PRD 章節 §5.2（US-M6-01～03）、§6.6（FR-M6-01～10）、§7、附錄 A｜主要來源 [`README.md`](../archive/weekly-menu/weekly-menu.md)（M6 功能說明，歷史筆記）、`docs/api_extensions.md`「一週菜單草稿端點（補登記）」、`CHANGELOG.md`「M6 一週菜單與報價快取」、`backend/meal_planning/`、`backend/pricing/`｜事實基準：repo 程式碼優先於筆記。

## 4.6.1 說明與優先級

M6 依週起日、七餐總預算（TWD）、用餐人數與冰箱庫存，替會員安排週一到週日各一道晚餐。流程為「產生草稿 → 單日換菜 → 確認保存 → 取回 → 轉成採買清單」。草稿與換菜都不寫入資料庫；只有確認才保存。所有步驟都不扣減冰箱庫存。

| 需求 | 優先級 | 狀態（同 PRD §6.6） |
|---|---|---|
| FR-M6-01 | P0 | 完成 |
| FR-M6-02 | P0 | 完成 |
| FR-M6-03 | P1 | 完成（依賴 FR-M3-09 的備註數量） |
| FR-M6-04 | P1 | 完成；快取為磁碟 JSON、節流狀態在 process 內 |
| FR-M6-05 | P1 | 完成 |
| FR-M6-06 | P0 | 完成；草稿簽章與 JWT 共用金鑰 |
| FR-M6-07 | P1 | 完成 |
| FR-M6-08 | P0 | 完成 |
| FR-M6-09 | P2 | 完成（Docker 模式的 LLM 環境變數已傳入，預設關閉） |
| FR-M6-10 | P0 | 完成；前端已改走 draft/confirm，不再呼叫此端點 |

範圍外：全日飲食、健康或減重規劃；運費、促銷與其他餐次估價（UI 免責聲明）；為湊預算而縮減份量（原契約禁止）。

## 4.6.2 使用情境與刺激／回應

| 編號 | 刺激 | 預期回應 | 關聯需求 |
|---|---|---|---|
| S-M6-01 | 會員選週一、預算 1500、4 人，按「產生一週草稿」（正常） | 200，回傳七天各一道晚餐、整包估價與簽章快照；`weekly_meal_plans` 無新增 | FR-M6-01、06 |
| S-M6-02 | `week_start` 不是週一，或缺 `budget`（錯誤） | 400（驗證錯誤） | FR-M6-01 |
| S-M6-03 | 預算 100 小於可行最低估價（邊界） | 422 `LOW_BUDGET`，訊息含「預算不足，最低需 NT$…」與「目前預算可安排 N 天」；不縮減份量 | FR-M6-01 |
| S-M6-04 | 沒有符合廚具、限制與報價的七餐（錯誤） | 422 `NO_FEASIBLE_PLAN` | FR-M6-01、02 |
| S-M6-05 | 家庭成員過敏「雞蛋」，產生草稿（安全） | 草稿不含蛋類食材、步驟或菜名 | FR-M6-02 |
| S-M6-06 | 會員已把某菜評為 1 或 2 星，未勾選「套用偏好」（安全） | 該菜仍不出現 | FR-M6-02 |
| S-M6-07 | 冰箱有備註「庫存：6顆」的有標示效期雞蛋，計畫需 10 顆（正常） | 待買量為 4 顆；冰箱庫存不變 | FR-M6-03、08 |
| S-M6-08 | 備註缺數量、只有估計效期或單位不能換算（邊界） | 該批庫存不抵扣採買量 | FR-M6-03 |
| S-M6-09 | 賣場零售價缺漏，農糧署批發行情可用（正常） | 以批發均價按重量估價，來源標示農糧署 | FR-M6-04 |
| S-M6-10 | 行情快取空白且 `M6_MARKET_CACHE` 已設定（錯誤） | 503 `PRICE_PENDING`，提示稍後再試，並在背景嘗試更新 | FR-M6-04 |
| S-M6-11 | 按「換週三的菜」（正常） | 200，只有第 3 天改變，整週估價重算 | FR-M6-05 |
| S-M6-12 | 換菜找不到替代（錯誤） | 422 `NO_SWAP`，保留原草稿 | FR-M6-05 |
| S-M6-13 | 30 分鐘內按確認（正常） | 201，回 `{id}`，保存一筆計畫與七日列 | FR-M6-06 |
| S-M6-14 | 超過 30 分鐘、簽章錯誤或他人的草稿確認（錯誤） | 400 `INVALID_DRAFT` | FR-M6-06 |
| S-M6-15 | 同一份草稿重送確認（邊界） | 201，回同一個 `id`，不新增計畫 | FR-M6-06 |
| S-M6-16 | 草稿放置期間新增家人過敏，再確認（安全） | 422 `PLAN_CHANGED`，不保存 | FR-M6-06 |
| S-M6-17 | 保存第 31 筆計畫（邊界） | 最早一筆被移除，列表維持 30 筆 | FR-M6-07 |
| S-M6-18 | 取回尚無計畫的某週 | 200，`{"id": null}` | FR-M6-07 |
| S-M6-19 | 他人讀取你的計畫、或對他人計畫轉採買（越權） | 404 `NOT_FOUND` | FR-M6-07、08 |
| S-M6-20 | 計畫轉採買時帶入不在該計畫採買清單的品項 | 400，不寫入採買清單 | FR-M6-08 |
| S-M6-21 | AI 未啟用、逾時或回傳無效排序（錯誤） | 200，`mode` 為「規則排程」；畫面顯示改用規則排程的警示，預算與勾選保留 | FR-M6-09 |
| S-M6-22 | 呼叫原契約 `POST /meal-plans`（相容） | 201，保存七天計畫；無可行方案 422 | FR-M6-10 |

## 4.6.3 功能需求

#### FR-M6-01　產生七天晚餐草稿

| 屬性 | 內容 |
|---|---|
| 優先級 | P0 |
| 狀態 | 完成 |
| PRD | §6.6 |
| 介面 | `POST /meal-plans/draft`（operationId post_meal_plans_draft） |
| 實作 | `backend/meal_planning/interface/draft_router.py`（`Draft`、`draft`、`arrange`）、`backend/meal_planning/interface/schemas.py`（`MealPlanInput`）、`backend/meal_planning/domain/planner.py`（`build_plan`）、`backend/meal_planning/domain/search.py`、`backend/meal_planning/application/planner.py`、`backend/meal_planning/application/catalog.py`、`frontend/src/meal_plans.ts`（UI 16） |
| 驗證 | `tests/test_weekly.py`、`tests/test_meal_plan_schemas.py`、`tests/test_pg_meal_plans.py`、`e2e/browser_workflow.py` |

**規格**
1. 系統應接受 `week_start`（ISO 日期，須為週一）、`budget`（七餐總預算，TWD，1 至 1,000,000，最多兩位小數）、`people`（整數 1 至 12），以及選填布林 `exclude`、`preferences`（預設 false）。
2. 系統不得接受額外欄位，也不得接受字串或布林型態的 `budget`、`people`；不合法時應回 400。
3. 系統應回傳七天各一道晚餐（`day` 1 至 7）、每日食材與步驟、整包採買清單 `purchases`、整數的 `estimated_total`、`mode`、`preference_available`、`snapshot` 與 `signature`。
4. 系統不得使同一週出現重複的菜名。
5. 系統應盡量避免連續兩天使用相同的主要食材類別。
6. 系統應把最近到期的食材安排在前幾天，並在該日標示 `fresh`（優先使用的食材）。即期範圍為週起日與今日較晚者，到週起日後第 6 天為止。
7. 系統應保證 `estimated_total` 不超過 `budget`。
8. 系統應在預算不足時回 422 `LOW_BUDGET`，訊息包含本次搜尋找到的最低估價與可安排天數；不得以縮減份量湊預算。
9. 系統應在沒有可行方案時回 422 `NO_FEASIBLE_PLAN`。
10. 系統不得在產生草稿時寫入 `weekly_meal_plans` 或更動冰箱庫存。
11. 系統應在回應中標明人數換算後的完整食材量（份量依人數成比例，不依預算縮減）。

**驗收準則**
- Given 週起日為週一、預算 1500、人數 2 且會員擁有炒鍋與電鍋；When 呼叫草稿；Then 回 200，`plan.days` 長度為 7，七個 `title` 互不相同，`plan.estimated_total <= 1500`，且資料庫 `weekly_meal_plans` 筆數不變（`tests/test_pg_meal_plans.py` `verify_w2`）。
- Given 缺少 `budget`；When 呼叫草稿；Then 回 400。
- Given 預算 100；When 呼叫草稿；Then 回 422，訊息含「預算不足，最低需 NT$」。
- Given 冰箱有名稱為「地瓜」、週起日到期的食材；When 產生草稿；Then 第 1 天的 `fresh` 含「地瓜」。
- Given 七天主要食材類別為「雞肉、雞肉、豆製品、魚類、豬肉、雞蛋、菇類」；When 以規則排程；Then 相鄰兩天的 `main_group` 皆不同（`test_ai_avoids_adjacent_chicken_when_possible`）。
- Given 預算 1000000、人數 12；When 規劃；Then 七天且每項採買量不超過 999999，總額等於各項合計（`test_maximum_people_precision`）。
- Given `budget=1.001`、`0`、`1000001`、`"100"`、`true`、`NaN` 或 `people=13`、`1.5`、`true`；When 驗證；Then 全部被拒（`test_validation_bounds`）。

**備註**
- PRD 未列出 `budget` 的上下限、小數限制與「`week_start` 須為週一」；以上取自 `MealPlanInput` 與 `Draft.monday`（程式）。週一檢查沒有專屬自動化測試。
- 草稿的 `estimated_total` 為整數（整包估價逐項無條件進位後加總）；`weekly_meal_plans.estimated_total` 為 NUMERIC(12,2)。
- 搜尋以 beam search 擴充候選，細節不屬於需求。

#### FR-M6-02　飲食限制、廚具與低星料理排除

| 屬性 | 內容 |
|---|---|
| 優先級 | P0 |
| 狀態 | 完成 |
| PRD | §6.6 |
| 介面 | `POST /meal-plans/draft`（post_meal_plans_draft）、`POST /meal-plans/swap`（post_meal_plans_swap） |
| 實作 | `backend/meal_planning/interface/draft_router.py`（`weekly_restrictions`）、`backend/meal_planning/application/preferences.py`（`WeeklyProfile`、`weekly_profile`）、`backend/meal_planning/domain/taste.py`（`blocked`）、`backend/meal_planning/domain/planner.py`、`backend/meal_planning/domain/catalog_options.py`、`backend/meal_planning/application/planning_rules.py`、`frontend/src/meal_plans.ts` |
| 驗證 | `tests/test_weekly.py`（`test_weekly_negative_ratings_are_mandatory`、`test_egg_restriction_only_ignores_appended_notice`）、`tests/test_meal_plan_schemas.py`（`test_tool_and_restriction`）、`tests/test_pg_meal_plans.py`（`verify_egg_allergy`）、`tests/test_recipe_preferences.py` |

**規格**
1. 系統應排除含有任一家庭成員過敏原或忌口（`allergen`、`avoid`）的料理，比對範圍含菜名、食材名稱與步驟。
2. 系統應排除會員未擁有所需廚具的料理；沒有任何廚具設定時不得產生計畫。
3. 系統應排除會員評為 1 或 2 星的料理（以 `preference_key` 比對，或以去空白的菜名比對），不論「套用偏好」是否勾選。
4. 系統應在 `exclude` 為 true 時，另外排除家庭設定中列為「不喜歡」的食材；為 false 時不得因不喜歡設定而排除。
5. 系統應在 `preferences` 為 true 且會員有評價時，優先安排高星料理與相似食材或菜系；`preferences` 為 false 時偏好分數不得影響選擇。
6. 系統應在回應 `preference_available` 為 true 時才表示偏好已實際作用（`preferences` 為 true 且存在評價）。
7. 系統應在換菜（`swap`）時沿用相同的限制、廚具與評價規則，且依草稿簽章內記載的 `exclude`、偏好開關為準。
8. 系統不得因內建七道食譜的固定提示文字（「食用油與鹽適量調味…」）誤判為含蛋或含過敏原；其他步驟文字仍須比對。

**驗收準則**
- Given 家庭成員過敏「雞蛋」、候選有「炒飯（含雞蛋）」「拌飯（步驟拌入雞蛋）」；When 產生草稿並確認；Then 兩者皆不出現（`verify_egg_allergy`）。
- Given 評價 `a`=1 星、`b`=2 星（菜名 B）、`c`=5 星；When 開關為開或關；Then `a`、以菜名 B 命中者皆被擋，`c` 不被擋；偏好分數只在開關為開時大於 0（`test_weekly_negative_ratings_are_mandatory`）。
- Given 只擁有電鍋且過敏「黃豆」；When 規劃；Then 只剩「雞胸地瓜蔬菜餐」；無廚具時 `NoFeasiblePlan`（`test_tool_and_restriction`）。
- Given 菜 key 評 5 星、預算內；When `build_plan` 帶該評價；Then 該菜入選；評 1 星則不入選，且總額恰為預算上限仍為 7 天（`test_m5_rating_changes_weekly_selection_within_budget`）。
- Given 家庭限制以「過敏」＋該食材；When 以評價偏好規劃（舊版 `build_plan` 帶目錄食譜的路徑）；Then 目標食譜不入選（`test_weekly_catalog_candidate_uses_ratings_budget_and_tools`）。

**備註**
- PRD 證據欄只寫歷史筆記；實際規則在 `draft_router.weekly_restrictions` 與 `application/preferences.py`。
- 評價的寫入與星等規則屬 M5，見 [4.5](05-preference.md) FR-M5-02、FR-M5-03。
- `weekly_restrictions` 的來源為 `restrictions_for()`；`kind` 為 `allergen` 或 `avoid` 的限制永遠納入，其餘 `kind`（即「不喜歡」）只在 `exclude` 為 true 時納入（依程式篩選條件）。

#### FR-M6-03　庫存扣抵

| 屬性 | 內容 |
|---|---|
| 優先級 | P1 |
| 狀態 | 完成（依賴 FR-M3-09 的備註數量） |
| PRD | §6.6 |
| 介面 | `POST /meal-plans/draft`、`POST /meal-plans/swap`（無獨立端點） |
| 實作 | `backend/meal_planning/application/stock.py`（`fridge`、`AMOUNT`）、`backend/meal_planning/domain/allocation.py`（`allocate`、`applied`）、`backend/meal_planning/domain/measures.py`、`backend/meal_planning/domain/planner.py`、`backend/inventory/infrastructure/repository.py`（`labelled_in_window`）、`frontend/src/meal_plans.ts`（`stockSummary`，UI 16、17） |
| 驗證 | `tests/test_weekly.py`（`test_weekly_batches_by_meal_date`、`test_amis_report_and_net_cost`、`test_reprice_after_ai_moves_dinner_past_expiry`、`test_weekly_units`）、`tests/test_meal_plan_schemas.py` |

**規格**
1. 系統應只把狀態為「剩餘」、效期來源為包裝標示（`label`）、效期不早於「週起日與今日較晚者」、且購買日不晚於今日的食材視為可抵扣庫存。
2. 系統應從冰箱備註讀取庫存量；備註須單獨一行，格式為「庫存：<數字><單位>」，單位限公斤、公克、克、kg、g、公升、毫升、ml、cc、l、顆、粒，且整則備註只能有一個符合的行。
3. 系統不得抵扣缺少數量、數量為 0、只有估計效期、單位無法換算或單位與計價單位不同的庫存。
4. 系統應依各用餐日分配庫存：某批庫存只能抵扣在其效期當日（含）以前的用餐日，且先使用較早到期的批次。
5. 系統應以「七餐總需求減去庫存抵扣」作為待買量，再估價。
6. 系統不得因規劃、換菜、保存或轉採買而修改庫存資料。
7. 系統應在沒有零售或批發報價的食材僅靠庫存抵扣時，要求庫存涵蓋整週用量；不足則該菜不入選。

**驗收準則**
- Given 豆腐庫存 [(第 1 天到期, 200 克), (第 5 天到期, 100 克)]、餐次需 150 克、180 克、100 盒；When 分配；Then 共抵扣 250 克，單位為「盒」者不抵扣；若餐次移到第 6 天以後則為空（`test_weekly_batches_by_meal_date`）。
- Given 絲瓜需 500 克、庫存 200 克；When 規劃；Then 採買量為 300 克；庫存 500 克時採買清單為空（`test_amis_report_and_net_cost`）。
- Given 沒有任何報價、庫存 500 克需 500 克；When 規劃；Then 總額為 0；庫存 499 克時回 `NoFeasiblePlan`。
- Given 冰箱備註「庫存：6顆」的有效雞蛋；When 計畫需 10 顆；Then 待買量為 4 顆，冰箱庫存不被扣減（US-M6-03；邏輯由 `allocate` 與上列測試涵蓋，備註文字解析 `AMOUNT` 本身無專屬測試）。
- Given AI 重排使某餐落在庫存批次到期後；When 重新計價；Then 回傳 None，改用原順序（`test_reprice_after_ai_moves_dinner_past_expiry`）。
- Given 單位「公克」「湯匙」「茶匙」「cc」；When 換算；Then 依程式內換算表（例如鹽 1 茶匙 = 5 克）轉成克或毫升（`test_weekly_units`）。

**備註**
- 備註數量為非正式欄位（PRD Q8 尚待決議是否正式化），故狀態標「依賴 FR-M3-09」。
- 即期食材名單 `urgent` 另取「剩餘且效期落在週內」的食材名稱，不限效期來源。

#### FR-M6-04　整包估價與行情快取

| 屬性 | 內容 |
|---|---|
| 優先級 | P1 |
| 狀態 | 完成；快取為磁碟 JSON、節流狀態在 process 內 |
| PRD | §6.6 |
| 介面 | `POST /meal-plans/draft`、`POST /meal-plans/swap`（估價在內部；無獨立端點） |
| 實作 | `backend/pricing/infrastructure/price_cache.py`（`live_prices`、`read_cache`、`refresh`、`package`）、`backend/pricing/infrastructure/amis.py`（`parse_report`、`refresh_report`）、`backend/pricing/domain/quotes.py`（`select_quotes`）、`backend/meal_planning/domain/planner.py`（`price_needs`）、`backend/meal_planning/interface/draft_router.py`（`price_inputs`）、`backend/main.py`（`lifespan`）、`compose.full.yaml`（`m6_markets` 卷）、`CHANGELOG.md`「M6 一週菜單與報價快取」 |
| 驗證 | `tests/test_m6_cache.py`、`tests/test_weekly.py`（`test_weekly_market_packs_and_false_matches`、`test_amis_report_and_net_cost`、`test_seasonings_are_not_flavoured_products`）、`tests/test_meal_plan_schemas.py` |

**規格**
1. 系統應以賣場零售報價按整包估價：每項所需包數為「需求量除以包裝量」無條件進位，費用為包數乘包價，整週逐項進位為整數 TWD。
2. 系統應只比較名稱與單位完全相同的報價，不得做任意重量／數量換算；缺貨與非 TWD 報價不得列入。
3. 系統應在缺少零售價的食材改用農糧署批發均價，依重量（克）按比例估價，不得以整公斤無條件進位；批發行情的交易日須在查詢日前 3 日內，且僅限「104 台北二」市場。
4. 系統應以固定參考價補上沒有零售報價的米酒（臺灣菸酒公告價），並標示為參考價。
5. 系統應在 `M6_MARKET_CACHE` 已設定時，以磁碟快取的賣場報價取代資料庫展示報價；快取讀取時，距觀測時間超過 24 小時的報價不得採用。
6. 系統應在快取內報價距觀測時間超過 1 小時時，觸發背景更新；兩次觸發間隔不得少於 10 分鐘；更新失敗時應保留仍在 24 小時內的舊資料，查不到有效商品時不得覆寫原檔。
7. 系統應在 `M6_WARM_CACHE=1` 且 `M6_MARKET_CACHE` 非空時，於應用啟動時預先讀取快取並觸發過期項目更新；路徑為空字串時不得啟動預熱。
8. 系統應在快取模式下沒有任何可用報價時回 503 `PRICE_PENDING`（訊息「正在更新賣場價格，暫無可用報價，請稍後再試。」）。
9. 系統應在儲存計畫時保留當時採用的報價快照，之後行情變動不得改變已保存計畫的金額。
10. 系統應以新臺幣整數顯示採買估價與預算差額；含合成展示報價（`demo`）的計畫應提示不得視為實際省下的金額。

**驗收準則**
- Given 批發報表交易日距今超過 3 日或市場為「台北一」；When `parse_report`；Then 回空清單；符合者回 1 筆（絲瓜 30.8 元/公斤）（`test_amis_report_and_net_cost`）。
- Given 絲瓜批發價 30.8 元/公斤，需 500 克、庫存 200 克；When 規劃；Then 總額 10、採買量 300 克；改為零售 250 克/35 元，庫存 200 克時總額 70、庫存 250 克時總額 35。
- Given 快取檔觀測時間為 2 小時前且更新失敗；When `read_cache`；Then 報價仍採用且該品項列為過期；為 25 小時前時不採用（`test_market_failed_update_keeps_only_valid_cache`）。
- Given `M6_WARM_CACHE=1` 且 `M6_MARKET_CACHE=/cache`；When 啟動；Then 呼叫預熱 1 次；路徑為空或 `M6_WARM_CACHE=0` 時 0 次（`test_market_startup`）。
- Given 商品標題「冷凍高麗菜水餃 910g」「有機地瓜葉 250g」「無鹽奶油 100g」；When 比對；Then 不被當成高麗菜、地瓜、鹽（`test_weekly_market_packs_and_false_matches`）。
- Given 「洗選蛋 600g±15g(10入)」；When 解析包裝；Then 為 10 顆（`test_weekly_market_packs_and_false_matches`）。
- Given 第一次啟動快取尚空；When 產生草稿；Then 503 `PRICE_PENDING`（由 `price_inputs` 實作；無自動化測試）。

**備註**
- PRD 敘述「賣場報價按整包計 → 缺零售價時用 AMIS 或固定參考價」。程式中 AMIS 批發價按重量計、不是整包，且上限只採「近 3 日交易日」；固定參考價目前只有米酒一項。這些細節以程式為準。
- 節流狀態（下一次可更新的時間）在 process 記憶體，多 worker 或多副本時各自計時；更新過程由單一鎖保護，同一時間只執行一批（`_refresh_lock`）。
- 本地展示模式（`M6_LOCAL_DEMO=1`）會補入合成展示包裝與價格，不寫入 `price_comparisons`；與正式估價互斥，不屬於需求。
- CHANGELOG 另載：`M6_SKIP_BROWSER_REFRESH=1` 讓背景更新跳過需要 Chromium 的賣場，保留給 M7 即時查詢使用。

#### FR-M6-05　單日換菜

| 屬性 | 內容 |
|---|---|
| 優先級 | P1 |
| 狀態 | 完成 |
| PRD | §6.6 |
| 介面 | `POST /meal-plans/swap`（operationId post_meal_plans_swap） |
| 實作 | `backend/meal_planning/interface/draft_router.py`（`Swap`、`swap`、`verified`）、`backend/meal_planning/domain/planner.py`（`fixed`、`skip`、`swap_day`、`previous`）、`frontend/src/meal_plans.ts`（`data-swap` 按鈕） |
| 驗證 | `tests/test_pg_meal_plans.py`（`verify_w2`）、`tests/test_meal_plan_schemas.py`（`test_no_duplicate_swap_when_pool_exhausted`、`test_swap_over_budget`）、`tests/test_weekly.py`（`test_full_pool_budget_and_variety`） |

**規格**
1. 系統應接受 `{snapshot, signature, day}`，`day` 為 1 至 7 的整數；範圍外應回 400。
2. 系統應先驗證草稿簽章、效期與擁有者（同 FR-M6-06），失敗回 400 `INVALID_DRAFT`。
3. 系統應只替換指定的一天，其他六天的內容與順序不得改變。
4. 系統不得選回目前另外六天的菜，也不得選回被換掉的那一道。
5. 系統應重新計算整週估價與採買清單，估價不得超過預算。
6. 系統應優先避免再選到同一格先前被換掉的菜（以 `replaced` 歷史排序，最多保留 16 筆）。
7. 系統應在找不到符合限制、預算與報價的替代時回 422 `NO_SWAP`，訊息為「換菜失敗，保留原草稿。…」，且不得改變任何已保存資料。
8. 系統不得因換菜寫入資料庫；回應應含新的 `snapshot` 與 `signature`，30 分鐘有效期重新起算。
9. 系統應在換菜時沿用該草稿簽章內記載的 `exclude` 與偏好開關。

**驗收準則**
- Given 有效草稿；When 以他人的 token 換第 3 天，或 `day=8`；Then 皆回 400（`verify_w2`）。
- Given 有效草稿；When 換第 3 天；Then 回 200，新計畫七天不重複、第 3 天標題不同於原標題、其餘六天逐項相等，`sum(purchases.total) ≈ estimated_total` 且不超過預算，`GET /meal-plans/week/{start}` 仍為 `{"id": null}`。
- Given 內建候選只剩原七道；When 換菜；Then 回 `NoFeasiblePlan`（訊息含「沒有不重複」），API 層為 422 `NO_SWAP`（`test_no_duplicate_swap_when_pool_exhausted`）。
- Given 預算 1 元；When 換菜；Then 拋出 `BudgetShortfall`，最低估價大於 1（`test_swap_over_budget`）。
- Given 完整食材池且預算寬鬆；When 換掉非雞肉的一天；Then 替代菜不屬於雞肉類，且不在其餘六天與原標題之中（`test_full_pool_budget_and_variety`）。

**備註**
- PRD 寫「排除原七道」。程式對「其餘六天＋被換掉的那一道」硬排除；曾在先前換菜被換掉的菜（`replaced` 歷史）只降低順位，不是硬排除，因此連續多次換同一天時，早先被換掉的菜在候選耗盡時可能回來。
- 換菜的 `NoFeasiblePlan` 與 `BudgetShortfall`（子類別）都映射為 `NO_SWAP`，不會出現 `LOW_BUDGET`。

#### FR-M6-06　草稿簽章快照與確認保存

| 屬性 | 內容 |
|---|---|
| 優先級 | P0 |
| 狀態 | 完成；草稿簽章與 JWT 共用金鑰 |
| PRD | §6.6 |
| 介面 | `POST /meal-plans/confirm`（operationId post_meal_plans_confirm） |
| 實作 | `backend/meal_planning/interface/draft_router.py`（`signature`、`verified`、`preview`、`confirm`、`Confirmation`）、`backend/meal_planning/domain/meal_plan.py`（`MealPlan`、`PlanChanged`）、`backend/meal_planning/infrastructure/repository.py`（`SqlMealPlanRepository.add`、`find_id_by_signature`）、`backend/kernel/security.py`（`key`）、`alembic/versions/0012_draft_confirmation.py` |
| 驗證 | `tests/test_pg_meal_plans.py`（`verify_w2`、`verify_egg_allergy`）、`tests/test_recipes_meal_plan_domain.py`（`test_a_draft_is_rejected_when_a_day_is_no_longer_allowed`）、`e2e/browser_workflow.py` |

**規格**
1. 系統應把草稿以 HMAC-SHA256 簽章（金鑰取自 `JWT_SECRET_KEY`，前綴 `m6-draft:`），並於 `snapshot` 內記錄到期時間（產生時間後 1800 秒）。
2. 系統應在確認時驗證簽章、擁有者與到期；任一不符應回 400 `INVALID_DRAFT`（簽章錯誤訊息「草稿無效，請重新排週」，過期或他人草稿訊息「草稿已失效，請重新排週」）。
3. 系統應拒絕被修改過的 `snapshot`（包含多一個空白字元）或不是 64 位小寫十六進位的 `signature`，回 400。
4. 系統不得在確認前保存任何計畫；確認成功才寫入 `weekly_meal_plans` 與七筆 `weekly_meal_plan_days`，且兩者應在同一交易，任一日寫入失敗則整筆不保存。
5. 系統應在確認成功時回 201 與 `{id}`，並把 `week_start`、預算、人數、估價、七日內容與採買快照原樣保存。
6. 系統應使相同草稿（相同簽章）重送確認時回 201 與同一個 `id`，不得新增計畫。
7. 系統應在確認時重新檢查每一天：若該菜已被評為 1 至 2 星，或與目前家庭限制衝突，應回 422 `PLAN_CHANGED`（「評價或家庭限制已變更，請重新產生草稿。」），且不得保存。
8. 系統應在 `JWT_SECRET_KEY` 少於 32 位元組時回 500 `INTERNAL_ERROR` 而不是使用弱金鑰簽章。
9. 系統應在確認時套用「每位會員最多保留 30 筆」規則（見 FR-M6-07）。

**驗收準則**
- Given 有效草稿；When 以他人 token 確認；Then 400。
- Given 有效草稿；When `snapshot` 尾端加空白；Then 400。
- Given 資料庫在第 4 天寫入時模擬失敗；When 確認；Then 回 500，`GET /meal-plans/week/{start}` 的 `id` 仍為 null，且 `weekly_meal_plans` 無新增（`verify_w2`）。
- Given 有效草稿；When 確認兩次；Then 兩次皆 201 且 `id` 相同；`weekly_meal_plan_days` 為 7 筆；`GET /meal-plans/{id}` 的 `days` 等於草稿的 `days`。
- Given 草稿產生後新增家人過敏「雞蛋」且草稿含蛋類菜；When 確認；Then 422，重新產生草稿後確認為 201，保存的菜名不含蛋類（`verify_egg_allergy`）。
- Given 草稿簽發後超過 30 分鐘；When 確認；Then 400 `INVALID_DRAFT`（US-M6-01；邏輯為 `payload["expires"] <= time.time()`，無專屬時間流逝測試）。

**備註**
- 簽章與 JWT 共用 `JWT_SECRET_KEY`：更換金鑰會使所有未確認草稿失效；金鑰外洩同時影響兩者（PRD 狀態欄已載明）。
- `PLAN_CHANGED` 與重送冪等沒有出現在 PRD 的 FR-M6-06 敘述，屬程式實際行為；冪等查詢發生在 `PLAN_CHANGED` 檢查之前，已保存的相同簽章重送仍回原 `id`。
- 草稿 `snapshot` 內的 `plan` 含 `user_id`，確認時以該值與 token 比對。

#### FR-M6-07　保留 30 筆、取回與列表

| 屬性 | 內容 |
|---|---|
| 優先級 | P1 |
| 狀態 | 完成 |
| PRD | §6.6 |
| 介面 | `GET /meal-plans`（operationId get_meal_plans）、`GET /meal-plans/week/{start}`（operationId get_meal_plans_week_start）、`GET /meal-plans/{id}`（API-060，operationId get_meal_plans_id_） |
| 實作 | `backend/meal_planning/interface/draft_router.py`（`history`、`by_week`）、`backend/meal_planning/interface/router.py`（`get`、`serialize`、`owned`）、`backend/meal_planning/infrastructure/repository.py`（`trim_history`、`recent`、`latest_id_for_week`）、`backend/meal_planning/domain/meal_plan.py`（`HISTORY_LIMIT=30`）、`alembic/versions/0011_weekly_days.py`、`frontend/src/meal_plans.ts`（`historyForm`） |
| 驗證 | `tests/test_pg_meal_plans.py`、`e2e/browser_workflow.py` |

**規格**
1. 系統應在保存新計畫後，只保留該會員最新的 30 筆；超過時移除最早的（依 `created_at`、`id` 由新到舊排序後第 31 筆起）。
2. 系統應在移除計畫時一併移除其七日列（`weekly_meal_plan_days` 級聯刪除）。
3. 系統應在 `GET /meal-plans` 回傳該會員計畫列表，最多 30 筆，由新到舊，每筆含 `id`、`week_start`、`created_at`、`people`、`budget`；沒有計畫時回空陣列。
4. 系統應在 `GET /meal-plans/week/{start}` 回傳該週最近保存的計畫 `{id}`；該週沒有計畫時 `id` 為 null；`start` 不是合法日期時回 400。
5. 系統應在 `GET /meal-plans/{id}` 回傳保存當時的快照，含 `days`（附目前會員的 `rating`、`preference_key`）、`purchases`、`estimated_total`、`scope`、`created_at`。
6. 系統不得讓會員讀取他人的計畫或列表；他人計畫 id 應回 404 `NOT_FOUND`。
7. 系統應在前端以「計畫編號、預算、人數、週起日、儲存時間」顯示取回下拉選單；沒有 `week_start` 的舊資料顯示「舊版計畫」。

**驗收準則**
- Given 會員已有 30 筆計畫；When 再保存 1 筆；Then `GET /meal-plans` 長度為 30、第 1 筆為最新，最早那筆 `GET /meal-plans/{id}` 回 404，且其日列為 0 筆（`tests/test_pg_meal_plans.py`）。
- Given 會員 V 沒有任何計畫；When `GET /meal-plans`；Then 回空陣列；`GET /meal-plans/week/{start}`（V）回 `{"id": null}`。
- Given 已確認週起日 W 的計畫；When 重新整理並讀取該週；Then `GET /meal-plans/week/{W}` 回該計畫 id（`verify_w2`、`e2e/browser_workflow.py`）。
- Given 計畫屬於 U；When V 讀 `GET /meal-plans/{id}`；Then 404。

**備註**
- `docs/operations/known-issues.md` K10「刷新推薦列表／週映射不保留」已過時：週映射現由 `week_start`（Alembic `0011`）與 `GET /meal-plans/week/{start}` 提供，建議更新該條目。
- 舊版（`POST /meal-plans`）保存的計畫 `week_start` 為 NULL，不會被「依週取回」命中。
- `trim_history` 由確認與舊端點共用，並在會員列鎖內執行（`authorized()`）。

#### FR-M6-08　已保存計畫轉採買

| 屬性 | 內容 |
|---|---|
| 優先級 | P0 |
| 狀態 | 完成 |
| PRD | §6.6 |
| 介面 | `POST /meal-plans/{id}/shopping`（API-061，operationId post_meal_plans_id_shopping） |
| 實作 | `backend/meal_planning/interface/router.py`（`to_shopping`）、`backend/shopping/router.py`（`merge_pending`）、`backend/shopping/schemas.py`（`ConfirmedItems`）、`frontend/src/meal_plans.ts`（`weeklyShopping`、`planShoppingPayload`，UI 17） |
| 驗證 | `tests/test_pg_meal_plans.py`、`tests/test_meal_plan_schemas.py`（`test_shopping_confirmation`）、`e2e/browser_workflow.py`（E2E-11） |

**規格**
1. 系統應接受 `{items: [...]}`，件數 1 至 100，每項含名稱、單位與數量；`checked` 必須為 false，否則回 400。
2. 系統應只接受屬於該計畫 `purchases`（名稱與單位完全相同）的項目；任一項不在計畫採買清單中應回 400，且整批不寫入。
3. 系統應把確認的項目併入會員的待買採買清單：同名同單位（含同義名稱）已有待買項目時取較大需求，不得累加，重送不得使數量倍增。
4. 系統應預設待買量為「七餐需求減庫存扣抵」後的數量，並允許會員勾選與調整數量（前端：0.001 至 999999，三位小數）。
5. 系統不得修改冰箱庫存，也不得重算已保存的報價。
6. 系統應回傳 200 與更新後的採買清單。
7. 系統不得讓會員對他人的計畫轉採買；他人計畫 id 應回 404。

**驗收準則**
- Given 計畫 P 屬於 U；When V 呼叫 `POST /meal-plans/{P}/shopping`；Then 404，U 的採買清單仍為空。
- Given 項目含計畫外的「無關測試項目」；When U 呼叫；Then 400，`GET /shopping/items` 仍為空。
- Given 項目為計畫第一項採買；When U 呼叫兩次；Then 兩次回應相同，清單只有 1 筆；`GET /ingredients` 前後相同；V 的採買清單為空。
- Given 項目含 `"checked": true`；When 驗證；Then 被拒（`test_shopping_confirmation`）。
- Given 計畫需絲瓜 500 克、庫存 200 克；When 轉採買；Then 預設需求為 300 克（`purchases` 取自 `test_amis_report_and_net_cost` 的結果）。

**備註**
- 採買清單的合併規則與入庫屬 M7（FR-M7-01、05），此處只定義 M6 側的輸入檢查。
- 前端在送出前以瀏覽器 `confirm()` 對話框確認，並顯示「不影響庫存」。

#### FR-M6-09　AI 調整排序與規則排程回退

| 屬性 | 內容 |
|---|---|
| 優先級 | P2 |
| 狀態 | 完成（Docker 模式的 LLM 環境變數已傳入，預設關閉） |
| PRD | §6.6 |
| 介面 | `POST /meal-plans/draft`（回應 `mode`、`preference_available`） |
| 實作 | `backend/meal_planning/interface/draft_router.py`（`arrange`、`draft`）、`backend/integrations/llm/client.py`（`get_llm_client`）、`compose.full.yaml`（`GEMINI_LLM_ENABLED` 等）、`frontend/src/meal_plans.ts`（`d.mode` 警示） |
| 驗證 | `tests/test_weekly.py`（`test_expiry_precedes_llm_order`、`test_invalid_ai_falls_back`、`test_reprice_after_ai_moves_dinner_past_expiry`） |

**規格**
1. 系統應在 LLM 可用時，僅把七道菜名、即期食材名稱與（開啟偏好時）依偏好排序的菜名送給 AI，不得送出會員評價歷史。
2. 系統應只接受 `{"order": [...]}` 且為 0 至 6 各出現一次的整數（不含布林）；其他回傳一律視為不可用。
3. 系統應在 AI 回傳可用時，將 `mode` 設為「AI 排程」；不可用、逾時（`LLMError`）或沒有設定 LLM 時應設為「規則排程」。
4. 系統應在任何模式下，仍以即期食材優先、避免相鄰同類主食材為最後的排序依據；AI 的順序只在這些規則同分時保留。
5. 系統應在 AI 重排使庫存扣抵結果改變時重新估價；重新估價超出預算或不可行時，應改回規則順序排程。
6. 系統不得因 AI 不可用而回錯誤；預算、人數與勾選設定應保留。
7. 系統應讓畫面在 `mode` 為「規則排程」時顯示「AI 未啟用或未能提供可用的排序，已改用規則排程」的警示。
8. 系統應預設關閉所有 LLM 來源（`GEMINI_LLM_ENABLED` 預設 0、`OLLAMA_*` 預設空白）。

**驗收準則**
- Given AI 回 `{"order":[6,5,4,3,2,1,0]}`、即期食材為「地瓜」（第 4 道）；When 排程；Then `mode` 為「AI 排程」，第 1 天為地瓜那道，序為 `3,6,5,4,2,1,0`（即「3654210」），且 `missing_groups` 為 `["蔬菜","蛋白質"]`（`test_expiry_precedes_llm_order`）。
- Given AI 回 `None`、`[]`、`"invalid"`、`{}`、`{"order":[0,0,0,0,0,0,0]}`、含布林索引，或拋出 `LLMError("timeout")`；When 排程；Then `mode` 為「規則排程」，序為 `3,0,1,2,4,5,6`（`test_invalid_ai_falls_back`）。
- Given AI 把某餐移到庫存批次到期之後；When 重新估價；Then 回 None 並改用原順序（`test_reprice_after_ai_moves_dinner_past_expiry`）。

**備註**
- PRD 寫「AI 調整候選順序」；程式中 AI 只對已選定的七道菜排日序（不增減候選），日序最後仍由規則排序決定（見規格 4）。
- 只攔截 `LLMError`；其他種類的例外由 `chat_json` 的實作決定，來源未載明。
- 逾時秒數由 LLM 設定決定（`GEMINI_LLM_TIMEOUT_SECONDS` 預設 15、`OLLAMA_TIMEOUT_SECONDS` 預設 20，見 `compose.full.yaml`）。

#### FR-M6-10　原契約一週預算晚餐

| 屬性 | 內容 |
|---|---|
| 優先級 | P0 |
| 狀態 | 完成；前端已改走 draft/confirm，不再呼叫此端點 |
| PRD | §6.6 |
| 介面 | `POST /meal-plans`（API-059，operationId post_meal_plans） |
| 實作 | `backend/meal_planning/interface/router.py`（`create`）、`backend/meal_planning/domain/planner.py`（`build_legacy_plan`、`POOL`）、`backend/meal_planning/interface/schemas.py`（`MealPlanInput`）、`backend/meal_planning/infrastructure/repository.py` |
| 驗證 | `tests/test_pg_meal_plans.py`、`tests/test_meal_plan_schemas.py`、`tests/test_api.py`（路由存在與驗證）、`tests/test_recipe_preferences.py` |

**規格**
1. 系統應接受 `{budget, people}`（規則同 FR-M6-01 規格 1、2），不接受日期或其他欄位。
2. 系統應產生七天晚餐、完整採買明細與整包估價，並回 201；估價不得超過預算。
3. 系統應套用會員家庭限制、已擁有廚具與會員低星排除，並以多樣性優先、再依評價偏好、最後以整包成本選擇。
4. 系統應在無可行方案時回 422 `NO_FEASIBLE_PLAN`，不得縮減份量湊預算。
5. 系統應保存當次報價快照；之後行情或評價變動不得改變已保存計畫。
6. 系統不得因此端點修改庫存；此端點不使用庫存扣抵。
7. 系統應在保存後套用 30 筆保留規則（同 FR-M6-07）。

**驗收準則**
- Given 會員尚未設定廚具；When `POST /meal-plans {budget:1500,people:2}`；Then 422（`tests/test_pg_meal_plans.py`）。
- Given 擁有炒鍋與電鍋；When `budget=1.001`；Then 400；When `budget=1`；Then 422。
- Given 預算 1500、2 人；When 建立；Then 201，`scope=="dinner"`、`people==2`、7 天、`purchases` 非空、`estimated_total <= 1500`，且 `GET /meal-plans/{id}` 與回應相等。
- Given 內建候選與合成展示報價；When 規劃；Then 七天標題互不相同，各日食材量等於人數倍數，採買量等於七日總量，每項 `offer` 為最低成本報價（`test_seven_and_full_quantities`）。
- Given 同一輸入重複規劃；When 比較結果；Then 完全相同（確定性）（`test_deterministic_and_diversity_priority`）。
- Given 家庭過敏「鹽」；When 建立新計畫；Then 422，已保存計畫內容不變。

**備註**
- PRD 稱此端點為「固定候選」。程式中候選含內建七道食譜，另可加入至多 5 道有完整同名同單位報價的目錄食譜；七天允許重複（`combinations_with_replacement`），多樣性只是優先條件。現行 draft 路徑與此不同（不重複、跨整個食譜庫搜尋）。
- 此端點與 draft/confirm 為兩代實作且寫入同一張表（PRD 風險 R-11；開放問題 Q5：是否讓此端點改用新規劃器）。
- 原契約 YAML 對 API-059、API-060 仍標 `baseline-needs-migration`／`not-started` 與「展示版待改造／待開發」，已與實作不符。

## 4.6.4 業務規則與資料需求

| 編號 | 規則 | 來源 |
|---|---|---|
| BR-M6-01 | 預算為七餐總額，非每日預算；單位 TWD | 筆記「安排一週晚餐」；`MealPlanInput` |
| BR-M6-02 | 人數 1 至 12；份量依人數成比例，不依預算縮減 | `MealPlanInput`；API-059 描述 |
| BR-M6-03 | 同一週不重複；盡量避免連續同主食材 | `build_plan`、`arrange` |
| BR-M6-04 | 過敏、忌口、未擁有廚具、1～2 星料理為硬性排除；「不喜歡」食材只在 `exclude` 時排除 | `weekly_restrictions`、`blocked` |
| BR-M6-05 | 庫存扣抵只影響估價與採買清單，不修改庫存；先抵扣較早到期批次 | `allocate`；PRD 附錄 A |
| BR-M6-06 | 待買食材須有可計價的零售報價或批發行情，或庫存可涵蓋整週用量 | `price_needs`、`covered` |
| BR-M6-07 | 草稿 30 分鐘有效，HMAC 簽章綁定會員；確認才保存，相同簽章冪等 | `preview`、`verified`、`confirm` |
| BR-M6-08 | 每位會員最多保留 30 筆計畫，超過時移除最早一筆 | `HISTORY_LIMIT` |
| BR-M6-09 | 已保存計畫的報價與日菜為快照，不隨行情或評價自動變動 | 前端說明；FR-M5-02 |
| BR-M6-10 | 估價不含運費與促銷，僅為採買預算估算，非健康規劃 | `meal_plans.ts` 免責聲明 |

資料表與欄位（以 repo 內 Alembic 與 SQLAlchemy 模型核對）：

| 表／欄位 | 讀／寫 | 說明 |
|---|---|---|
| `weekly_meal_plans` | 寫（confirm、`POST /meal-plans`）、讀 | `id`、`user_id`、`draft_signature`（VARCHAR 64，唯一，Alembic `0012`）、`week_start`（DATE，可空，Alembic `0011`）、`budget`、`people`、`scope`（預設 `dinner`）、`estimated_total`、`days`（JSONB）、`purchases`（JSONB）、`created_at`；索引 `weekly_lookup (user_id, week_start, id DESC)`（`0011`）；基礎檢查見 `database/001_schema.sql`（預算 1～1000000、人數 1～12、`estimated_total <= budget`、`days` 長度 7、`purchases` 非空） |
| `weekly_meal_plan_days` | 寫、讀 | `plan_id`（外鍵、`ON DELETE CASCADE`）、`day`（1～7）、`meal`（JSONB）；主鍵 `(plan_id, day)`（Alembic `0011`） |
| `ingredients` | 讀 | 剩餘、包裝標示效期、備註庫存量；即期食材名單 |
| `recipe_catalog` | 讀 | 食譜、廚具、份量；摘要見 `load_catalog` |
| `price_comparisons` | 讀 | 資料庫報價模式的展示報價；快取模式不使用 |
| `recipes`、`recipe_ratings` | 讀、評價時寫 | 低星排除與偏好；見 4.5 |
| `shopping_items` | 寫（轉採買） | 由 M7 的 `merge_pending` 寫入 |
| 檔案快取 | 讀、寫 | `M6_MARKET_CACHE` 目錄下每個品名一個 `*.json`、`amis.json`；Docker 卷 `m6_markets` |

`0011` 與 `0012` 遇到「沒有 `recipe_ratings` 表」的舊版 M6 遷移歷史時會拋出 `RuntimeError`，需先以舊版升到 0010 再切換。`0011` 的 `downgrade()` 會刪除 `weekly_meal_plan_days` 與 `week_start`。

## 4.6.5 介面需求

**使用者介面**（UI-016 一週晚餐規劃、UI-017 採買快照，`frontend/src/meal_plans.ts`）：
- UI 16：「顯示週」選擇器、「建立新計畫」表單（預算、人數、「另排除不喜歡的食材」、「套用偏好」）、草稿預覽（含單日「換週○的菜」按鈕、`mode` 與偏好狀態、冰箱扣抵明細、整包報價細節）、「確認並儲存計畫」、取回下拉選單、「偏好一週食譜（不估價）」表單、已保存計畫與每日五星。
- UI 17：已保存計畫採買需求核對，逐項勾選與調整數量，送出前以瀏覽器對話框確認。
- 提示：草稿保留 30 分鐘；表單輸入變動時清除預覽；產生草稿期間不得重複送出。

**軟體介面**（皆在 `/api/v1` 下；錯誤格式 `{"success":false,"error":{code,message}}`）

| 方法與路徑 | operationId | 成功 | 已實作的錯誤 |
|---|---|---|---|
| `POST /meal-plans/draft` | post_meal_plans_draft | 200 | 400、401、422 `LOW_BUDGET`／`NO_FEASIBLE_PLAN`、503 `PRICE_PENDING`、500（金鑰不足）|
| `POST /meal-plans/swap` | post_meal_plans_swap | 200 | 400 `INVALID_DRAFT`／驗證、401、422 `NO_SWAP`、503 `PRICE_PENDING` |
| `POST /meal-plans/confirm` | post_meal_plans_confirm | 201 | 400 `INVALID_DRAFT`、401、422 `PLAN_CHANGED` |
| `GET /meal-plans/week/{start}` | get_meal_plans_week_start | 200 | 400、401 |
| `GET /meal-plans` | get_meal_plans | 200 | 401 |
| `GET /meal-plans/{id}` | get_meal_plans_id_（API-060） | 200 | 400、401、404 |
| `POST /meal-plans/{id}/shopping` | post_meal_plans_id_shopping（API-061） | 200 | 400、401、404 |
| `POST /meal-plans` | post_meal_plans（API-059） | 201 | 400、401、422 `NO_FEASIBLE_PLAN` |
| `POST /meal-plans/preference-preview`、`PUT /meal-plans/{id}/days/{day}/rating` | 見 4.5 | — | — |

草稿回應 `data`：`plan`（含 `user_id`、`week_start`、`people`、`budget`、`estimated_total`、`scope`、`days`、`purchases`）、`mode`、`preference_available`、`snapshot`、`signature`。擴充端點已登記於 `docs/api_extensions.md`；原 60 項契約檔未改。

**外部服務／資料**
- 賣場價格：經 `live_markets.compare` 抓取後寫入磁碟快取，賣場名單與抓取細節屬 M7（見 4.7）；好市多可能需要 Chromium（`M6_SKIP_BROWSER_REFRESH`）。
- 農糧署農產品批發行情（AMIS，`amis.afa.gov.tw`），只取 104 台北二市場。
- 臺灣菸酒公告的料理米酒參考價（固定值，非即時）。
- LLM（Gemini／Ollama，預設關閉）：只用於日序排序（FR-M6-09）。
- 環境變數：`M6_MARKET_CACHE`、`M6_WARM_CACHE`、`M6_SKIP_BROWSER_REFRESH`、`M6_LOCAL_DEMO`、`JWT_SECRET_KEY`。

## 4.6.6 模組非功能需求與限制

| 編號 | 需求 | 來源／對應 |
|---|---|---|
| NFR-M6-01 | 草稿簽章不得被偽造或重用於他人；金鑰長度至少 32 位元組 | `signature()`、`security.key()`；對應 PRD NFR-SEC-01、NFR-SEC-02 |
| NFR-M6-02 | 草稿與保存計畫以 token 中的 user_id 隔離，他人讀取回 404 | 對應 PRD NFR-SEC-02；`owned()` |
| NFR-M6-03 | 賣場與批發行情的抓取不得在草稿請求路徑上同步執行；請求只讀取快取並在背景更新 | `price_cache.py` 模組註解；對應 PRD NFR-PERF-02 |
| NFR-M6-04 | 外部行情或 AI 不可用時，已有快取仍可估價；AI 不可用時改規則排程 | 對應 PRD NFR-AVL-01；FR-M6-04、FR-M6-09 |
| NFR-M6-05 | 快取必須持久（Docker 卷），重建 API 容器不得清除；不得使用 `down -v` | `CHANGELOG.md` |
| NFR-M6-06 | 新增端點與欄位不得破壞原契約 API-059～061 | 對應 PRD NFR-COMP-01 |
| NFR-M6-07 | 產生草稿的 P95 回應時間、搜尋時間上限 | 來源未載明（TBD，對應 PRD NFR-PERF-01） |
| NFR-M6-08 | 頁面支援桌面與手機直向、橫向、極窄視窗 | 對應 PRD NFR-COMP-03；M6 本身的 E2E 為 Chromium 桌面流程 |

## 4.6.7 已知限制與未完成項目

- 報價快取為磁碟 JSON，更新節流在 process 記憶體；多 worker 或多副本會各自計時、可能重複抓取（PRD §6.6 狀態欄）。
- 草稿簽章與 JWT 共用同一金鑰；更換金鑰使未確認草稿失效（PRD §6.6 狀態欄）。
- 庫存扣抵依賴備註文字「庫存：數字＋單位」，數量尚未是正式欄位（PRD Q8）；備註解析沒有專屬自動化測試。
- 好市多報價需 Chromium，背景更新與 M7 即時查詢爭用瀏覽器時可用 `M6_SKIP_BROWSER_REFRESH=1` 緩解（`CHANGELOG.md`）。
- 第一次啟動且快取尚空時，草稿回 503 `PRICE_PENDING`，需等待背景更新。
- 舊版 `POST /meal-plans` 與 draft/confirm 為兩代實作並共用同一資料表（PRD R-11、Q5）；舊版保存的計畫沒有 `week_start`。
- 換菜的候選耗盡時回 422 `NO_SWAP`，不會放寬限制。
- 偏好一週食譜（FR-M5-05）不估價，與預算計畫分開（見 4.5）。
- 原契約 YAML 對 API-059、API-060 的實作狀態標示過時。
- 週起日須為週一的檢查與草稿過期（30 分鐘）沒有專屬時間流逝測試；`PRICE_PENDING` 無自動化測試。
- 隔離 PG 測試需 `FRESHCHEF_PG_TEST=1` 與 5434 埠隔離資料庫，預設略過；瀏覽器 E2E 需 Chromium。
- 估價不含運費、促銷與其他餐次；報價與供貨不代表現況（UI 免責聲明）。

## 4.6.8 來源對照

來源：[`docs/features/archive/weekly-menu/weekly-menu.md`](../archive/weekly-menu/weekly-menu.md)（無明確章節編號，依段落標題對照）

| 原始筆記段落 | 本檔位置 |
|---|---|
| 功能說明（總述：預算、人數、庫存、週一到週日每天一道晚餐、先看草稿再確認） | 4.6.1；FR-M6-01、FR-M6-06 |
| 安排一週晚餐（週起日、七餐總預算、人數 1～12、「產生一週草稿」、即期食材排前、不重複、避免連續主食材） | FR-M6-01 |
| 安排一週晚餐（AI 調整順序、未啟用／逾時／無效時改規則排程並保留設定） | FR-M6-09 |
| 飲食限制與個人偏好（排除過敏、忌口、1～2 星，不受「套用偏好」影響） | FR-M6-02 規格 1、3 |
| 飲食限制與個人偏好（「另排除不喜歡的食材」、「套用偏好」優先高星） | FR-M6-02 規格 4、5 |
| 飲食限制與個人偏好（「偏好一週食譜」不估價、不建立計畫） | 4.5 FR-M5-05（本檔不重述） |
| 庫存扣抵與預算估算（依用餐日分配、先用早到期、備註格式、不抵扣的條件） | FR-M6-03 |
| 庫存扣抵與預算估算（賣場報價整包計、批發行情或參考價、整數顯示、預算不足提示最低估價與天數、實際金額可能不同） | FR-M6-04 規格 1、3、4、10；FR-M6-01 規格 8 |
| 單日換菜（保留其他六天、排除原七道、重算費用、找不到時保留原草稿） | FR-M6-05 |
| 保存與取回計畫（產生與換菜不寫入、30 分鐘、確認才保存、重新整理顯示該週最近計畫） | FR-M6-06、FR-M6-07 規格 4 |
| 保存與取回計畫（30 筆上限、第 31 筆移除最早、下拉選單排序與顯示欄位） | FR-M6-07 |
| 保存與取回計畫（可為計畫內料理評分） | 4.5 FR-M5-02（本檔不重述） |
| 加入採買清單（核對扣庫存後待買食材、勾選、調整數量、加入 M7、不扣庫存） | FR-M6-08 |
| 筆記未涵蓋的實作行為（`PLAN_CHANGED`、冪等確認、`PRICE_PENDING`、行情快取細節、舊版 `POST /meal-plans`） | 由程式與 `CHANGELOG.md` 補入 FR-M6-04、06、10；此部分筆記無對應段落 |
