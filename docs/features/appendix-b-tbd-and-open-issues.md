# 附錄 B　待決事項與開放問題

> 本附錄收集三類項目：PRD 已列的開放問題、撰寫 SRS 時發現的「PRD 與程式或文件不一致」、以及需求中標示 TBD 的目標值。需求本身維持 PRD 的優先級與狀態；差異記在各需求的「備註」。

## B.1 PRD 的開放問題

PRD §11 的 Q1～Q12 是決策清單，這裡不重複內容，只列與 SRS 直接相關者：

| 編號 | 與 SRS 的關係 |
|---|---|
| Q1 | 本 SRS 與 PRD 的負責人尚未指定，文件狀態因此維持 Draft |
| Q3、Q4 | 每日額度與 P95 目標若確定，需回填 FR-M2-08、NFR-PERF-01、NFR-PERF-02 |
| Q5 | 影響 FR-M6-10（舊端點 `POST /meal-plans`）的長期處置 |
| Q8 | 食材數量欄位成為正式欄位後，FR-M3-09 與 FR-M6-03 的規格需改寫 |
| Q9 | 影響 FR-M1-04（忘記密碼）的 SMTP 未設定行為 |
| Q10 | 影響 FR-AD-06（展示報價端點的安全宣告） |
| Q11 | 影響 NFR-DATA-01、OR-LEG-04 |

## B.2 撰寫 SRS 時發現的 PRD 與實作差異

下列差異已寫入對應需求的「備註」。PRD 本文尚未修正，修正前以程式與測試為準。建議由 PRD 負責人逐項決定「改 PRD」或「改程式」。

### 資料與數字

| 需求 | 差異 | 建議 |
|---|---|---|
| FR-M2-03 | PRD 寫詞表 645 標準名加 55 別名；`backend/m2/data/w2_recognition_categories.json` 實際為 710 名稱加 83 別名（645／55 是封存筆記較早版本的數字） | 改 PRD |
| FR-M4-08 | 食譜庫筆數取決於是否執行匯入腳本；repo 內自編庫 1,585 道、官方來源檔 1,723 道，PRD 寫預設匯入 1,011 道 | 改 PRD 為「依匯入結果」 |
| FR-M3-07 | PRD 寫「購買日起算第 14 天」；實作與測試是購買日加 N 天 | 改 PRD |
| FR-M3-07 | 舊筆記的保存預設天數與現行 `backend/data/storage_rules.json` 不同（例：高麗菜 7 天對 5 天） | 以 JSON 為準 |
| FR-NU-03 | PRD 與 `nutrition-sources.md` 寫 API 回傳 `source_url`；實際回應欄位是 `source`，`source_url` 只是資料表欄位 | 改文件 |

### 行為

| 需求 | 差異 | 建議 |
|---|---|---|
| FR-M3-01 | PRD 說保存方式可「未設定」；`POST`、`PATCH /ingredients` 實際不接受 null 或 unknown，只有 M2 照片入庫與內部新增會產生 | 改 PRD 或放寬 API |
| FR-M7-01 | PRD 說採買項目 CRUD 會合併同名同單位；實際 `POST /shopping/items` 不合併，合併只發生在 `from-recipe`、`repurchase` 與 M6 的 `merge_pending` | 改 PRD |
| FR-M7-03 | PRD 與契約說 `GET /shopping/prices` 算整包數與費用；實際只回報價列，試算在前端 `quoteMath` 與後端 `select_quotes` | 改 PRD |
| FR-M7-04 | 賣場名稱：展示報價用「全聯、家樂福、愛買、大全聯、好市多」，即時查價回「全聯福利中心、聖德科斯、萬家福、好市多、愛買」；另有每 IP 每分鐘 100 次與好市多並行 2 個的限制，PRD 未提 | 補 PRD |
| FR-M6-04 | PRD 寫「按整包計」；AMIS 批發價實際按重量估價，只取「104 台北二」且交易日須在 3 日內 | 補 PRD |
| FR-M6-05 | PRD 寫「排除原七道」；程式只硬排除其餘六天與被換掉的一道，先前換掉的只降低順位 | 改 PRD |
| FR-M6-06 | PRD 未寫確認時的 422 `PLAN_CHANGED` 與重送確認回同一 id 的冪等行為 | 補 PRD（已補入 SRS） |
| FR-M6-09 | PRD 寫「AI 調整候選順序」；實際只排已選定七道的日序 | 改 PRD |
| FR-M6-10 | PRD 寫「固定候選」；舊端點實際會加入至多 5 道目錄食譜且七天可重複 | 改 PRD |
| FR-M4-06 | PRD 寫「素食五類」；程式的素食類代號有 7 個 | 改 PRD |
| FR-M4-10 | PRD 寫「家中任何人」有限制就不查外部食譜；實際以本次請求適用的成員（`member_ids`）為準 | 改 PRD |
| FR-M4-12 | `docs/api_extensions.md` 一處寫少油少鹽「在資料庫推薦中不影響結果」，與同檔另一節及程式相反（程式會過濾） | 改文件 |
| FR-M1-03 | 管理者登入也有限流，超限回 403 `FORBIDDEN`（不是 429）；PRD 只提會員登入與忘記密碼 | 補 PRD |
| FR-M1-12 | `PATCH /notifications/{id}` 也能把 `read` 設回 `false` | 補 PRD |
| FR-M2-02 | 「同意才外送」只在前端必勾，後端不驗證（已在 FR-M4 的資料外送限制中記錄）；未設定金鑰時先回 503，之後才檢查同意，所以 US-M2-02 的 400 只在供應商已設定時成立 | 決定是否在後端驗證 |

### 文件與證據欄

| 位置 | 差異 | 建議 |
|---|---|---|
| FR-M1-10、FR-AD-05 | 證據欄指向 `admin_router.py`，該檔只有食材分類；廚具路由在 `backend/household/kitchenware.py` | 改 PRD 證據欄 |
| FR-M4-03 | 證據欄把 `allergens.py` 列兩次；衝突判斷實際在 `backend/recipes/domain/rules.py` | 改 PRD 證據欄 |
| FR-M5-03 | 證據欄只列 `application/preferences.py`（只讀評價）；規則在 `domain/taste.py` 與 `application/candidates.py` | 改 PRD 證據欄 |
| `docs/W2_M2_API.yaml` | 標 `x-implementation-status: planned`、`待開發`，但程式已實作；API-039、API-059、API-060 的實作狀態標示也已過時 | 更新契約註記 |
| `docs/operations/known-issues.md` K10 | 「週映射不保留」已過時：現在有 `week_start` 與 `GET /meal-plans/week/{start}` | 更新 K10 |
| `docs/database/erd-and-dictionary.md` | `ingredients` 欄位表缺 `batch_source`、`review_pending`、`shelf_life` | 更新資料字典 |
| `docs/api_extensions.md` | 健康檢查、運行狀態端點（`include_in_schema=False`）、`scope=recognition` 與 `estimate-expiry` 的擴充欄位未登記 | 補登記 |
| FR-M1-06 | PRD 附錄 B 說 `tests/test_api.py` 涵蓋頭像；該檔只測未登入回 401 | 改 PRD 或補測試 |

## B.3 缺少自動化測試的需求行為

下列行為只由程式碼保證，沒有專屬自動化測試。補測試前，狀態「完成」只代表程式存在。

| 需求 | 缺少測試的行為 |
|---|---|
| FR-M1-03 | 登入與忘記密碼限流、管理者限流 |
| FR-M1-06 | 頭像上傳、重新編碼、大小上限 |
| FR-M2-07 | 主站 `m2_acl` 層的逾時（504）、額度（429）、憑證（503）映射 |
| FR-M3-06、FR-M3-08 | 食材品種字典搜尋、`batch_source` 值、`scope=recognition`（只有 mock 腳本 `tests/w2_m2_smoke.py`） |
| FR-M4-08 | `limit`／`offset` 分頁 |
| FR-M6-01、FR-M6-06 | `week_start` 非週一回 400、草稿 30 分鐘過期、`PRICE_PENDING` 503 |
| FR-M6-03 | 備註庫存「庫存：6顆」的文字解析 |
| FR-M7-04 | `Cache-Control: no-store` 斷言 |
| FR-M7-07 | `import_verified_prices.py` 的資料庫寫入路徑 |
| FR-AD-02～AD-05 | 停用廚具不再被推薦、管理者操作稽核 |

## B.4 目標值為 TBD 的需求

| 需求 | 待定內容 | 決策者（PRD） |
|---|---|---|
| NFR-PERF-01 | 今日推薦 P95 回應時間 | 整合負責人 |
| NFR-PERF-02 | 即時比價快取 TTL（現況 15 分鐘） | 整合負責人 |
| NFR-AVL-03 | 正式環境可用率 | 組長 |
| NFR-COST-02 | 每月外部 API 成本上限 | 組長 |
| PRD §8 | 成功指標 M-01～M-09 的目標值與埋點 | PM、組長 |
