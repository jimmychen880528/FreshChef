# M7 採買與比價

以 FreshChef main 的 62100eda 為基準。沿用主站會員驗證、FastAPI、Pydantic、SQLAlchemy、PostgreSQL、Alembic 與 Vite Vanilla TypeScript。請按主專案 README 啟動服務，不需額外安裝套件或執行 M7 專屬遷移。

## 操作與驗收

1. 登入會員，從缺雞蛋的食譜選擇是否採買。已有庫存的項目預設不選，仍可手動勾選。
2. 確認加入後，在 #12 查看採買清單。重複加入同名同單位待買品時沿用主站合併規則。
3. 在採買清單按品項旁的「比價」，自動開啟 #13/{id} 即時查詢五家賣場。兩個入口共用查詢表單，切換待採買品項、賣場或修改關鍵字後，按「查詢」才會送出。按「返回採買清單」或瀏覽器上一頁可繼續原本的操作。也可以從側欄進入「賣場比價」(#13)，輸入關鍵字或留空查詢全部待買品項。可篩選賣場，每種食材顯示一張卡片。全聯依關鍵字選擇蔬果、蛋、肉、乳品等公開分類，未對應分類時使用搜尋連結，聖德科斯及萬家福使用站內搜尋，好市多使用 Chrome 載入官網搜尋結果（需安裝 Chrome 並在後端環境執行 python -m pip install -r requirements-e2e.txt，未安裝 Playwright 時退回靜態 HTML）並附 5 款已核對的賣場限定蛋品型錄，愛買只讀取[愛買品牌頁](https://ai4.ysdt.com.tw/BW067863)展示品。愛買若導向品牌目錄則無法報價。只涵蓋來源頁可解析的品項，未翻頁。牛奶、鮮乳和鮮奶視為同類，排除常見加工品。來源頁無可辨識商品時保留賣場連結，顯示「暫無此商品」及「暫無報價」，不代表門市缺貨，無價商品列出品名、連結和「暫無報價」。找不到獨立商品頁時連回來源頁。賣場限定型錄不代表即時庫存。停售或缺貨商品的標示價不列入小計。
4. 每張卡片可選一款商品，小計按每項一包計算。同一關鍵字 15 分鐘內重複查詢直接用伺服器端快取（`observed_at` 仍是當初抓取的時間），超過才重新抓取；每位會員每分鐘最多觸發 20 次真正的抓取，超過回 429 `RATE_LIMITED`。結果僅顯示在本頁，離開或重新查詢時清除。
5. 標記已買，按「買完入庫」。取消時保留清單，確認時將已選項目寫入 ingredients 並移出 shopping_items。未買項目預設保留。至 #4 檢查庫存，或使用「再次採買」。

## 會員 API

沿用主站 Bearer 驗證與回應格式。主站既定 60 項 OpenAPI 規格維持原樣，下列擴充路由另列於此，合併前請與 API 維護者確認是否納入下一版規格。

| 方法與路徑 | 輸入與結果 |
| --- | --- |
| POST /api/v1/shopping/repurchase | ShoppingInput，checked 必須為 false，回傳合併後的採買清單 |
| GET /api/v1/shopping/live-prices?keyword=雞蛋 | 會員即時查價，回應禁止快取，無需先建立採買項目 |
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
