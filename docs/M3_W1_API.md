# M3／W1 庫存與效期

狀態：後端契約草案，**前端確認待辦**。M2、M7 對外請求與回應契約維持不變；既有 V1.3.5 OpenAPI 歷史契約檔不修改。

## 批次與來源

每筆 `ingredients` 紀錄代表一批食材，不計算數量。新增的 `batch_source` 與既有 `expiry_source` 用途不同：

| 欄位 | 值 | 意義 |
|---|---|---|
| `batch_source` | `confirmed_intake` | 一般確認入庫或手動新增；現有 API 無法區分 M2 確認入庫和手動新增 |
| `batch_source` | `shopping_restock` | M7 買完入庫，由後端設定 |
| `batch_source` | `null` | 遷移前既有紀錄；遷移不回填資料 |
| `expiry_source` | `label` / `estimated` / `unknown` | 效期來自包裝日期、M3 估算或未知 |

資料庫變更由 `alembic/versions/0002_m3_batch_source.py` 執行，只新增可空欄位，不搬移或回填庫存資料。新入庫均由 M3 服務明確設定來源。

## HTTP API

### `POST /api/v1/ingredients/estimate-expiry`

```json
{
  "name": "雞蛋",
  "purchase_date": "2026-12-10",
  "storage": "refrigerated"
}
```

`storage` 與 `purchase_date` 可省略；M3 會回傳預設保存方式，並以台灣當日作為購買日起算。`shelf_life` 可帶包裝標示的保存期限文字；只有明確的 `N 天`、`N 日` 或 `N days` 會解析。若提供的文字無法明確解析，不套用一般預設日期，避免忽略包裝上的另一個期限。

回應包含 `estimated_date`、`recommended_storage`、`days`、`basis`、`warning`；日期或 `basis` 無法推得時回傳 `null`。起算日算第 1 天。沒有適用規則或起算日期時，`estimated_date` 為 `null`，並提示手動輸入。保存提醒不構成食品安全保證，包裝標示優先。

### `POST /api/v1/ingredients`

使用者確認食材後建立一筆庫存批次。既有欄位維持相容；新增的 `shelf_life` 是可選包裝文字，`storage` 可省略以套用 M3 預設。若購買日省略或為 `null`，M3 使用台灣當日。未提供效期時依包裝保存期間或 M3 規則估算；無規則就保留未知效期。提供 `expiry_date` 而來源省略或為 `unknown` 時，來源記為 `label`。此流程將 `batch_source` 設為 `confirmed_intake`。

### 既有庫存 API

- `GET /api/v1/ingredients`：目前會員的食材清單；可用既有參數查詢已用完項目。
- `GET /api/v1/ingredients/expiring`：保鮮提醒清單。
- `GET /api/v1/dashboard`：首頁食材與效期統計。
- `PATCH /api/v1/ingredients/{id}`、`POST /api/v1/ingredients/{id}/consume`：更新狀態；已用完可改回剩餘。
- `DELETE /api/v1/ingredients/{id}`：軟刪除。

所有 API 仍依登入會員隔離資料。M4、M7 的內部程式透過 `backend.ingredients` 中的 M3 服務函式查詢或建立庫存，不直接操作 M3 資料表。

## M2／M7 對接

- M2 辨識契約不變。使用者確認後走既有食材建立流程；包裝 `expiry_date` 優先，明確可解析的 `shelf_life` 次之，再使用 M3 預設。`storage_method` 原文需由呼叫端確認／映射為 M3 受控保存方式。
- M7 `/shopping/restock` 請求與回應不變。M7 內部在原交易中呼叫 M3 `create_batch`；提供包裝效期時沿用，未提供時由 M3 建議，無適用規則則維持未知。M3 設定 `batch_source=shopping_restock`。

## W1 保存預設

以下為保守的提醒天數，不是安全期限。只支援表列的預設方式；使用者改選其他方式時，沒有規則便不自動估日期。

| 食材 | 預設方式 | 天數 | 來源 |
|---|---|---:|---|
| 高麗菜 | 冷藏 | 7 | [Nebraska Extension](https://food.unl.edu/free-resource/food-storage/) |
| 菠菜 | 冷藏 | 2 | [UConn Extension](https://foodsafety.uconn.edu/storing-fresh-garden-produce/) |
| 小白菜 | 冷藏 | 2 | [Washington State University Extension](https://wpcdn.web.wsu.edu/wp-extension/uploads/sites/2053/2021/06/Storing-Food-for-Safety-and-Quality-PNW0612.pdf) |
| 紅蘿蔔 | 冷藏 | 14 | [Purdue Extension](https://extension.purdue.edu/foodlink/food.php?food=carrot) |
| 牛番茄 | 常溫 | 2 | [Illinois Extension](https://extension.illinois.edu/gardening/preparing-tomatoes) |
| 雞蛋 | 冷藏 | 14 | [食藥署](https://www.fda.gov.tw/tc/csmnewsContent.aspx?id=t622123&mid=267) |
| 雞胸肉 | 冷藏 | 1 | [FoodSafety.gov](https://www.foodsafety.gov/food-safety-charts/cold-food-storage-charts) |
| 豬肉片 | 冷藏 | 3 | [FoodSafety.gov](https://www.foodsafety.gov/food-safety-charts/cold-food-storage-charts) |
| 板豆腐 | 冷藏 | 開封後 3 | [Oregon State Extension](https://extension.oregonstate.edu/ask-extension/featured/does-tofu-expire) |

未開封板豆腐依包裝效期；不以開封後天數推算。M3 規則實作位於 `backend/inventory_rules.py`。
