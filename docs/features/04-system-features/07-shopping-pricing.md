# 4.7 M7 採買與比價

> 文件控制：模組 M7 採買與比價｜PRD 章節 §5.2（US-M7-01～03）、§6.7（FR-M7-01～07）、§7（NFR）｜主要來源 [`../archive/shopping-pricing/store-integration.md`](../archive/shopping-pricing/store-integration.md)（原始筆記，以 FreshChef main 62100eda 為基準）、`docs/product/PRD.md`、`docs/api_extensions.md`、`docs/FreshChef_API_V1.3.5.yaml`、`docs/database/erd-and-dictionary.md`、`docs/operations/external-services.md` §D、現行程式（`backend/shopping/`、`backend/pricing/`、`scripts/import_verified_prices.py`、`frontend/src/`）｜程式與測試核對基準：分支 `docs/srs-features`，2026-12-25。

## 4.7.1 說明與優先級

M7 讓會員維護採買清單、對清單品項查五家賣場線上價格、買完後一次入庫。M7 不處理下單、付款、配送（PRD 範圍外：repo 沒有任何下單或金流端點），也不保證報價即時、正確或有庫存（「暫無報價」不代表門市缺貨，賣場限定型錄不代表即時庫存）。

M7 內有兩條互相獨立的報價路徑，不得混合排名：

| 路徑 | 資料來源 | 儲存 | 對應需求 |
|---|---|---|---|
| 展示／verified 報價 | DB 表 `price_comparisons`（`source_type` = `demo` 或 `verified`） | 持久 | FR-M7-03、FR-M7-07 |
| 即時查價 | 五家賣場公開網頁，每次查詢即時抓取 | 僅行程內 15 分鐘快取，不寫 DB | FR-M7-04 |

優先級與狀態（與 PRD §6.7 逐字一致）：

| ID | 優先級 | 狀態 | 摘要 |
|---|---|---|---|
| FR-M7-01 | P0 | 完成 | 採買項目 CRUD、合併規則 |
| FR-M7-02 | P0 | 完成 | 從食譜缺料加入採買 |
| FR-M7-03 | P0 | 完成；seed 為合成報價 | 展示／verified 報價比價 |
| FR-M7-04 | P1 | 部分 | 五家賣場即時查價 |
| FR-M7-05 | P0 | 完成 | 買完入庫 |
| FR-M7-06 | P2 | 完成 | 再次採買 |
| FR-M7-07 | P2 | 部分 | verified 報價 CLI 匯入 |

邊界：管理者維護 demo 報價（API-062／063，FR-AD-06）屬後台模組，本章只在 4.7.4、4.7.5 說明其對 `price_comparisons` 的影響。M6 估價使用 `backend/pricing/domain/quotes.py` 的 `select_quotes` 與 AMIS 行情快取（FR-M6-04），不屬本章需求。

## 4.7.2 使用情境與刺激／回應

| 編號 | 刺激 | 預期回應 | 關聯需求 |
|---|---|---|---|
| SC-M7-01 | 會員在食譜頁（#10）勾選缺料並確認加入 | 缺料依確認量加入採買清單；已有庫存的項目預設不勾選，仍可手動勾選；導向 #12 | FR-M7-02 |
| SC-M7-02 | 清單已有「雞蛋 6 顆」未買，再加入「雞蛋 10 顆」（從食譜或再次採買） | 合併為一筆，數量 10，重送仍為 10 | FR-M7-01、02、06 |
| SC-M7-03 | 會員手動新增、編輯、勾選、刪除採買項目 | 清單更新；勾選只代表「已買」，冰箱庫存不變；刪除前跳出確認對話框 | FR-M7-01 |
| SC-M7-04 | 會員送出數量 0、1.2345（超過三位小數）、字串 "3"、null 或超過 999999 | 回 400，清單不變 | FR-M7-01 |
| SC-M7-05 | 會員操作他人採買項目 ID（PATCH／DELETE／live-prices／restock） | 回 404 `NOT_FOUND`，不洩漏存在與否 | FR-M7-01、04、05 |
| SC-M7-06 | 食譜缺料請求含不在該食譜缺料清單的項目 | 整批回 400，清單不變 | FR-M7-02 |
| SC-M7-07 | 會員在 #14 輸入需求 11 顆；報價為每包 10 顆、65 元 | 整包數 2、費用 130 元 | FR-M7-03 |
| SC-M7-08 | 會員的需求單位（如「盒」）在報價中沒有相同單位 | 顯示「沒有相同單位的報價，請人工選擇單位與數量；系統不換算」；不列任何估價 | FR-M7-03 |
| SC-M7-09 | 報價 `availability` 為 `out_of_stock` 或幣別非 TWD | 不列入估價排名，另行標示 | FR-M7-03 |
| SC-M7-10 | 呼叫 `GET /shopping/prices?store=不存在` 或 keyword 超過 80 字 | 回 400 | FR-M7-03 |
| SC-M7-11 | 在 #12 按品項「比價」 | 開啟 #13/{id}，以該品項名稱查五家賣場；返回後保留清單篩選與未儲存的表單草稿 | FR-M7-04 |
| SC-M7-12 | 查價時某賣場無可解析商品 | 該賣場保留連結，顯示「暫無此商品」與「暫無報價」 | FR-M7-04 |
| SC-M7-13 | 查價時商品有標示價但停售或缺貨 | 顯示「標示價 NT$ …」，不列入價格（`price` 為 null）與小計 | FR-M7-04 |
| SC-M7-14 | 某賣場逾時、被封鎖、改版或網路錯誤 | 該賣場以空商品清單呈現，其餘賣場結果照常回傳；整體仍回 200 | FR-M7-04 |
| SC-M7-15 | 同一關鍵字 15 分鐘內再次查詢 | 直接回伺服器端快取，`observed_at` 仍為當初抓取時間，不計入限流 | FR-M7-04 |
| SC-M7-16 | 同一會員 1 分鐘內觸發超過 20 次真正的抓取 | 回 429 `RATE_LIMITED`；快取命中的查詢不受影響 | FR-M7-04 |
| SC-M7-17 | 好市多瀏覽器名額被占滿超過 8 秒 | 略過瀏覽器抓取，好市多瀏覽器結果為空（關鍵字與型錄相符時仍附賣場限定蛋品型錄） | FR-M7-04 |
| SC-M7-18 | 後端環境未安裝 Playwright | 好市多退回靜態 HTML 抓取，不中斷其他賣場 | FR-M7-04 |
| SC-M7-19 | 勾選 3 筆已買後按「買完入庫」並確認 | 3 筆各建立一批庫存（`batch_source=shopping_restock`），並移出採買清單；回 201 | FR-M7-05 |
| SC-M7-20 | 入庫請求中任一項未勾選、名稱已被改、已不存在 | 整批回滾，庫存與清單皆不變（400 或 404） | FR-M7-05 |
| SC-M7-21 | 入庫時勾選「同時移除未買項目」 | 只刪除明確列在 `remove_pending` 的未買項目；預設保留未買項目 | FR-M7-05 |
| SC-M7-22 | 入庫後按「再次採買」 | 該項目以待買狀態併回清單（同名同單位取較大值） | FR-M7-06 |
| SC-M7-23 | 維運者以 CSV 預檢 verified 報價 | 格式通過時印出筆數與 SHA256，不連線 DB；格式錯誤回非零結束碼 | FR-M7-07 |
| SC-M7-24 | 維運者匯入觀測時間早於 DB 內同鍵紀錄的列 | 整批交易回滾，不覆蓋 | FR-M7-07 |

## 4.7.3 功能需求

#### FR-M7-01　採買項目 CRUD 與合併規則

| 屬性 | 內容 |
|---|---|
| 優先級 | P0 |
| 狀態 | 完成 |
| PRD | §6.7；US-M7-01 |
| 介面 | API-030～033 `GET／POST /shopping/items`、`PATCH／DELETE /shopping/items/{id}`（UI-012，#12） |
| 實作 | `backend/shopping/router.py`（`list_items`、`create_item`、`patch_item`、`delete_item`、`merge_pending`）、`backend/shopping/rules.py`、`backend/shopping/schemas.py`、`backend/shopping/models.py`、`frontend/src/shopping.ts` |
| 驗證 | `tests/test_pg_shopping.py`、`tests/test_shopping_schemas.py`、`tests/test_api.py`、`e2e/m7採買與比價_browser.py` |

**規格**
1. 系統應只回傳目前登入會員的採買項目，依 `id` 遞增排序，並同時包含已買與待買。
2. 系統應在新增採買項目時要求 `name`（1～80 字元，去除前後空白）、`quantity`（大於 0、不超過 999999、最多三位小數的數值）與 `unit`（1～30 字元），`checked` 預設為 `false`；成功回 201。
3. 系統不得接受 `quantity` 為字串、布林、null、NaN、Infinity 或超過三位小數，也不得自動四捨五入；違反時回 400。
4. 系統不得接受名稱含 NUL 字元、未定義的額外欄位，或 `checked` 非布林值。
5. 系統應在修改採買項目（PATCH）時只更新請求中出現的欄位；空物件或任一欄位為 null 時回 400。
6. 系統應在修改或刪除不存在、或屬於其他會員的採買項目時回 404 `NOT_FOUND`。
7. 系統應在刪除採買項目時回成功訊息，並只刪除該筆。
8. 系統不得因勾選（`checked`）、取消勾選或刪除而改變任何庫存資料。
9. 系統應在「從食譜加入」與「再次採買」寫入待買項目時，將同名（以同義名稱 `canonical` 比對）同單位的待買項目合併為一筆，數量取較大值而非相加，且不更動已買項目；重送相同內容不得使數量增加。
10. 系統應在前端刪除採買項目前顯示確認對話框，並顯示「冰箱庫存不受影響」。

**驗收準則**
- Given 清單已有「雞蛋 6 顆」未買；When 再加入「雞蛋 10 顆」（從食譜缺料）；Then 該筆數量為 10，清單筆數不增加；When 重送相同請求；Then 回傳內容不變（`tests/test_pg_shopping.py`）。
- Given 會員 u 有「雞蛋 3 顆」「雞蛋 4 顆」兩筆待買、「雞蛋 9 顆」已買、「雞蛋 3 盒」待買；When 從食譜加入「雞蛋 6 顆」；Then 數量較大的待買筆被提高為 6、較小筆維持 2（先前 PATCH 為 2）、已買筆維持 9、「盒」筆維持 3（同上測試）。
- Given 會員 v 呼叫 u 的項目 `PATCH` 或 `DELETE`；Then 回 404。
- Given `PATCH {}`；Then 回 400；Given `POST` 的 `quantity=1.0001`；Then 回 400。
- Given 取得 `/ingredients` 快照；When 新增、PATCH 勾選、DELETE 採買項目；Then `/ingredients` 與快照相同。
- Given `quantity` 為 0、-1、true、"3"、null、NaN、Inf、1.2345、1000000 任一值；Then 驗證失敗；Given 0.001 或 999999；Then 通過（`tests/test_shopping_schemas.py`）。
- Given 未帶 Bearer token；When 呼叫上述四支端點；Then 回 401（`tests/test_api.py` 的端點授權清單）。

**備註**
- 與 PRD 的差異：PRD 敘述「採買項目 CRUD；未買同名同單位合併取較大值」。實際上 `POST /shopping/items` 不合併，每次建立獨立一筆（`tests/test_pg_shopping.py` 建立兩筆同名同單位待買項目，得到不同 `id`）；合併只發生在 `POST /shopping/from-recipe`、`POST /shopping/repurchase`（以及 M6 的 `merge_pending` 呼叫）。本檔規格第 9 點依程式行為界定範圍；PRD 文字保留不改。
- 合併時新建的列以 `canonical(name)`（同義名稱的標準名）作為 `name` 寫入，可能與使用者輸入的字面不同；來源未載明此設計的產品理由。
- `backend/shopping/rules.py` 的 `confirmed_quantities` 只被測試引用，現行路由使用 `merge_pending`。

#### FR-M7-02　從食譜缺料加入採買

| 屬性 | 內容 |
|---|---|
| 優先級 | P0 |
| 狀態 | 完成 |
| PRD | §6.7；US-M7-01 |
| 介面 | API-040 `POST /shopping/from-recipe`（UI #10 食譜詳情的「確認缺料轉採買」表單、#12） |
| 實作 | `backend/shopping/router.py`（`from_recipe`、`merge_pending`）、`backend/shopping/schemas.py`（`ShoppingFromRecipe`、`ConfirmedItems`）、`frontend/src/recipes.ts`（`#recipe-shopping`） |
| 驗證 | `tests/test_pg_shopping.py`、`tests/test_shopping_schemas.py`、`e2e/m7採買與比價_browser.py` |

**規格**
1. 系統應接受 `recipe_id` 與 1～100 筆 `items`（每筆 `name`、`quantity`、`unit`，`checked` 必須為 `false`）。
2. 系統應只接受屬於該食譜、已保存的缺料名稱與單位組合；數量由使用者確認，不由系統覆寫。
3. 系統應在請求中任一項不在該食譜缺料清單時整批回 400，清單維持原狀。
4. 系統應在食譜不存在或不屬於本人時回 404 `NOT_FOUND`。
5. 系統應以 FR-M7-01 第 9 點的規則合併後，回傳完整採買清單（200）。
6. 前端應將已有庫存的缺料預設為不勾選，但允許使用者手動勾選。

**驗收準則**
- Given 本人食譜缺「雞蛋 6 顆」、有「番茄」；When 請求同時含番茄；Then 回 400，清單與請求前相同。
- Given 他人食譜 ID；When 請求；Then 回 404。
- Given 請求 `items=[]`、101 筆、或任一筆 `checked=true`；Then 驗證失敗（`ShoppingFromRecipe`，`tests/test_shopping_schemas.py`）。
- Given 食譜頁有已有庫存的缺料；When 載入表單；Then 該缺料核取方塊未勾選；加入後再回食譜頁，已加入的缺料仍為未勾選（`e2e/m7採買與比價_browser.py`）。
- Given 加入成功；Then 儀表板 `shopping_pending_count` 等於待買筆數（`tests/test_pg_shopping.py`）。

**備註**
- 原契約描述「數量非庫存差額」：加入的數量是使用者確認量，不是缺口計算。

#### FR-M7-03　展示／verified 報價比價

| 屬性 | 內容 |
|---|---|
| 優先級 | P0 |
| 狀態 | 完成；seed 為合成報價 |
| PRD | §6.7；§7 NFR-DATA-01 |
| 介面 | API-041 `GET /shopping/prices`（公開，無需登入；UI-014，#14 商品報價明細） |
| 實作 | `backend/pricing/interface/router.py`（`public_prices`）、`backend/pricing/domain/quotes.py`（`filter_values`、`select_quotes`）、`backend/pricing/infrastructure/repository.py`（`get_offers`）、`backend/pricing/infrastructure/models.py`、`frontend/src/market_rules.ts`（`quoteMath`、`quotesFor`）、`frontend/src/market.ts`（`product`） |
| 驗證 | `tests/test_pg_prices.py`、`tests/test_pg_shopping.py`、`tests/test_shopping_schemas.py`、`tests/test_price_admin_schemas.py`、`tests/test_api.py` |

**規格**
1. 系統應提供不需登入的 `GET /shopping/prices`，可選查詢參數 `keyword`（1～80 字元，不含 NUL）與 `store`（五個合法賣場名之一或空字串）。
2. 系統應在 `keyword` 為空白、超過 80 字元、含 NUL，或 `store` 不在合法清單時回 400。
3. 系統應以不分大小寫的子字串比對 `product_name` 篩選，並依 `source_type`、`store`、`product_name`、`unit`、`package_quantity` 排序回傳。
4. 系統應回傳每筆報價的十個欄位：`store`、`product_name`、`price`、`currency`、`package_quantity`、`unit`、`source_type`、`source_url`、`observed_at`、`availability`。
5. 系統應使 `demo` 報價的 `source_url` 與 `observed_at` 為 NULL，並使 `verified` 報價的兩者皆必填。
6. 系統應只比較商品名稱與單位完全相同的報價，不得進行單位換算；需求單位在報價中無相同單位時不得產生估價。
7. 系統應以「整包數 = ceil(需求量 ÷ 每包量)」與「費用 = 整包數 × 包價」計算估價，並依費用、每單位價格、賣場名稱遞增排序。
8. 系統不得將 `out_of_stock` 或非 TWD 的報價列入估價排名。
9. 系統不得將 `demo` 與 `verified` 報價混合排名；前端應分兩組各自排序，並標示「合成展示估價（非真實售價）」與「有來源觀測報價」。
10. 系統在資料庫暫時無法連線時應回 503 `SERVICE_UNAVAILABLE`。

**驗收準則**
- Given 報價「雞蛋 65 元／10 顆」、需求 11 顆；When 計算；Then 整包數 2、總額 130（`tests/test_shopping_schemas.py::test_quote_pack_ceiling`）。
- Given 報價 0.01 元／0.1 顆、需求 0.3 顆；Then 整包數 3，不因浮點誤差變成 4。
- Given 報價含 verified、單位「包」、缺貨、他種商品；When 以 `source_type=demo` 估「雞蛋 11 顆」；Then 只回兩筆 demo 並依總額排序為 16、165；以 `source_type=verified` 回 1 筆；以單位「盒」回空（同上測試）。
- Given `GET /shopping/prices?keyword=雞蛋&store=全聯`；Then 每筆 `store=全聯` 且 `product_name` 含「雞蛋」，且至少一筆 `source_type=demo`、`source_url=null`、`observed_at=null`（`tests/test_pg_shopping.py`）。
- Given `?store=不存在` 或 `?keyword=`；Then 回 400（`tests/test_pg_shopping.py`、`tests/test_api.py`）。
- Given OpenAPI 文件；Then `/shopping/prices` 的 `get` 無 security 要求（`tests/test_api.py`）。
- Given 一筆 verified 報價存在；Then 公開端點能讀到（`tests/test_pg_prices.py`）。

**備註**
- 與 PRD／API 契約的差異：PRD 與 `docs/FreshChef_API_V1.3.5.yaml` 將「整包數、費用」描述為 `GET /shopping/prices` 的行為；實作上該端點只回傳原始報價列，整包試算由前端 `quoteMath`（以 BigInt 計算）與後端純函式 `select_quotes`（供 M6 重用）完成。
- 本端點接受的賣場名單為 `全聯、家樂福、愛買、大全聯、好市多`（`STORES`），與 FR-M7-04 即時查價的賣場名單不同；兩者互不重疊使用。
- 契約原文註明「正式價格來源待確認」；目前 seed 約 80 列（`database/seed.sql`）皆為合成展示價，見 FR-M7-07 與 K08。

#### FR-M7-04　五家賣場即時查價

| 屬性 | 內容 |
|---|---|
| 優先級 | P1 |
| 狀態 | 部分：爬取仍在請求路徑同步執行，好市多啟動 Chromium、共用 10 執行緒池；已有 15 分鐘結果快取、每會員每分鐘 20 次真抓取上限、瀏覽器名額 8 秒逾時；只解析首頁不翻頁 |
| PRD | §6.7；US-M7-02；§7 NFR-PERF-02、NFR-COST-01；§9 R-02、R-03 |
| 介面 | 擴充 `GET /shopping/live-prices?keyword=`（operationId `m7_price_search`）、`GET /shopping/items/{id}/live-prices`（operationId `m7_live_prices`）（UI-013，#13、#13/{id}） |
| 實作 | `backend/shopping/actions.py`（`search_prices`、`live_prices`、`limited_compare`）、`backend/pricing/infrastructure/live_markets.py`（`compare`、`compare_cached`、`fetch`、`parse`、`matches_product`、`costco_cards`）、`backend/kernel/ratelimit.py`、`frontend/src/market.ts`（`show`） |
| 驗證 | `tests/test_shopping_live.py`、`tests/test_live_price_guard.py`、`tests/test_pg_m7採買與比價.py`、`e2e/m7採買與比價_browser.py` |

**規格**
1. 系統應要求會員登入，並提供以關鍵字（1～80 字元，去除前後空白）與以本人採買項目 ID 兩種查價入口；項目不存在或屬於他人時回 404。
2. 系統應對全聯福利中心、聖德科斯、萬家福、好市多、愛買五家賣場各回傳一列，依序固定為該順序；每列含 `store`、`website`（來源搜尋或分類連結）、`products`、`offer`（可為 null）。
3. 系統應在可解析時為每項商品列出 `product_title`、`price`、`listed_price`（原頁標示價）、`in_stock`、`url`（來源連結）、`unit` 與 `per_100g`（可算時），並在回應頂層回傳 `selected`、`basis`、`observed_at`；項目入口另回傳 `keyword`。
4. 系統應在賣場無可辨識商品時回空的 `products`，由前端顯示「暫無此商品」與「暫無報價」並保留賣場連結。
5. 系統應在商品停售或缺貨時使 `price` 為 null、保留 `listed_price`，且不列入 `offer` 與小計。
6. 系統應使商品連結只允許 https 且與該賣場搜尋頁同網域，否則改連回該賣場搜尋頁。
7. 系統應使任一賣場的錯誤或逾時只影響該賣場（回空商品），其餘賣場正常回傳；全部賣場合計等待上限為 20 秒。
8. 系統應在所有有價商品皆可換算每 100 公克價格時以 `每 100g` 為 `basis` 並以每 100 公克價選出 `selected`，否則以 `依包裝` 與標價選出；沒有任何有價商品時 `selected` 為 null。
9. 系統應對查詢回應加上 `Cache-Control: no-store`，並在伺服器端以正規化後的關鍵字（NFKC、不分大小寫、移除所有空白）為鍵快取結果 15 分鐘；快取命中時 `observed_at` 維持當初抓取時間。
10. 系統應使快取最多保存 200 個關鍵字，超過時淘汰最舊者，且回傳給呼叫端的是快取內容的獨立複本。
11. 系統應對每位會員限制每分鐘最多 20 次真正的抓取（快取未命中），超過回 429 `RATE_LIMITED`；快取命中不計次、被拒絕的抓取不得執行。
12. 系統應使好市多以 Playwright 載入官網搜尋結果，並以最多 2 個瀏覽器名額限制並行；取得名額等待超過 8 秒時略過瀏覽器抓取並記錄警告。
13. 系統應在 Playwright 無法匯入時，使好市多退回靜態 HTML 抓取。
14. 系統應在關鍵字與該型錄商品名稱相符時（例如「雞蛋」），對好市多額外附上已核對的賣場限定蛋品型錄（共 5 款，`warehouse=true`、無價），且已出現在即時結果中的同名商品不得重複。
15. 系統應只收錄商品名稱符合關鍵字語意的結果：牛奶、鮮乳、鮮奶視為同類；排除常見加工品（如水餃、罐頭、調理食品、寵物食品）；雞蛋排除蛋糕、麵、皮蛋、鴨蛋等。
16. 系統應使愛買只讀取 Yahoo 購物中標示「【愛買…】」的商品，且連結須為 `https://tw.buy.yahoo.com/gdsale/…`。
17. 系統不得在即時查價的過程中將結果寫入資料庫，或與 `demo`、`verified` 報價混合。
18. 前端應在切換品項、賣場或修改關鍵字時清除既有結果，並在使用者按「查詢」後才送出請求；選定的商品「各一包」小計只顯示在本頁。
19. 系統只處理來源頁第一頁可解析的商品，不翻頁。

**驗收準則**
- Given 待買「雞蛋」；When 呼叫 `/shopping/items/{id}/live-prices`（賣場抓取被替身取代為空）；Then 回 200，`rows` 共 5 列、`selected` 為空；Given 他人 Token；Then 回 404（`tests/test_pg_m7採買與比價.py`）。
- Given 全聯抓取逾時、愛買 60 元／600g、萬家福 89 元／1kg；When `compare("雞蛋")`；Then `selected=萬家福`、`basis=每 100g`、5 列、全聯無 `offer`、5 個 `website` 互異（`tests/test_shopping_live.py::test_live_isolates_errors`）。
- Given 聖德科斯回 4 筆（價格空白、80、90、80）；When `compare("雞蛋")`；Then 該賣場商品價格排序為 80、90、無價（去除重複）；好市多有 5 款且全部連結以 `https://www.costco.com.tw/Warehouse-Only/Food-Beverages/` 開頭、`offer` 為 null；愛買 `website` 為 `https://tw.buy.yahoo.com/search/product?p=%E6%84%9B%E8%B2%B7%20%E9%9B%9E%E8%9B%8B`；關鍵字「牛奶」時好市多無型錄商品（同上檔 `test_store_products`）。
- Given 同一關鍵字連續查詢 50 次；Then 抓取僅發生 1 次，且前後空白與空格（如「 雞 蛋 」）視為同鍵（`tests/test_live_price_guard.py`）。
- Given 快取項目年齡超過 900 秒；When 再查；Then 重新抓取；Given 快取上限調為 3 並查 6 個不同關鍵字；Then 快取大小為 3。
- Given 同一會員已用完 20 次真抓取；When 查第 21 個新關鍵字；Then 回 429；Given 另一會員、另一位址；Then 不受影響。
- Given `before_fetch` 拒絕；Then 不呼叫抓取（同上檔）。
- Given 瀏覽器名額取得逾時；When `costco_cards`；Then 回空清單且不釋放未取得的名額（同上檔，需安裝 Playwright）。
- Given 賣場回 302 且目的地為同網域路徑；Then 跟隨一次（共 2 次請求）；Given 目的地為他站或 http；Then 不跟隨、只發 1 次請求且結果為空（`tests/test_shopping_live.py::test_redirects`）。
- Given `GET /shopping/live-prices?keyword=雞蛋`；Then 回應標頭含 `Cache-Control: no-store`（`backend/shopping/actions.py`；無自動化斷言，來源為程式與 `docs/api_extensions.md`）。
- Given 瀏覽器操作：按品項「比價」→ 自動查詢該品項；切換品項與賣場後未按查詢；Then 結果清空且無新請求；按「查詢」後只發出 1 次請求；選單一賣場時顯示 1 個賣場標題，全部賣場兩個待買品項時顯示 10 個（`e2e/m7採買與比價_browser.py`）。
- Given 比價前後；Then `price_comparisons` 筆數不變（同上檔）。

**備註**
- 真實賣場網頁的測試（`e2e/m7採買與比價_browser.py`、`tests/test_pg_m7採買與比價.py` 以外的對外實測）依賴外部網站狀態，PRD 的指標 M-08（比價命中率）尚無埋點，目標值 TBD。
- 與原始筆記差異：筆記說明好市多「需安裝 Chrome」；程式優先使用 Playwright 內建 Chromium（`channel="chromium"`），找不到時才改用 `chrome`；Playwright（`playwright==1.62.0`）已列在 `pyproject.toml` 主依賴。
- 限流的實際實作同時有兩個桶：以會員 ID 為鍵每分鐘 20 次、以來源 IP 為鍵每分鐘 100 次（20 的 5 倍），任一超過即回 429；筆記與 PRD 只提到每會員 20 次。限流狀態在行程記憶體（NFR-SEC-06 未做）。
- PRD 與契約中賣場名為「全聯」；API 回傳的 `store` 字串為「全聯福利中心」。
- 賣場名單、搜尋網址、解析規則的細節屬實作資料，不作為需求；見 4.7.5。

#### FR-M7-05　買完入庫

| 屬性 | 內容 |
|---|---|
| 優先級 | P0 |
| 狀態 | 完成 |
| PRD | §6.7；US-M7-03；FR-M3-08 |
| 介面 | 擴充 `POST /shopping/restock`（operationId `m7_restock`）（UI-012，#12 的「買完入庫」） |
| 實作 | `backend/shopping/actions.py`（`restock`）、`backend/shopping/schemas.py`（`RestockInput`、`RestockLine`）、`backend/inventory/api.py`（`add_batch`，`source="shopping_restock"`）、`frontend/src/shopping_actions.ts` |
| 驗證 | `tests/test_pg_m7採買與比價.py`、`tests/test_shopping_live.py`（`test_restock_schema`）、`e2e/m7採買與比價_browser.py` |

**規格**
1. 系統應接受 1～100 筆 `items`（每筆含 `item_id`、`name`、`storage`、`purchase_date`，可選 `expiry_date`、`expiry_source`）與 0～100 筆 `remove_pending`；`item_id` 與 `remove_pending` 合計不得有重複 ID。
2. 系統應要求 `storage` 為 `refrigerated`、`frozen`、`room_temperature` 之一。
3. 系統應拒絕有效日期早於購買日，並要求「有效日期為空」與「`expiry_source` 為 `unknown`」同時成立或同時不成立。
4. 系統應在項目不存在或不屬於本人時回 404 `NOT_FOUND`。
5. 系統應在任一 `items` 的採買項目尚未勾選、或名稱與請求中的 `name` 不同時回 400，並在 `remove_pending` 內含已勾選項目時回 400。
6. 系統應對每個通過檢查的項目建立一批庫存，`stock_status=remaining`、`batch_source=shopping_restock`，之後將這些項目與 `remove_pending` 列出的項目從採買清單移除。
7. 系統應在任一環節失敗時整批回滾：庫存與採買清單都不得部分變動。
8. 系統應在成功時回 201，內容含 `created`（建立批數）與 `ingredient_ids`。
9. 系統應在處理期間以列鎖定相關採買項目，避免並行請求重複入庫。
10. 前端應在確認入庫前讓使用者逐項選擇保存方式、購買日與有效日期，並依保存規則估算有效日期；取消時不得送出請求。未買項目預設保留，使用者勾選「同時移除」時才送出 `remove_pending`。

**驗收準則**
- Given 項目未勾選；When 入庫；Then 回 400（`tests/test_pg_m7採買與比價.py`）。
- Given 勾選後以他人 Token 入庫；Then 回 404。
- Given 一筆已勾選項目與一筆名稱不符或未勾選項目同批送出；Then 回 400，庫存為空、清單仍 2 筆。
- Given 一筆已勾選、另一筆未買列於 `remove_pending`；When 入庫；Then 回 201、`created=1`；清單為空；庫存 1 批，`stock_status=remaining`；他人庫存為空。
- Given 同一請求再送一次；Then 回 404（項目已被移除）。
- Given `remove_pending=[1]` 與 `items` 含 `item_id=1`；Then 驗證失敗（`test_restock_schema`）。
- Given `expiry_date=2026-12-14`、`purchase_date=2026-12-15`、`expiry_source=label`；Then 驗證失敗。
- Given 瀏覽器按「買完入庫」後「暫不入庫」；Then 庫存無新增；再按並確認；Then 庫存新增 1 批（`e2e/m7採買與比價_browser.py`）。

**備註**
- PRD FR-M3-08 指出目前無法區分 M2 確認入庫與手動新增的批次來源；M7 的來源值 `shopping_restock` 由 `alembic/versions/0002_m3_batch_source.py` 的 CHECK 允許。

#### FR-M7-06　再次採買

| 屬性 | 內容 |
|---|---|
| 優先級 | P2 |
| 狀態 | 完成 |
| PRD | §6.7 |
| 介面 | 擴充 `POST /shopping/repurchase`（operationId `m7_repurchase`）（UI-012 入庫後「已入庫」區塊的「再次採買」） |
| 實作 | `backend/shopping/actions.py`（`repurchase`）、`backend/shopping/router.py`（`merge_pending`）、`frontend/src/shopping_actions.ts` |
| 驗證 | `tests/test_pg_m7採買與比價.py`、`e2e/m7採買與比價_browser.py` |

**規格**
1. 系統應接受一筆 `ShoppingInput`（`name`、`quantity`、`unit`），且 `checked` 必須為 `false`；為 `true` 時回 400。
2. 系統應以 FR-M7-01 第 9 點的規則併入待買清單，並回傳合併後的完整採買清單（200）。
3. 系統不得因重送相同內容而使數量增加。
4. 前端應只在剛完成入庫的項目旁顯示「再次採買」，按下後該項目從「已入庫」區塊移除並回到清單。

**驗收準則**
- Given 無此品項；When 送出 `{雞蛋, 1, 盒}`；Then 回傳含一筆待買；再送一次；Then 回傳與第一次相同（`tests/test_pg_m7採買與比價.py`）。
- Given 入庫完成；When 再次採買；Then 清單回到 1 筆（同上測試最後一行）。
- Given 瀏覽器入庫後按「再次採買」；Then 清單為 1 筆待買，庫存仍為 1 批（`e2e/m7採買與比價_browser.py`）。
- Given 請求 `checked=true`；Then 回 400（程式 `invalid("再次採買必須為待買")`；無對應自動化斷言）。

**備註**
- 「已入庫」區塊的內容只存在前端記憶體，重新整理頁面後不再顯示，也就沒有「再次採買」按鈕；來源未載明這是否為預期。

#### FR-M7-07　verified 報價匯入（CLI）

| 屬性 | 內容 |
|---|---|
| 優先級 | P2 |
| 狀態 | 部分：只有 CLI，無真實授權資料（K08） |
| PRD | §6.7；§7 NFR-DATA-01 |
| 介面 | CLI `scripts/import_verified_prices.py`（無 HTTP 端點；管理者 API-063 只允許 demo） |
| 實作 | `backend/pricing/domain/verified_import.py`（`parse_verified_csv`、`read_verified_file`、`decision`）、`scripts/import_verified_prices.py`、`templates/verified_prices.csv` |
| 驗證 | `tests/test_verified_price_rules.py`、`tests/test_pg_prices.py`（驗證 API-063 不影響 verified 列） |

**規格**
1. 系統應預設只做格式預檢，不連線 DB，並印出筆數與檔案 SHA256；僅在同時指定 `--apply` 與 `--confirm-source` 時寫入，只指定 `--apply` 時應報錯並結束。
2. 系統應要求 CSV 表頭與順序完全等於 `store, product_name, price, currency, package_quantity, unit, source_url, observed_at, availability`，不得有額外欄位或欄位缺漏。
3. 系統應限制檔案為 UTF-8（允許 BOM）、不超過 5 MiB、不超過 5000 筆資料列，且不得為空（不允許以空檔清除資料）。
4. 系統應限制 `store` 為 `全聯、家樂福、愛買、大全聯、好市多`，`currency` 固定 `TWD`，`availability` 為 `in_stock`、`out_of_stock`、`unknown`。
5. 系統應要求 `price` 為最多兩位小數的正數、`package_quantity` 為最多三位小數的正數，兩者皆不得超過 999999；`product_name` 1～80 字、`unit` 1～30 字，不得含控制字元。
6. 系統應要求 `source_url` 為公開 HTTPS 網址（不含帳密、不為內網或保留網域、連接埠僅 443）、長度 1～1000。
7. 系統應要求 `observed_at` 為含時區的 ISO 8601 日期時間，不得是只有日期、無時區、未來時間或早於西元 2000 年。
8. 系統不得接受同一檔案內複合鍵（`store`、`product_name`、`unit`、`package_quantity`）重複的列。
9. 系統應在寫入時對同一 verified 複合鍵：不存在則新增；觀測時間較新則更新；觀測時間相同且 `price`、`currency`、`availability`、`source_url` 皆相同則視為未變更；觀測時間較舊，或相同時間但內容不同，則整批回滾。
10. 系統應在寫入時鎖定 `price_comparisons`（`SHARE ROW EXCLUSIVE`），且不得刪除其他列、不得修改 `demo` 報價。
11. 系統應在失敗時以非零結束碼結束，且不得輸出完整 CSV 內容或含憑證的 URL。
12. 系統不得宣稱格式驗證等同來源真實性；輸出須註明「格式驗證不等於來源真實性」。

**驗收準則**
- Given 合法列（價格 1.23、每包 2.125、`2026-12-11T12:00:00+08:00`）；When 解析；Then `observed_at` 轉為 UTC `2026-12-11T04:00:00+00:00`、`source_type=verified`（`tests/test_verified_price_rules.py`）。
- Given `source_url` 為 `http://…`、`https://127.0.0.1/…`、`https://localhost`、`https://x.local`、含帳密、`:0` 連接埠或含換行；Then 解析失敗。
- Given `store=無此店`、空 `product_name`、價格 1.234／NaN／0、`currency=USD`、`package_quantity` 0.0001 或 1000000、`observed_at` 為純日期或未來、`availability=invalid`；Then 解析失敗，錯誤訊息含列號。
- Given 空檔、重複列、多餘欄位；Then 解析失敗。
- Given DB 內同鍵紀錄；When 新列觀測時間較新；Then 決策為 `update`；相同內容為 `unchanged`；較舊或相同時間內容不同為錯誤；無舊列為 `insert`。
- Given 只指定 `--apply`；Then 程式以參數錯誤結束。
- Given 指令「預檢」；Then 輸出「預檢完成（未連接 DB；尚未檢查 DB 中的觀測衝突）」（程式；無自動化斷言）。

**備註**
- 無真實授權資料：PRD K08 與 `docs/operations/external-services.md` §D 皆載明目前 seed 為合成展示價，本工具未接入任何零售商資料服務；使用前須人工核對每筆來源與使用條款。
- 此 CLI 的 `apply_rows`（含 DB 交易）沒有自動化測試，只有純規則（`parse_verified_csv`、`decision`）有單元測試。
- `docs/operations/external-services.md` 提到 `tests/test_pg_service_sources.py` 驗證 demo 與 verified 隔離；本次核對時該檔不存在於 `tests/`，故不引用。

## 4.7.4 業務規則與資料需求

### 業務規則

| 編號 | 規則 | 來源 | 關聯需求 |
|---|---|---|---|
| BR-M7-01 | 勾選採買項目只代表「已買」，不改庫存；只有「買完入庫」寫入庫存 | `backend/shopping/router.py` 檔頭、PRD §6.7 | FR-M7-01、05 |
| BR-M7-02 | 合併鍵為（同義名稱 `canonical(name)`，`unit`）；單位不同不合併；只合併待買項目；數量取最大值不累加；不更動已買項目 | `merge_pending` | FR-M7-01、02、06 |
| BR-M7-03 | 手動新增（`POST /shopping/items`）不合併，每次建立獨立列 | `create_item`、`tests/test_pg_shopping.py` | FR-M7-01 |
| BR-M7-04 | 數量必須為 0 < n ≤ 999999、最多三位小數；價格最多兩位小數；不自動四捨五入 | `backend/kernel/numbers.py`、`ShoppingFields` | FR-M7-01、03 |
| BR-M7-05 | 比價只比確切同名同單位，不做重量與數量單位換算 | `quotes.py` 檔頭、API-041 契約 | FR-M7-03 |
| BR-M7-06 | 整包數 = ceil(需求量 ÷ 每包量)；費用 = 整包數 × 包價；排序鍵（費用、每單位價、賣場名） | `select_quotes`、`market_rules.ts` | FR-M7-03 |
| BR-M7-07 | `out_of_stock` 或非 TWD 不列入估價；`unknown` 供貨仍列入，但僅供參考 | `select_quotes`、`market.ts` | FR-M7-03 |
| BR-M7-08 | `demo`：`source_url`、`observed_at` 必為 NULL；`verified`：兩者必填；DB CHECK 強制 | `database/001_schema.sql` | FR-M7-03、07 |
| BR-M7-09 | `demo` 與 `verified` 不混合排名；`verified` 只代表觀測紀錄，不保證最新或有貨；`demo` 是合成價，不是真實售價 | PRD 詞彙表、`market.ts` 提示文字 | FR-M7-03 |
| BR-M7-10 | 即時查價結果不寫入 DB，不與 `demo`／`verified` 混合 | `live_markets.py` 檔頭、e2e 驗證 `price_comparisons` 筆數不變 | FR-M7-04 |
| BR-M7-11 | 同關鍵字伺服器端快取 15 分鐘（`_CACHE_TTL = 900`）、上限 200 個關鍵字；鍵為 NFKC、casefold、去空白 | `compare_cached` | FR-M7-04 |
| BR-M7-12 | 每會員每分鐘最多 20 次真抓取（`LIVE_FETCHES_PER_MINUTE`）；同 IP 另有每分鐘 100 次桶；快取命中不計次 | `actions.py`、`ratelimit.py` | FR-M7-04 |
| BR-M7-13 | 好市多瀏覽器並行名額 2、取名額最多等 8 秒；全部賣場並行等待上限 20 秒；單次 HTTP 逾時 10 秒；回應上限 4,000,000 位元組；重新導向最多 3 次且須同網域 https | `live_markets.py` | FR-M7-04 |
| BR-M7-14 | 抓取共用 10 條工作執行緒（`ThreadPoolExecutor(max_workers=10)`） | `live_markets.py` | FR-M7-04 |
| BR-M7-15 | 單位換算 `per_100g` 只在標題含重量（kg、公斤、公克、克、g）時計算；以「顆、粒、入」計量時不計算 | `parse` | FR-M7-04 |
| BR-M7-16 | 批發規則：本模組不使用農糧署批發行情（AMIS）；AMIS 與整包估價的缺零售價回退只屬 M6（FR-M6-04） | `amis.py` 檔頭「M6 only」 | 無（邊界說明） |
| BR-M7-17 | 入庫批次來源固定 `shopping_restock`，庫存狀態 `remaining` | `restock` | FR-M7-05 |
| BR-M7-18 | 入庫有效日期與來源必須一致：無日期則來源為 `unknown`；有日期則不得為 `unknown`；日期不得早於購買日 | `RestockLine` | FR-M7-05 |
| BR-M7-19 | verified 匯入：同複合鍵新觀測可更新、同觀測同內容可重送、回溯覆蓋被拒；無資料列的檔不允許 | `verified_import.decision` | FR-M7-07 |
| BR-M7-20 | 所有會員資料以 token 中的使用者隔離，不信任前端傳入 | NFR-SEC-02、`owned()` 與各 SQL 的 `user_id` 條件 | FR-M7-01、04、05 |

### 資料需求

| 資料表 | 欄位與限制（摘要） | 讀寫 | 對應需求 |
|---|---|---|---|
| `shopping_items` | `id`、`user_id`（FK `users.id`，RESTRICT）、`name` VARCHAR(100)、`quantity` NUMERIC(12,3)、`unit` VARCHAR(30)、`checked` BOOLEAN 預設 false、`created_at`、`updated_at`；CHECK `quantity > 0 AND quantity <= 999999`；索引 `ix_shop_lookup (user_id, checked, name, unit)` | 讀寫 | FR-M7-01、02、05、06 |
| `price_comparisons` | `id`、`store`、`product_name`、`price` NUMERIC(12,2)、`currency` CHAR(3) 預設 TWD、`package_quantity` NUMERIC(12,3)、`unit`、`source_type`（`demo`／`verified`）、`source_url`、`observed_at`、`availability`（`in_stock`／`out_of_stock`／`unknown`）；CHECK 價格與包裝量 0～999999、demo／verified 來源欄位規則；UNIQUE (`source_type`, `store`, `product_name`, `unit`, `package_quantity`)；索引 `ix_price_search (product_name, unit, source_type)` | 公開端點只讀；CLI 寫 verified；API-063 只替換 demo | FR-M7-03、07 |
| `ingredients`（庫存批次） | 入庫時新增列；`batch_source` 允許 `confirmed_intake`、`shopping_restock` 或 NULL | 寫 | FR-M7-05 |

資料庫遷移：`shopping_items`、`price_comparisons` 由基線 `alembic/versions/0001_baseline.py`（載入 `database/001_schema.sql`）建立；`ingredients.batch_source` 與其 CHECK 由 `alembic/versions/0002_m3_batch_source.py` 加入。M7 沒有專屬遷移（與原始筆記「不需執行 M7 專屬遷移」一致）。合成報價 seed 在 `database/seed.sql`。

## 4.7.5 介面需求

### 使用者介面

| 編號 | 路由 | 內容 | 主要程式 |
|---|---|---|---|
| UI-012 | `#12` | 採買清單：新增／編輯表單、全部／待採買／已採買篩選（`aria-pressed`）、標記已買、編輯、比價、刪除（確認對話框）、買完入庫（確認表單）、「已入庫」區塊與再次採買 | `frontend/src/shopping.ts`、`frontend/src/shopping_actions.ts` |
| UI-013 | `#13`、`#13/{id}` | 賣場比價：待採買品項選單、關鍵字、賣場篩選、「查詢」、依賣場分段列出商品與價格、「各一包」小計、返回採買清單 | `frontend/src/market.ts`（`show`） |
| UI-014 | `#14/{name}` | 商品報價明細：需求數量與單位輸入、整包估價（verified、demo 分區）、合成報價提示 | `frontend/src/market.ts`（`product`）、`frontend/src/market_rules.ts` |
| UI-010（M4） | `#10/{id}` | 食譜詳情內的「確認缺料轉採買」表單 | `frontend/src/recipes.ts` |

介面文字約定（可由 UI 驗證）：無商品顯示「暫無此商品 · 暫無報價」；有標示價但無價顯示「標示價 NT$ …」；賣場限定顯示「賣場限定」；停售顯示「暫停供應」；比價頁提示「合成展示報價不是真實售價。具來源報價也是觀測紀錄，非即時價格、庫存或促銷保證；不同來源不混合排名。」

### 軟體介面

| 方法與路徑 | operationId | 認證 | 成功 | 實作的錯誤 | 對應需求 |
|---|---|---|---|---|---|
| `GET /api/v1/shopping/items` | `get_shopping_items` | 會員 | 200 清單 | 401、403 | FR-M7-01 |
| `POST /api/v1/shopping/items` | `post_shopping_items` | 會員 | 201 項目 | 400 `VALIDATION_ERROR`、401、403 | FR-M7-01 |
| `PATCH /api/v1/shopping/items/{id}` | `patch_shopping_items_id` | 會員 | 200 項目 | 400、401、403、404 `NOT_FOUND` | FR-M7-01 |
| `DELETE /api/v1/shopping/items/{id}` | `delete_shopping_items_id` | 會員 | 200 訊息 | 401、403、404 | FR-M7-01 |
| `POST /api/v1/shopping/from-recipe` | `post_shopping_from_recipe` | 會員 | 200 完整清單 | 400（含「採買項目不在此食譜缺料清單」）、401、403、404 | FR-M7-02 |
| `GET /api/v1/shopping/prices` | `get_shopping_prices` | 無（`security: []`） | 200 報價陣列 | 400、503 `SERVICE_UNAVAILABLE` | FR-M7-03 |
| `GET /api/v1/shopping/live-prices?keyword=` | `m7_price_search` | 會員 | 200 `rows`、`selected`、`basis`、`observed_at`；`Cache-Control: no-store` | 400（關鍵字不合法）、401、403、429 `RATE_LIMITED` | FR-M7-04 |
| `GET /api/v1/shopping/items/{id}/live-prices` | `m7_live_prices` | 會員 | 200 同上並含 `keyword` | 401、403、404、429 | FR-M7-04 |
| `POST /api/v1/shopping/restock` | `m7_restock` | 會員 | 201 `created`、`ingredient_ids` | 400、401、403、404 | FR-M7-05 |
| `POST /api/v1/shopping/repurchase` | `m7_repurchase` | 會員 | 200 完整清單 | 400（`checked=true` 或欄位不合法）、401、403 | FR-M7-06 |
| 相鄰（後台，FR-AD-06） | `get_admin_price_offers`、`put_admin_price_offers` | 管理者 | 200 | 400、401、403、500 | 4.7.4 資料邊界 |

錯誤格式為 `{"success":false,"error":{code,message}}`，驗證錯誤回 400（NFR-COMP-01）。API-030～033、040、041 屬原 V1.3.5 的 60 項契約，不得破壞；`live-prices`、`restock`、`repurchase` 是擴充端點，登記在 `docs/api_extensions.md`，細節見 `docs/api/endpoint-catalog.md`。

### 外部服務與環境

| 外部服務 | 用途 | 方式 | 開關與預設 |
|---|---|---|---|
| 全聯福利中心 `shop.pxgo.com.tw` | 即時查價 | HTTPS 抓取公開分類頁或搜尋頁（依關鍵字對照公開分類，未對應時用搜尋連結） | 沒有環境變數開關；來源未載明 |
| 聖德科斯 `shop.santacruz.com.tw` | 即時查價 | HTTPS 抓取站內搜尋；解析嵌入的 `window.c12t` 資料與 JSON-LD | 同上 |
| 萬家福 `online.uni-prosperity.com.tw` | 即時查價 | HTTPS 抓取站內搜尋 | 同上 |
| 好市多 `www.costco.com.tw` | 即時查價 | Playwright 載入搜尋結果；Playwright 不可用時退回靜態 HTML；另附 5 款賣場限定蛋品型錄 | 沒有環境變數開關；瀏覽器名額 2 |
| 愛買（Yahoo 購物 `tw.buy.yahoo.com`） | 即時查價 | HTTPS 抓取搜尋「愛買 {關鍵字}」；只收標示「【愛買…】」的商品；對寬泛關鍵字有替代搜尋詞 | 同上 |
| 農糧署 AMIS `amis.afa.gov.tw` | 僅 M6 估價回退 | 不屬 M7 | 不屬 M7 |
| Playwright 1.62.0／Chromium | 好市多渲染 | 優先 Playwright 內建 Chromium，其次系統 Chrome | `pyproject.toml` 主依賴；`requirements-e2e.txt` 同版本 |

M7 的即時查價沒有任何環境旗標或預設值可關閉；來源未載明。外部 HTTP 呼叫不跟隨轉址至他網域、限制回應大小（NFR-SEC-04）。

## 4.7.6 模組非功能需求與限制

| 編號 | 類別 | 要求 | 狀態與依據 | 參照 |
|---|---|---|---|---|
| NFR-M7-01 | 效能 | 即時查價不應佔用 API 請求執行緒；結果快取 TTL 15 分鐘 | 部分：已有 15 分鐘快取與限流，但抓取仍在請求路徑同步執行（`compare` 以 10 執行緒池等待，上限 20 秒）；背景工作未做 | NFR-PERF-02、R-02 |
| NFR-M7-02 | 成本與濫用 | 即時查價有每會員每分鐘 20 次真抓取上限，超過回 429 | 完成；多 worker 下無效（行程記憶體） | NFR-COST-01、NFR-SEC-06、R-09 |
| NFR-M7-03 | 可用性 | 任一賣場不可用時，其餘賣場與核心採買流程仍可用 | 完成：單賣場錯誤隔離（`test_live_isolates_errors`） | NFR-AVL-01 |
| NFR-M7-04 | 可用性風險 | 賣場改版或封鎖爬取時比價失效，顯示「暫無報價」 | 風險已列；失敗記錄與告警未做；程式吞掉例外不記錄 | R-03 |
| NFR-M7-05 | 安全 | 外部 HTTP 呼叫不跟隨轉址至他網域、限制回應大小、URL 編碼；來源連結只允許 https（PRD 另列「不走系統 proxy」，M7 抓取直接以 `HTTPSConnection` 連線，未設定 proxy） | 完成：重新導向須同網域 https、回應上限 4 MB、查詢字串經 `quote` 編碼、連結不符時改連賣場搜尋頁 | NFR-SEC-04 |
| NFR-M7-06 | 安全 | 會員資料隔離；他人項目一律 404 | 完成 | NFR-SEC-02 |
| NFR-M7-07 | 安全 | 前端動態 HTML 逸出；商品連結以 `rel="noopener noreferrer"` 開新分頁 | 部分：M7 頁面使用 `escape`；全站 CSP 待評估 | NFR-SEC-05 |
| NFR-M7-08 | 相容性 | 不破壞 API V1.3.5 的 API-030～033、040、041；擴充端點另行登記 | 完成 | NFR-COMP-01 |
| NFR-M7-09 | 資料授權 | 第三方報價在公開上線前確認授權；目前 seed 為合成價、無真實授權資料 | 部分 | NFR-DATA-01、K08、Q11 |
| NFR-M7-10 | 可觀測性 | 每個回應帶 `X-Request-ID`；不記 request body | 完成（全站） | NFR-OBS-01 |
| NFR-M7-11 | 效能目標 | 比價 P95、命中率目標值 | TBD（PRD Q4、M-08 皆為 TBD） | NFR-PERF-01 |
| NFR-M7-12 | 隱私 | 查詢時食材名稱會送至支援搜尋的賣場；UI 已提示 | 完成（前端文字） | NFR-PRI-01 |

## 4.7.7 已知限制與未完成項目

1. 即時抓取仍在請求路徑同步執行，好市多會啟動 Chromium，並共用 10 條工作執行緒；改為背景工作未做（PRD V1.4-R1，R-02）。
2. 快取與限流都在行程記憶體；多 worker／多副本下快取不共享、限流不累計（NFR-SEC-06 未做，R-09）。
3. 同一關鍵字並行的兩個快取未命中請求都會抓取（程式沒有對同鍵並行請求做合併）。
4. 只解析來源頁第一頁，不翻頁；全聯只讀取公開分類頁（有限商品數）；愛買導向品牌目錄時無法報價。
5. 賣場頁面改版或封鎖會使結果變空；沒有失敗記錄與告警，抓取錯誤被靜默吞掉（R-03）。
6. 沒有環境變數可關閉即時查價；沒有每賣場的獨立 adapter 與設定。
7. 「暫無報價」不代表門市缺貨；賣場限定型錄不代表即時庫存；價格以商品標示的包裝為準；結果不保存。
8. `GET /shopping/prices` 不計算整包費用，試算在前端與 M6 的純函式；不同賣場名單（`全聯`、`家樂福`、`大全聯` 等）只存在於 demo／verified 路徑。
9. verified 報價只有 CLI 匯入，無 UI；無真實授權資料（K08）；匯入的 DB 寫入路徑沒有自動化測試。
10. 採買項目沒有以名稱或單位為鍵的 DB 唯一性限制；手動新增可產生同名同單位的多筆待買項目。
11. 「已入庫」區塊的「再次採買」只在前端記憶體保留，重新整理後消失。
12. 沒有電商下單、付款、配送功能（PRD 範圍外）。
13. M7 比價命中率指標（M-08）尚無埋點。

## 4.7.8 來源對照

| 原始筆記段落 | 本檔位置 |
|---|---|
| 開頭：以 62100eda 為基準、沿用主站技術、不需 M7 專屬遷移 | 4.7.4 資料庫遷移說明；其餘（基準 commit、技術棧）為歷史紀錄，未轉為需求：僅描述撰寫當下的基準 |
| 操作與驗收 第 1 點（缺料選擇、已有庫存預設不選） | SC-M7-01；FR-M7-02 規格 6 |
| 操作與驗收 第 2 點（重複加入合併） | SC-M7-02；FR-M7-01 規格 9 |
| 操作與驗收 第 3 點（比價入口、查詢表單、賣場篩選、公開分類、搜尋連結、好市多 Chrome、5 款型錄、愛買品牌頁、暫無報價、標示價、不翻頁） | FR-M7-04 規格 1～6、13～16、18、19；4.7.5 外部服務；SC-M7-11～13、17、18 |
| 操作與驗收 第 3 點（牛奶視為同類、排除加工品） | FR-M7-04 規格 15 |
| 操作與驗收 第 4 點（每項一包小計、15 分鐘快取、20 次限流、429、結果僅顯示在本頁） | FR-M7-04 規格 9～11、18；BR-M7-11、12；SC-M7-15、16 |
| 操作與驗收 第 5 點（買完入庫、取消保留清單、未買預設保留、再次採買） | FR-M7-05 規格 6、10；FR-M7-06；SC-M7-19～22 |
| 會員 API 表（repurchase、live-prices、items/{id}/live-prices、restock） | 4.7.5 軟體介面；FR-M7-04、05、06 規格 |
| 會員 API：「主站既定 60 項規格維持原樣；擴充路由另列，合併前與 API 維護者確認」 | 4.7.5 軟體介面段落末；NFR-M7-08 |
| 入庫請求範例 JSON | FR-M7-05 規格 1（欄位）；範例本身為歷史紀錄，未轉為需求：欄位已由規格 1 涵蓋 |
| 測試（指令與前置條件） | 各 FR 的「驗證」欄；測試指令屬維運步驟，未轉為需求：由 `docs/operations/e2e.md` 管理 |
