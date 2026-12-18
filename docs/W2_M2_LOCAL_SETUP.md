# W2 本機 M2 食材辨識

本機基準為 `1afe89b` 的解壓副本。M2 接在原有 API-021 的食材分支，前台、後端、PostgreSQL 及 M2 費用防護在各自的 W2 本機服務執行。

## 測試組員啟動方式

1. 開啟 Docker Desktop。在解壓後包含 `compose.yaml` 的目錄開啟 PowerShell 7，執行下列指令。它會在首次執行時建立獨立的 `.env` 和本機資料庫設定，之後會保留既有值。

   ```powershell
   pwsh -NoProfile -File scripts/start_w2.ps1 -Prepare
   ```

2. 開啟這個目錄下的 `.env`，在 `GEMINI_API_KEY=` 後填入自己的有效 Gemini API Key。AI 食材辨識只需要這一項，不另設 `AI_ENABLED` 或 Neon。Key 只留在該台電腦的後端設定，請勿傳送 `.env` 或貼出 Docker 環境輸出。
3. 啟動網站並等待容器及資料庫初始化完成。

   ```powershell
   pwsh -NoProfile -File scripts/start_w2.ps1
   ```

4. 開啟 [本機 FreshChef](http://127.0.0.1:18181/)，註冊並登入。從「我的冰箱 → 新增食材 → 圖片辨識候選」選擇「食材照片」，上傳最多 5 MiB 的靜態 JPEG／PNG，並勾選同意這張圖交給 Gemini 處理。只使用允許外送的照片。
5. 按「辨識候選」。每種食材各有首選和六個欄位，可展開候選改選。「核對後入庫」會開啟可編輯的表單。確認品名、保存方式及有效日期後，按「儲存食材」才會建立庫存批次。既有包裝效期優先，M3 可在資訊不足時補估。
6. 結束模型測試時將 `GEMINI_API_KEY=` 留空，再跑一次啟動指令，讓 Compose 重新載入後端設定。只想停止網站時可執行下列指令，容器使用的本機資料會保留。

   ```powershell
   docker compose -p freshchef-w2 -f compose.yaml -f compose.full.yaml -f compose.w2.yaml --env-file .env stop
   ```

| 狀況 | 處理方式 |
| --- | --- |
| 網站開不起來 | 檢查 Docker Desktop 是否已就緒，以及本機 `18181`、`18180`、`15482` 是否被其他服務使用。 |
| `503 SERVICE_UNAVAILABLE` | 確認填的是 W2 目錄的 `.env`，並重跑啟動指令。空白 Key 時可繼續手動入庫。 |
| `503 M2_PROVIDER_AUTH` | 確認使用有權存取 Gemini 的 Key，修改後重跑啟動指令。 |
| `429 M2_QUOTA_EXCEEDED` 或 `429 M2_BUDGET_BLOCKED` | 停止上傳，將錯誤代碼交給 VLM 負責人。相同圖片的已送出指紋亦會受本機去重攔截。 |
| `504 M2_TIMEOUT` | 記下發生時間與錯誤，交給 VLM 負責人核對用量。系統不自動重送。 |
| `400 M2_CONSENT_REQUIRED`、`413` 或 `415` | 確認單張外送同意、5 MiB 上限及 JPEG／PNG 檔案格式。 |

## 接線契約

`POST /api/v1/ingredients/recognize?mode=food` 沿用會員 Bearer 認證和 multipart `file`，食材模式另送 `consent=1`。成功回應範例如下。

```json
{
  "success": true,
  "data": {
    "items": [
      {
        "name": "雞蛋",
        "alternatives": ["鴨蛋"],
        "category": "蛋",
        "expiry_date": "2026-12-30",
        "storage_method": "冷藏",
        "shelf_life": "5 天"
      },
      {
        "name": "板豆腐",
        "alternatives": [],
        "category": "豆製品",
        "expiry_date": null,
        "storage_method": null,
        "shelf_life": "4 天"
      }
    ]
  }
}
```

食材回應無信心度及門檻，最多三個名稱含首選，辨識次序沿用交付元件。介面只把缺值顯示為 `-`，原始模型候選、商品名、重量及包裝證據保留於內部。公開分類屬於首選，改選時清除首選分類，讓使用者從既有類別核對或手動選擇。只有唯一且與站上現有名稱一致的分類可以自動帶入資料庫選項。收據模式沿用既有 AI Provider、回應和信心度欄位，設定仍由原本的 `AI_*` 控制。

## 修改紀錄

| 位置 | 變更 |
| --- | --- |
| `backend/main.py`、`backend/recognition.py` | 實例化 M2 並將它接到原有 API-021 食材分支。沿用會員驗證，保存辨識證據，正式入庫仍走既有確認 API。 |
| `backend/m2_host.py`、`backend/m2_usage.py` | 從後端讀 Key、檢查單張授權、轉換供應商錯誤，透過帳本介面在 W2 本機記錄預留及估算。 |
| `frontend/src/recognition.ts`、`frontend/src/inventory.ts` | 顯示六欄及候選、帶入包裝證據、保留人工修正與 M3 缺值補估。 |
| `.env.example`、`compose.full.yaml`、`compose.w2.yaml`、`deploy/api.Dockerfile`、`scripts/start_w2.ps1` | 加入安全停用預設、獨立 W2 Compose、用量磁區和首次啟動設定。 |
| `docs/W2_M2_API.yaml` | Swagger 合併食材、收據的分開回應定義、外送欄位及錯誤狀態。原始 V1.3.5 YAML 保留。 |
| `compose.w2.mock.yaml`、`tests/w2_m2_mock.py`、`tests/w2_m2_smoke.py` | 隔離合成傳輸及端到端測試。Mock override 僅供獨立驗收專案使用。 |

W2 自帶 SQLite 帳本，位於獨立 Docker 磁區 `m2_usage`。它沿用既有預留、估價、去重及異常暫停邏輯。各安裝的本機用量互相獨立，Google 的專案額度仍由 Google 計算。帳本不依賴私人 Neon，也不與研究帳本共用。團隊帳務政策、真實供應商用量及異常解除由 VLM 負責。

## 驗收紀錄

- Windows 上以 Docker 啟動 Python 3.12 主站；獨立 Mock 站以空 PostgreSQL 完成遷移和種子資料載入。另以暫存目錄驗證首次準備，重跑不覆寫 `.env`。
- 主站空 Key 與既有端點合計 21 項檢查通過，含註冊、登入、權限、錯誤圖片、M3 估算與確認入庫、M7 採買補貨與紀錄來源、登出失效。另有專用空 Key 冒煙測試通過。
- Mock API 驗證多食材、六欄缺值、候選順位、辨識後尚無庫存、改選後入庫、收據舊格式、無效 Key、逾時、額度及帳本暫停。瀏覽器驗證會員登入、選圖、查看兩種食材、改選鴨蛋及保留包裝有效日期後儲存。
- 既有 M2 交付回歸 19 項通過，凍結模組 20 項檔案 SHA-256 相符。真實 Gemini 呼叫為 0。

尚待 VLM 驗收有效 Key 下的真實 API-021 辨識、供應商實際回報的用量與帳本結算。現有 M2 類別名稱與正式庫存分類 ID 的完整對照仍待團隊確認。
