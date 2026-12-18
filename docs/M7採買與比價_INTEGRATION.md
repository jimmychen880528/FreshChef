# M7 採買與比價

以 FreshChef main 的 62100eda 為基準。沿用主站會員驗證、FastAPI、Pydantic、SQLAlchemy、PostgreSQL、Alembic 與 Vite Vanilla TypeScript。請按主專案 README 啟動服務，不需額外安裝套件或執行 M7 專屬遷移。

## 操作與驗收

1. 登入會員，從缺雞蛋的食譜選擇是否採買。已有庫存的項目預設不選，仍可手動勾選。
2. 確認加入後，在 #12 查看採買清單。重複加入同名同單位待買品時沿用主站合併規則。
3. 按品項旁的「比價」查看賣場連結和可辨識的線上商品。全聯使用蛋品分類，聖德科斯及萬家福使用站內搜尋，好市多使用官網搜尋並附 5 款已核對的賣場限定蛋品型錄，愛買只讀取[愛買品牌頁](https://ai4.ysdt.com.tw/BW067863)展示品。只涵蓋來源頁可解析的品項。來源頁無可辨識商品時保留賣場連結，顯示「暫無此商品」及「暫無報價」，不代表門市缺貨，無價商品列出品名、連結和「暫無報價」。找不到獨立商品頁時連回來源頁。賣場限定型錄不代表即時庫存。停售或缺貨商品的標示價不列入小計。
4. 以每 100g 或每包比較，逐項可改選賣場。小計按每項一包估算。查詢只向支援搜尋的賣場傳送品名，不附會員資料。結果暫存於前端，不匯入 price_comparisons。結果下方可按「查看資料庫報價」。原有 #13、#14 資料庫報價獨立保留。
5. 標記已買，按「買完入庫」。取消時保留清單，確認時將已選項目寫入 ingredients 並移出 shopping_items。未買項目預設保留。至 #4 檢查庫存，或使用「再次採買並比價」。

## 會員 API

沿用主站 Bearer 驗證與回應格式。主站既定 60 項 OpenAPI 規格維持原樣，下列擴充路由另列於此，合併前請與 API 維護者確認是否納入下一版規格。

| 方法與路徑 | 輸入與結果 |
| --- | --- |
| POST /api/v1/shopping/repurchase | ShoppingInput，checked 必須為 false，回傳合併後的採買清單 |
| GET /api/v1/shopping/items/{id}/live-prices | 本人採買項目 ID，回傳 rows、selected、basis、observed_at。每列包含 store、website、products 商品清單與可為 null 的預選 offer。商品 url 為來源連結，price 為可選價格，listed_price 為原頁標示價 |
| POST /api/v1/shopping/restock | RestockInput，成功回傳 201、created 與 ingredient_ids。任一項失敗整批回滾 |

入庫請求範例，請換成本人已勾選的項目 ID 與實際購買日。remove_pending 只填明確要刪除的未買項目 ID。

```json
{"items":[{"item_id":1,"name":"雞蛋","storage":"refrigerated","purchase_date":"2026-12-15"}],"remove_pending":[]}
```

## 測試

依主站方式完成環境設定，在隔離的 freshchef_test 測試庫執行遷移與種子資料，開啟 FRESHCHEF_PG_TEST=1。瀏覽器測試需要 Playwright 與瀏覽器，會建立測試會員並對外查詢雞蛋。

```powershell
python scripts/check_structure.py
python scripts/check_frontend.py
npm --prefix frontend run build
python -m pytest -q tests/test_shopping_live.py tests/test_pg_m7採買與比價.py
python e2e/m7採買與比價_browser.py
```
