# API 擴充說明（V1.3.5 之後，可向下相容）

原始契約 `docs/FreshChef_API_V1.3.5.yaml` 保持不變（SHA256 由 `scripts/check_structure.py` 鎖定）。以下為新增的選填欄位；不帶這些欄位的舊用戶端行為不變。

## POST /api/v1/ingredients/estimate-expiry（API-020）

### 請求：新增選填 `category_ids`

| 欄位 | 型別 | 必填 | 說明 |
|------|------|------|------|
| `category_ids` | integer[] | 否 | 食材已選的分類 ID。每個值 1 ≤ id < 2^63，最多 50 個，伺服器會去重並排序。不帶、`null`、`[]` 都可以 |

其餘欄位（`name`、`storage`、`purchase_date`、`opened_date`）與原契約相同。

### 查找順序

1. `name` 與規則品名完整比對（NFKC 正規化＋casefold，不做模糊比對）
2. `name` 對應到 `food_catalog` 品項時，用該品項的分類比對分類規則
3. 請求的 `category_ids` 比對分類規則
4. 都查不到：回傳 `estimated_date: null`

同一層有多條規則時取最短天數（days_min）。有 `opened_date` 時只使用「開封後」規則，並從開封日起算；沒有對應的開封規則就往下一層找，不會用未開封規則代替。不使用 AI 估算。

### 回應：新增選填 `tip`

查到規則時：

```json
{
  "success": true,
  "data": {
    "estimated_date": "2026-12-05",
    "basis": "來源：<來源名稱>",
    "tip": "<保存建議（自行改寫，非來源原文）>",
    "warning": "僅供參考，不代表食用安全"
  }
}
```

查不到規則時，與原契約完全相同，**不含 `tip`**：

```json
{
  "success": true,
  "data": {
    "estimated_date": null,
    "basis": "尚無可核驗的保存期限規則，請依產品標示或人工確認",
    "warning": "僅供參考，不代表食用安全"
  }
}
```

用戶端應把 `tip` 視為可能不存在的欄位。規則資料與來源說明見 `docs/shelf_life/SOURCES.md`。

## 到期提醒附保鮮建議：新增選填回應欄位 `tip`

適用端點（只有回應多一個欄位，請求與其他欄位不變；通知的 `message` 文字不變）：

| 端點 | 加在哪裡 |
|------|---------|
| GET /api/v1/notifications | 每一筆通知 |
| PATCH /api/v1/notifications/{id} | 回應的那一筆通知（與 GET 同一個序列化，形狀相同） |
| GET /api/v1/ingredients/expiring | 每一筆食材 |
| GET /api/v1/dashboard | `expiring_items` 的每一筆食材 |

| 欄位 | 型別 | 說明 |
|------|------|------|
| `tip` | string \| null | 該食材的保鮮建議（自行改寫的文字）；查不到規則時為 `null`。上述端點的每一筆**一定有**這個欄位 |

查找方式與 estimate-expiry 相同，差別如下：
- 品名 → 食材的目錄品項（`catalog_id`）所屬分類 → 食材本身的 `category_ids`。
- 依食材的 `storage` 比對；`storage` 為 null 時 `tip` 為 null。
- `opened_date` 有值即視為已開封，優先用開封規則；沒有開封規則時，退回未開封規則的 tip（tip 只是建議，不是日期）。

範例（GET /ingredients/expiring 的一筆）：

```json
{"id": 12, "name": "盒裝豆腐", "storage": "refrigerated", "status": "expiring", "...": "其他欄位不變", "tip": "只適用盒裝豆腐，請以包裝標示為優先；散裝豆腐不適用。"}
```

範例（GET /notifications 的一筆）：

```json
{"id": 5, "ingredient_id": 12, "type": "expiring", "message": "盒裝豆腐 即將到期（效期 2026-12-15）", "read": false, "created_at": "2026-12-14T02:00:00Z", "tip": "只適用盒裝豆腐，請以包裝標示為優先；散裝豆腐不適用。"}
```

查不到規則時為 `"tip": null`。

注意：GET /ingredients、GET /ingredients/{id} 等其他端點**沒有** `tip`。

## POST /api/v1/recipes/recommendations：AI 未設定時改由食譜資料庫推薦

- AI 停用（`AI_ENABLED` 不是 `1`）或缺少設定時，不再回 503，而是從 `recipe_catalog` 產生推薦。回應格式與 AI 推薦完全相同（與 GET /recipes/{id} 一致），仍可接著完成料理、寫入日記。
- AI 已設定時行為不變；AI 呼叫失敗時仍回 503（不退回資料庫）。
- 規則沿用 AI 路徑：過敏／忌口、`allow_missing`、廚具、`primary_ingredient_id`、`difficulty`、`prioritize_expiring`、`count`。另外，catalog 標記的「過敏原:X」也會比對過敏，且至少一項食材要和庫存（NFKC＋casefold）相符才會列入。`low_oil_low_salt` 在資料庫推薦中不影響結果。
- 資料庫推薦的 `warnings` 會多一句「此食譜來自食譜資料庫（非 AI 生成），份量與時間請依實際情況調整。」；catalog 沒有烹調時間時，回應不含 `minutes`（與原本 minutes 為 null 時相同）。
