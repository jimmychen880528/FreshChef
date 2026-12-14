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
