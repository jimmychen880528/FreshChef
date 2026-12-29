# 4.8 營養查詢

> 文件控制：模組「營養」｜PRD 章節 §6.8（FR-NU-01 ～ FR-NU-03）、§5.2 US-NU-01、§7 NFR-DATA-01｜來源：PRD 與程式碼（無原始功能筆記；資料來源研究見 `docs/database/nutrition-sources.md`）｜基準：分支 `docs/srs-features`，PRD 1.0 draft（2026-12-24）｜後端領域：`nutrition`

## 4.8.1 說明與優先級

營養查詢讓已登入的會員以食材名稱或俗名查詢「每 100 公克」的官方樣品成分（熱量、蛋白質、碳水化合物、脂肪、糖、膳食纖維、鈉）。資料只來自衛生福利部食品藥物管理署「食品營養成分資料集」（政府資料開放平台資料集 8543），由維運人員以命令列手動匯入；系統不推估個人熱量需求、不提供醫療或減重建議，也不以 LLM 或 seed 補造數值（PRD §3.2）。

| 需求 | 優先級 | 狀態 |
|---|---|---|
| FR-NU-01 營養查詢 | P1 | 部分：程式完成；正式資料不會由 migration 或 seed 自動匯入，2026-12-15 紀錄為「尚未匯入」，正式 DB 現況待確認 |
| FR-NU-02 官方 CSV 匯入 | P1 | 完成；2,213 筆樣品試跑通過 inspect |
| FR-NU-03 資料來源顯名 | P1 | 完成；正式發布前授權條文待確認 |

註：任務指示寫 FR-NU-01 ～ 02，PRD §6.8 實際有三項（含 FR-NU-03），本檔三項都收錄。

## 4.8.2 使用情境與刺激／回應

| 編號 | 刺激 | 預期回應 | 關聯需求 |
|---|---|---|---|
| SC-NU-01 | 會員查詢「樣品」，資料庫有兩筆樣品，一筆俗名完全等於「樣品」 | 回 200；完全相符者排在最前，其餘依名稱排序 | FR-NU-01 |
| SC-NU-02 | 查詢的食材有些營養素官方未分析 | 該營養素為 `null`，不顯示為 0；數值 0 照實回 0 | FR-NU-01 |
| SC-NU-03 | 查詢一個資料庫沒有的名稱 | 回 200，`items` 為空陣列 | FR-NU-01 |
| SC-NU-04 | 尚未匯入官方資料時查詢 | 回 503 `SERVICE_UNAVAILABLE`「尚未匯入官方營養資料」 | FR-NU-01 |
| SC-NU-05 | 資料庫讀取失敗 | 回 503「營養資料暫時無法讀取」 | FR-NU-01 |
| SC-NU-06 | `q` 為空、全空白、超過 80 字元或含 NUL | 回 400 `VALIDATION_ERROR` | FR-NU-01 |
| SC-NU-07 | 未登入或持管理者 token 查詢 | 未登入回 401；管理者 token 回 403 | FR-NU-01 |
| SC-NU-08 | 符合條件的樣品超過 50 筆 | 只回前 50 筆（排序後） | FR-NU-01 |
| SC-NU-09 | 維運人員以 `--inspect` 驗證官方 ZIP | 輸出樣品數、SHA256、覆蓋統計，不連資料庫、不寫入 | FR-NU-02 |
| SC-NU-10 | CSV 欄位缺漏、標題重複、同樣品名稱或數值衝突、單位不符 | 匯入失敗並以結束碼 1 回報（單位不符的列被略過並計數） | FR-NU-02 |
| SC-NU-11 | 匯入的樣品 ID 與其他來源的紀錄衝突 | 整批回滾，不寫入任何資料 | FR-NU-02 |
| SC-NU-12 | 會員開啟營養頁並取得結果 | 頁面顯示「每 100 公克」、資料來源連結與顯名聲明 | FR-NU-03 |

## 4.8.3 功能需求

#### FR-NU-01　營養查詢

| 屬性 | 內容 |
|---|---|
| 優先級 | P1 |
| 狀態 | 部分：程式完成；正式資料不會由 migration 或 seed 自動匯入，2026-12-15 紀錄為「尚未匯入」，正式 DB 現況待確認 |
| PRD | §6.8 |
| 介面 | API-053 `GET /nutrition`（operationId `operation_API_053`） |
| 實作 | `backend/nutrition/router.py`（`lookup`）、`backend/nutrition/rules.py`（`query_text`、`rank`、`result_rows`）、`backend/nutrition/models.py`（`FoodNutrition`）、`frontend/src/nutrition.ts`（UI-015） |
| 驗證 | `tests/test_pg_nutrition.py`、`tests/test_nutrition_schemas.py`、`tests/test_api.py`（`test_no_token`） |

**規格**
1. 系統應在 `GET /nutrition?q=<關鍵字>` 回傳符合的官方樣品，關鍵字以不分大小寫的子字串比對樣品名稱或俗名。
2. 系統應將 `q` 去除前後空白後限制為 1～80 字元且不含 NUL，不符時回 400 `VALIDATION_ERROR`；`q` 缺漏視為空字串，同樣回 400。
3. 系統應將名稱或任一俗名（俗名以 `,`、`、`、`，`、`;`、`；`、`/`、`|`、換行分隔）完全等於 `q`（不分大小寫）的樣品排在前面，其餘依名稱、再依樣品 ID 排序。
4. 系統應最多回傳 50 筆。
5. 系統應回傳 `{"items":[...],"source":<資料集網址>,"basis_g":100}`；每筆含 `id`、`name`、`aliases`、`description` 與 `nutrients`（`energy`、`protein`、`carbs`、`fat`、`sugar`、`sodium`、`fiber`）。
6. 系統應以 `null` 表示官方沒有數值的營養素，不得以 0 取代；數值 0 照實回傳 0。
7. 系統應在資料庫中沒有任何來源為官方資料集的樣品時回 503 `SERVICE_UNAVAILABLE`「尚未匯入官方營養資料」，不得回傳假資料。
8. 系統應在資料庫讀取失敗時回 503「營養資料暫時無法讀取」。
9. 系統應只查詢來源為官方資料集（`https://data.gov.tw/dataset/8543`）的樣品，不得回傳其他來源的列。
10. 系統應要求會員登入（401／403 規則同 4.1）。
11. 營養素單位固定為：`energy` kcal、`protein`／`carbs`／`fat`／`sugar`／`fiber` g、`sodium` mg；回應本文不含單位欄位，單位由前端顯示。

**驗收準則**
- Given 資料庫有樣品 A（名稱 `Z`、俗名「測試、樣品」）與樣品 B（名稱「樣品測試」）；When 查「樣品」；Then `items` 的 ID 順序為 A、B（`test_import_and_search`）。
- Given A 的 `sodium` 為 0、`protein` 未提供；When 查詢；Then `nutrients.sodium` 為 0，`nutrients.protein` 為 `null`。
- Given 查詢「找不到的測試資料」；When 呼叫；Then 回 200 且 `items` 為 `[]`。
- Given 尚未匯入官方樣品；When 查「樣品」；Then 回 503；Given `q=""`；Then 回 400。
- Given 55 筆名稱含「番茄」的樣品與一筆俗名含「番茄」的完全相符樣品；When 排序並截斷；Then 回 50 筆且完全相符者第一（`test_exact_alias_first_and_cap`）。
- Given `q` 為 `""`、`" "`、81 個字元、含 `\x00`；When 驗證；Then 皆拒絕（`test_query`）。
- Given 已匯入官方資料；When 查「雞蛋」；Then 完全相符優先、最多 50 筆、缺值為 `null`（US-NU-01）。
- Given 沒有 token；When `GET /nutrition?q=雞蛋`；Then 回 401（`test_no_token`）。

**備註**：資料庫中來源不同的樣品（`source_url` 不等於官方網址）不納入查詢（`test_import_and_search` 驗證另一來源的碰撞列不出現在結果中）。

#### FR-NU-02　食藥署 CSV 匯入

| 屬性 | 內容 |
|---|---|
| 優先級 | P1 |
| 狀態 | 完成；2,213 筆樣品試跑通過 inspect |
| PRD | §6.8 |
| 介面 | 無 HTTP 介面；命令列 `scripts/import_nutrition.py`（CLI） |
| 實作 | `scripts/import_nutrition.py`（`main`、`import_rows`）、`backend/nutrition/rules.py`（`read_data`、`parse`、`FIELDS`） |
| 驗證 | `tests/test_nutrition_schemas.py`、`tests/test_nutrition_source_report.py`、`tests/test_pg_nutrition.py` |

**規格**
1. 系統應提供命令列 `uv run python scripts/import_nutrition.py <檔案> --source-version <版本>`，檔案為官方 CSV 或「只含單一 CSV」的 ZIP；`--source-version` 為必填且為 1～34 字元、不含 NUL。
2. 系統應在 `--inspect`（或 `--dry-run`）模式只驗證並輸出報告，不連線資料庫、不寫入；報告含有效樣品數、SHA256、各類略過列統計（`rows`、`missing_key`、`other_analysis`、`unit_mismatch`、`missing_or_invalid`）與七項營養素的覆蓋數。
3. 系統應在任一營養素全檔無有效數值時印出提醒，不得補造數值。
4. 系統不得下載資料、不得以 LLM、seed 或任何推估補值；缺值保持 `null`。
5. 系統應限制檔案與 ZIP 內 CSV 各不超過 100 MiB，ZIP 必須剛好含一個 CSV；編碼先嘗試 UTF-8（含 BOM），失敗再用 cp950。
6. 系統應要求 CSV 欄位含「整合編號、樣品名稱、分析項、含量單位、每100克含量」且標題不重複，列格式不完整時拒絕整個檔案。
7. 系統應只匯入七項分析項（熱量、粗蛋白、總碳水化合物、粗脂肪、糖質總量、鈉、膳食纖維）；單位須分別為 kcal、g、g、g、g、mg、g，單位不符的列略過並計數。
8. 系統應將非數值、非有限值、負值或不小於 1e8 的數值視為缺值（`null`）並計數，數值保留到小數第 6 位。
9. 系統應在同一樣品名稱衝突、俗名或描述衝突、同一營養素出現不同數值時拒絕整個檔案。
10. 系統應在提供 `--expected-sha256` 且與檔案實際雜湊不符時中止。
11. 系統應在正式匯入時以樣品 ID 為鍵進行「同來源更新」，不刪除檔案中未出現的舊樣品，並在 `source_version` 記錄「版本標籤|SHA256」。
12. 系統應在樣品 ID 與其他來源的既有紀錄衝突時回滾整批匯入並以結束碼 1 回報。
13. 系統應在匯入失敗時以結束碼 1 結束並輸出失敗原因，不輸出資料庫帳密。

**驗收準則**
- Given 含「熱量 kcal 1.234567」「鈉 mg 0」「糖質總量 mg 12」「粗蛋白 g Tr」的測試 CSV；When 解析；Then `energy` 為 1.234567、`sodium` 為 0、`sugar` 與 `protein` 為 `null`。
- Given 同一樣品同一營養素兩個不同數值，或缺必要欄位、或數值為 NaN；When 解析；Then 皆拒絕。
- Given 4 列測試資料（熱量 kcal、粗蛋白 mg、鈉 NaN、其他分析項）；When 解析；Then `rows`=4、`unit_mismatch`=1、`missing_or_invalid`=1、`other_analysis`=1、`coverage.energy`=1、`coverage.protein`=0（`test_report`）。
- Given 標題重複的 CSV；When 解析；Then 拒絕。
- Given 含兩個 CSV 的 ZIP；When 讀取；Then 拒絕；Given cp950 編碼的 CSV 與 UTF-8 BOM 的 ZIP；Then 皆可讀取，SHA256 與原始位元組一致（`test_zip_and_cp950`）。
- Given 官方檔案；When `--inspect`；Then 輸出 2213 筆有效樣品與各營養素覆蓋數（記錄值：energy 2213、protein 2183、carbs 2213、fat 2163、sugar 1212、sodium 2162、fiber 1428；`docs/database/nutrition-sources.md`）。
- Given 匯入 `exact` 與 `partial` 兩筆後再匯入更新後的 `exact`；When 查詢；Then 該筆 `energy` 更新（同來源同 ID 更新）。
- Given 資料庫已有他來源的樣品 `collision`；When 匯入含 `collision` ID 的批次；Then 拋出 `ValueError`，批次內其他列也不寫入（`test_import_and_search`）。

**備註**：官方資料同時提供「熱量」與「修正熱量」，匯入器依原契約只取「熱量」，改用修正熱量需另行決議（`docs/database/nutrition-sources.md`）。官方檔案每三個月更新，重新匯入以同 ID 更新、不刪除舊樣品。

#### FR-NU-03　資料來源顯名

| 屬性 | 內容 |
|---|---|
| 優先級 | P1 |
| 狀態 | 完成；正式發布前授權條文待確認 |
| PRD | §6.8 |
| 介面 | API-053 `GET /nutrition`（回應欄位 `source`） |
| 實作 | `backend/nutrition/rules.py`（`SOURCE`）、`backend/nutrition/router.py`、`frontend/src/nutrition.ts`（`NUTRITION_ATTRIBUTION`、`attributionHtml`）、`frontend/src/market_rules.ts`（`safeSource`） |
| 驗證 | `tests/test_pg_nutrition.py`（斷言 `result["source"]` 與 `basis_g`）、`scripts/check_frontend.py`（`attributionHtml`、`nutritionQuery` 的前端單元檢查） |

**規格**
1. 系統應在每次成功回應中回傳 `source`（資料集網址 `https://data.gov.tw/dataset/8543`）與 `basis_g`（100）。
2. 系統應在營養頁顯示基準「每 100 公克」。
3. 系統應在營養頁以連結呈現資料來源，並只在來源為 http(s) 網址時才輸出為連結，否則顯示「來源未提供」。
4. 系統應在營養頁常駐顯示顯名聲明，內容含提供機關（衛生福利部食品藥物管理署）、年份、資料名稱與版本（食品營養成分資料庫（2025版UPDATE1））、政府資料開放授權條款說明與條款網址 `https://data.gov.tw/license`。
5. 系統應在營養頁註明：數值為每 100 公克的樣品成分、非每日飲食處方、未提供的數值不等於零。
6. 系統不得在營養頁提供個人熱量需求推估、減重或醫療建議。

**驗收準則**
- Given 已匯入的資料；When `GET /nutrition?q=樣品`；Then `data.source` 等於官方資料集網址，`data.basis_g` 為 100。
- Given 開啟營養頁；When 頁面載入；Then 看到顯名聲明與條款連結，且連結帶 `rel="noopener noreferrer"`。
- Given 結果中某營養素為 `null`；When 顯示；Then 頁面顯示「未提供」而不是 0。

**備註**：PRD 與 `docs/database/nutrition-sources.md` 寫 API「回傳 `source_url`」；實際 HTTP 回應的欄位名稱是 `source`（資料表欄位才叫 `source_url`）。本檔以程式碼為準。PRD 的證據欄指向 `docs/features/archive/recommendation/expiry-estimation.md`，該檔已移到 `docs/features/archive/recommendation/expiry-estimation.md`。授權條文全文尚未逐條核對（NFR-DATA-01）。

## 4.8.4 業務規則與資料需求

| 編號 | 規則 | 關聯需求 | 來源 |
|---|---|---|---|
| BR-NU-01 | 查詢只涵蓋 `source_url` 等於 `https://data.gov.tw/dataset/8543` 的樣品；一筆都沒有時視為「尚未匯入」回 503 | FR-NU-01 | `backend/nutrition/router.py` |
| BR-NU-02 | 數值基準固定為每 100 公克；缺值為 `null`，0 是有效值 | FR-NU-01、02 | `backend/nutrition/rules.py` |
| BR-NU-03 | 排序：名稱或俗名完全相符優先（不分大小寫），再依名稱、樣品 ID；最多 50 筆 | FR-NU-01 | `backend/nutrition/rules.py`（`rank`、`result_rows`） |
| BR-NU-04 | 官方分析項與單位對照：熱量 kcal、粗蛋白 g、總碳水化合物 g、粗脂肪 g、糖質總量 g、鈉 mg、膳食纖維 g；單位同義詞 公克→g、毫克→mg、大卡→kcal | FR-NU-02 | `backend/nutrition/rules.py`（`FIELDS`） |
| BR-NU-05 | 匯入同來源同 ID 更新、不刪舊；ID 與他來源衝突則整批回滾 | FR-NU-02 | `scripts/import_nutrition.py`（`import_rows`） |
| BR-NU-06 | `source_version` 儲存為「版本標籤|SHA256」；SHA256 只識別檔案，不證明官方真偽 | FR-NU-02 | `scripts/import_nutrition.py` |
| BR-NU-07 | 營養資料不得由 migration、seed、LLM 或估算產生 | FR-NU-02 | `database/seed.sql`、`scripts/seed.py` 不含 `food_nutrition`；`docs/operations/setup-local.md` |
| BR-NU-08 | 原始 CSV／ZIP 不提交到 Git（約 66 MB 且屬第三方資料）；資料庫只存匯入後的值 | FR-NU-02 | `docs/database/nutrition-sources.md` |

**資料表**：`food_nutrition`（定義於 Alembic 基線 `0001`，內容為 `database/001_schema.sql`；`0002` ～ `0013` 沒有修改此表）。

| 欄位 | 型別與限制 |
|---|---|
| `id` | VARCHAR(100) 主鍵（官方「整合編號」） |
| `name`、`aliases`、`description` | VARCHAR(200)、TEXT、TEXT，皆非空（`aliases`、`description` 可為空字串） |
| `energy`、`protein`、`carbs`、`fat`、`sugar`、`sodium`、`fiber` | NUMERIC(14,6)，可為 NULL，`CHECK >= 0` |
| `source_url`、`source_version` | VARCHAR(1000)、VARCHAR(100)，非空 |
| `imported_at` | TIMESTAMPTZ，預設現在 |
| 索引 | `ix_nutrition_name`（`name`） |

讀寫：`GET /nutrition` 只讀；`scripts/import_nutrition.py` 寫入（`INSERT ... ON CONFLICT (id) DO UPDATE ... WHERE source_url = <官方網址>`）。

## 4.8.5 介面需求

**使用者介面**：UI-015（`#15`，頁籤標題「健康專區」，頁面標題「食材營養資訊查詢」），實作於 `frontend/src/nutrition.ts`。含查詢表單（`q` 最多 80 字元）、結果卡片（名稱、樣品 ID、俗名、描述、七項營養素與單位）、讀取中與錯誤狀態、基準與來源連結、顯名聲明及免責提示。查詢結果以網址 `#15/<編碼後的關鍵字>` 表示。

**軟體介面**

| API | 方法與路徑 | operationId | 成功 | 已實作的錯誤 |
|---|---|---|---|---|
| API-053 | `GET /nutrition?q=` | `operation_API_053` | 200 | 400 `VALIDATION_ERROR`、401 `UNAUTHORIZED`、403 `FORBIDDEN`、503 `SERVICE_UNAVAILABLE` |

回應資料形狀：`{"items":[{"id","name","aliases","description","nutrients":{"energy","protein","carbs","fat","sugar","sodium","fiber"}}],"source","basis_g"}`。

**外部服務與資料來源**

| 來源 | 內容 | 使用方式 |
|---|---|---|
| 食藥署食品營養成分資料集（資料集頁 https://data.gov.tw/dataset/8543；CSV 下載 https://data.fda.gov.tw/data/opendata/export/20/csv） | ZIP 內含單一 UTF-8（含 BOM）CSV，約 3.1 MB、解壓約 66.5 MB；230,152 列、2,213 筆樣品；官方每 3 個月更新 | 維運人員手動下載後以 CLI 匯入；系統不自動下載，執行時不對外連線 |

操作流程（下載、`--inspect`、備份、匯入、核對）見 `docs/operations/external-services.md` C 節與 `docs/database/nutrition-sources.md`。

## 4.8.6 模組非功能需求與限制

| 編號 | 需求 | 對應 PRD NFR | 現況與依據 |
|---|---|---|---|
| NFR-NU-01 | 第三方資料在公開上線前確認授權並顯名 | NFR-DATA-01 | 部分；授權為「政府資料開放授權條款－第1版」，須顯名；條文全文尚未逐條核對 |
| NFR-NU-02 | 查詢不依賴任何外部服務 | NFR-AVL-01 | 完成；只讀本地資料庫 |
| NFR-NU-03 | 營養資料不可用時，其他功能不受影響 | NFR-AVL-01 | 完成；只影響本端點（503） |
| NFR-NU-04 | 不提供醫療、營養處方或減重保證 | PRD §3.2 | 完成；頁面免責文字與 `docs/guides/user-guide.md` |
| NFR-NU-05 | 查詢回應時間目標 | NFR-PERF-01 | 來源未載明（TBD）；PRD 只定義推薦的 P95 |
| NFR-NU-06 | 匯入檔案大小與格式限制（100 MiB、單一 CSV） | — | 完成；`backend/nutrition/rules.py` |

## 4.8.7 已知限制與未完成項目

| 項目 | 說明 | 依據 |
|---|---|---|
| 正式資料尚未確認已匯入 | 2026-12-15 的紀錄為「尚未匯入」；migration 與 seed 都不會自動匯入，需維運人員手動執行 | PRD FR-NU-01、Q7；`docs/database/nutrition-sources.md` |
| 授權條文待確認 | 顯名格式已實作；授權條款全文未逐條核對，正式發布前須由組長再確認 | `docs/database/nutrition-sources.md`；K08 |
| 實機驗收 | 營養正式匯入屬 G08，待授權與驗收 | `docs/operations/release-gates.md` G08 |
| 熱量欄位 | 只取「熱量」，不取「修正熱量」 | `docs/database/nutrition-sources.md` |
| 舊樣品不刪除 | 官方刪除的樣品會留在資料庫 | 同上 |
| 糖與膳食纖維覆蓋較低 | 官方只分析 1212、1428 筆，頁面顯示「未提供」 | 同上 |
| 查詢比對方式 | 子字串比對，沒有同義詞、拼音或模糊比對；來源未載明是否規劃 | `backend/nutrition/router.py` |
| 回應欄位名稱與 PRD 敘述不同 | 回應用 `source`，PRD 寫 `source_url` | 本檔 FR-NU-03 備註 |

## 4.8.8 來源對照

| PRD 章節／其他來源 | 本檔位置 |
|---|---|
| PRD §6.8 FR-NU-01 | 4.8.3 FR-NU-01 |
| PRD §6.8 FR-NU-02 | 4.8.3 FR-NU-02 |
| PRD §6.8 FR-NU-03 | 4.8.3 FR-NU-03 |
| PRD §5.2 US-NU-01 | FR-NU-01 驗收準則；SC-NU-01 ～ 04 |
| PRD §3.2 非目標（醫療、營養處方） | 4.8.1、NFR-NU-04 |
| PRD §7 NFR-DATA-01、NFR-AVL-01、NFR-PERF-01 | 4.8.6 |
| PRD §11 Q7（正式 DB 是否已匯入） | 4.8.7 |
| PRD 附錄 B（FR-NU-01 ～ 03 列） | 各 FR「驗證」欄 |
| `docs/database/nutrition-sources.md` | 4.8.3 FR-NU-02、4.8.4、4.8.5、4.8.7 |
| `docs/operations/external-services.md` C 節 | 4.8.5 |
| `docs/FreshChef_API_V1.3.5.yaml`（API-053） | 4.8.5 軟體介面 |
| `docs/database/erd-and-dictionary.md`、`database/001_schema.sql` | 4.8.4 資料表 |
