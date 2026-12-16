# M2 食材辨識模組

**Food Recognition Engine · Google Gemini**

本封裝供 FreshChef 團隊後端審閱與接入。交付位置為 `backend/m2/`，API-021 對照基準為團隊提交 `62100eda03e8e8d52268441ed99cb12770cc6186`。

## 功能與責任

M2 從單張 JPEG／PNG 辨識一項或多項食材。每個食材群組保留一個首選及最多兩個備選，供使用者在確認前改選或手動修正。模組對各候選獨立做名稱正規化、同義詞去重及分類映射，並從包裝擷取商品名稱、重量、有效日期、保存方式及保存期限。前處理沿用 Pillow。

本次交付包含 Gemini 核心、食材 Adapter、API-021 食材轉接與本機 Mock。團隊宿主的會員授權、路由掛載、證據儲存、正式主檔與前端契約仍待接線。M3 負責保存建議、效期估算、保存期限起算與確認後入庫。庫存批次寫入及食譜推薦各由其宿主模組負責。

## API-021

| 項目 | 規格 |
| --- | --- |
| 路徑 | `POST /api/v1/ingredients/recognize` |
| 認證 | `Authorization: Bearer <會員憑證>`，由團隊宿主驗證 |
| 請求 | `multipart/form-data`，單一 `file` |
| 辨識模式 | query `mode=food`，省略時預設為 `food`。`mode=receipt` 交由團隊原收據流程。 |
| 圖片 | 靜態 JPEG／PNG，單檔上限 5 MiB、最多 2,000 萬像素 |

以下 JSON 使用合成範例。HTTP 200 表示辨識流程成功，使用者可再確認候選。

**單一食材**

```json
{
  "success": true,
  "data": {
    "items": [
      {
        "name": "牛番茄",
        "alternatives": ["番茄"],
        "category": "蔬菜",
        "expiry_date": "2026-12-15",
        "storage_method": null,
        "shelf_life": null
      }
    ]
  }
}
```

**多項食材**

```json
{
  "success": true,
  "data": {
    "items": [
      {
        "name": "嫩豆腐",
        "alternatives": ["板豆腐"],
        "category": "豆製品",
        "expiry_date": null,
        "storage_method": "須冷藏",
        "shelf_life": "5 天"
      },
      {
        "name": "空心菜",
        "alternatives": ["青江菜", "青菜"],
        "category": "蔬菜",
        "expiry_date": null,
        "storage_method": null,
        "shelf_life": null
      }
    ]
  }
}
```

**無辨識結果（HTTP 200）**

```json
{
  "success": true,
  "data": {"items": []}
}
```

**辨識服務失敗（HTTP 503）**

```json
{
  "success": false,
  "error": {
    "code": "SERVICE_UNAVAILABLE",
    "message": "AI 服務尚未設定或暫時無法使用"
  }
}
```

| HTTP | 食材分支情況 |
| --- | --- |
| 400 | 請求格式、mode、multipart 欄位或空檔案不符。 |
| 401／403 | 由宿主會員驗證與有效會話查核回傳。 |
| 413 | 檔案、請求總大小或像素超限。 |
| 415 | 檔案毀損、為多影格或格式不支援。 |
| 503 | 服務停用或設定不足、外送授權拒絕、帳本拒絕、上游失敗或輸出不合規。 |

### 六個對外欄位

| 欄位 | 中文名稱 | 缺值與處理 |
| --- | --- | --- |
| `name` | 食材名稱 | 無有效名稱時不建立正常項目。現行投影可用 `null` 保留待人工辨識的群組，須補有效名稱後才可入庫。 |
| `alternatives` | 候選名稱 | 無備選時為 `[]`。未能正規化的候選位置可為 `null`，畫面應略過該選項。 |
| `category` | 食材分類 | `null` |
| `expiry_date` | 有效日期 | `null` |
| `storage_method` | 保存方式 | `null` |
| `shelf_life` | 保存期限 | `null` |

食材回應不提供 `confidence` 或分數門檻。首選與備選各自正規化、分類，包裝品名保留為證據。公開投影對同組相同顯示名保留最早順位，不補造候選；不同食材群組各自保留。完整、合法且無歧義的日期統一為 `YYYY-MM-DD`，例如 `2026/12/15` → `2026-12-15`。明示民國紀年可轉換；不完整、非法或有歧義的日期維持 `null`。保存方式與保存期限沿用包裝原文，缺乏證據時維持 `null`。商品名稱、重量、日期原文與原始候選順位留在伺服器證據。

## 前端串接

- 預設顯示首選。按下「不是」才展開有效備選，並允許手動修改。
- 改選時依該候選更新分類，手動修改時依團隊主檔或人工分類更新。`category` 是首選的分類顯示名，其他候選的分類如何交給前端仍待團隊協議。
- 畫面缺值顯示 `-`，API 保留 `null` 或 `[]`。名稱未確認時引導手動補登，使用者確認後才交由既有入庫流程寫入。
- 本機 Mock 與已驗收的測試頁僅供參考，正式前端可沿用自己的元件與互動。

## ERD 與跨模組對接

| 對外欄位 | 宿主對應及寫入時點 |
| --- | --- |
| `name` | 人工確認後可寫入 `ingredients.name`。唯一且有效的主檔比對可經 `ingredients.catalog_id` 關聯 `food_catalog.id`。 |
| `alternatives` | 候選屬辨識證據，可由宿主保存於會員所屬的 `ocr_records.result_json`。 |
| `category` | 回分類顯示名。正式 `food_categories.id` 與 `food_catalog_categories`／`ingredient_categories` 關聯仍待資料庫窗口確認。 |
| `expiry_date` | 包裝效期候選可在人工確認後對應 `ingredients.expiry_date`，另以 `expiry_source` 記來源。 |
| `storage_method` | 包裝原文。確認並映射受控值後才可填入 `ingredients.storage`。 |
| `shelf_life` | 現行 `ingredients` 無對應獨立欄位，包裝期限留作辨識證據。如何起算及補全由 M3 協議。 |

顯示名稱和基本食材映射各有用途。例如「牛番茄」保留可辨識的品種，基本食材可映射到「番茄」；「蒜頭／大蒜」可對外顯示為「大蒜」，而基本主檔查詢仍用「蒜頭」。顯示名或分類命中時仍須經宿主查詢取得正式 ID。無正式對應或有歧義時保留待確認。 [團隊 ERD 對應 SQL](../../database/001_schema.sql)

## 安裝、Mock 與宿主接線

從團隊儲存庫根目錄，以 Python 3.12 建立獨立環境，或沿用版本相同的團隊鎖定依賴。計有 FastAPI、Starlette、Pillow、python-multipart，Mock 與測試另用 Uvicorn、httpx。

```powershell
py -3.12 -m venv .venv-m2
& ./.venv-m2/Scripts/python.exe -m pip install -r backend/m2/requirements-test.txt
& ./.venv-m2/Scripts/python.exe -B -m unittest backend.m2.tests.test_delivery
& ./.venv-m2/Scripts/python.exe -B -m uvicorn backend.m2.tests.mock_host:app --host 127.0.0.1 --port 8790
```

另開終端，將 `photo.png` 換成可用的**本機合成測試圖**。

```powershell
curl.exe -X POST "http://127.0.0.1:8790/api/v1/ingredients/recognize?mode=food" -H "Authorization: Bearer m2-mock-member" -F "file=@photo.png;type=image/png"
```

`m2-mock-member` 是 Mock 使用的合成憑證。正式宿主可從 `backend.m2.team_recognition` 匯入 `FoodRecognitionService` 與 `process_food`，保留既有 `backend/recognition.py` 的上傳解析、會員驗證及單一路由。接入位置為 `process(claims, raw, mode)` 第一次查核 `authorized(claims)` 後、舊流程 `clean_image(raw)` 前，讓食材分支收到原圖並維持單次 Pillow 重編碼。

```python
from backend.m2.team_recognition import FoodRecognitionService, process_food

food_service = FoodRecognitionService()  # Gemini 預設停用

# 在宿主 process() 驗證會員會話後分派食材，後續保留原收據流程。
if mode == "food":
    return process_food(
        claims, raw, recognize_food=food_service, save_evidence=save_m2_evidence
    )
```

宿主實作 `save_m2_evidence` 時，應確認證據形狀、存續時間與讀者，在寫入前重新查核會員會話。正式食材分支同步六欄位後使用 M2 驗證與投影；現行要求數值信心度的驗證器保留給收據。採既有路由時直接接 `process_food`；選擇 `create_router` 時須取代舊掛載，維持全站一份 API-021。

## Gemini 設定與用量管理

| 項目 | 封裝現況與接入責任 |
| --- | --- |
| **API Key 與更換** | 已實作 `FoodRecognitionService(api_key=...)` 參數注入，封裝本身不讀取任何環境變數。`GEMINI_API_KEY` 是既有 VLM／W1 宿主讀取的實際名稱，團隊主庫現有通用 Provider 則使用 `AI_API_KEY`。M2 的正式宿主需與 VLM 確認沿用 `GEMINI_API_KEY` 並在初始化時注入，該接線尚未完成。換 Key 由 VLM 先更新後端秘密設定，依宿主流程重載或重啟服務，再由 VLM 驗證。前端、Git 和對外 API 均不承載金鑰。 |
| **啟用與停用** | `FoodRecognitionService(enabled=False)` 是封裝預設。正式啟用時由宿主注入 `enabled=True`、`api_key`、會員與原圖綁定的 `authorize(member, digest)`、`ledger` 及 `transport`。可另注入唯讀 `lookup_catalog`。停用時設回 `False` 並重新載入宿主設定。隨附的 `settings.example.toml` 只是宿主範例，封裝不自動讀取。 |
| **模型設定** | 封裝的請求模型固定為 `gemini-3.5-flash`，使用既有 Prompt／Schema、Thinking `LOW`、`maxOutputTokens=2048` 與 90 秒 HTTP 逾時。現行封裝無模型環境變數或執行時覆寫介面。`modelVersion` 另從供應商回應取得。模型或設定的變更由 VLM 評估並驗收。 |
| **每日呼叫數與費用上限** | 核心已實作外送前授權、以請求指紋預留、一次傳輸與不自動重試。每日呼叫上限、金額上限、跨程序去重、保留額度及計價規則由宿主注入的正式帳本執行。本包沒有每日計數器、內建金額上限或供團隊直接調整的額度變數，正式數值及重置時區仍待協議。`2048` 是單次請求輸出上限。 |
| **超限、無效 Key 與停用** | 對合法上傳，停用、缺 Key 或必要接點不足時，會在外送前回 HTTP 503 `SERVICE_UNAVAILABLE`。帳本超限可拋 `ReservationDenied`，核心記為 `budget_blocked`、不外送，API 同樣回 503。若 Key 無效或權限不足而被 Gemini 拒絕，核心記錄上游 HTTP 狀態及供應商錯誤，再交帳本結算，食材 API 回同一個 503 錯誤信封。上游 429 在核心記為 `quota_exceeded`，食材 API 也回 503。上游狀態不映射成會員登入使用的 401／403。 |
| **Token 與費用紀錄** | 核心從 Gemini `usageMetadata` 讀取輸入、輸出、思考與總 Token，缺值維持 `null`。結算接點收到請求 ID、狀態、上游 HTTP、模型回報版本、完成原因、Token、通用錯誤與往返耗時。帳本可將結算結果回填核心報告 `cost`；費用金額由正式帳本計算及保存。公開六欄與目前的 `save_evidence` 辨識證據不提供 Token／費用查詢，應由有權限的維運者查閱宿主帳本。 |

### 正式帳本接入

宿主需提供符合 `Ledger` 協定的物件。核心以 `reserve(request_id, fingerprint, channel, retry=False)` 在送出前要求原子預留，拒絕或帳本異常時停止外送。`channel` 現行固定為 `verification`。傳輸結束後呼叫 `settle(request_id, report)`，帳本未取得用量時應依自身政策保守結算。結算異常由宿主按請求 ID 核對，核心不自動重送。宿主需指定唯一帳本、存取權限與預留／結算策略。封裝不載入 Neon、Psycopg 或任何私人 DSN，安裝與合成 Mock 無須連線資料庫。 [帳本協定與用量解析](gemini_e_core.py) · [宿主服務注入](team_recognition.py)

### 不含金鑰的設定範例

以下為建議宿主環境接線，實際需由宿主讀取並轉成 `enabled`、`api_key`。第一行是團隊設定名稱提案，第二行沿用 VLM／W1 的既有名稱。範例維持停用。

```dotenv
M2_GEMINI_ENABLED=0
GEMINI_API_KEY=<VLM服務端秘密占位值>
```

執行前節的 `backend.m2.tests.mock_host:app` 和合成 `file` 請求即可試接。Mock 走本機合成回覆，離線測試則注入替代傳輸與替代帳本，兩者皆無真實金鑰、外送或費用。正式測試與金鑰或帳本設定由 VLM 窗口負責。

## 交付檔案

| 檔案 | 職責 |
| --- | --- |
| `__init__.py`、`team_recognition.py` | 套件入口、API-021 轉接、限制、注入服務與內部證據。 |
| `gemini_e_core.py`、`gemini_e_assets/`、`camera_image.py` | Google Gemini 核心、凍結 Prompt／Schema、Pillow 前處理。 |
| `intake_adapter.py`、`intake_projection.py`、`intake_names.py`、`name_specs.py`、`ingredient_classification.py` | 候選、日期、公開投影、名稱及分類 v1。 |
| `data/ingredients.json`、`data/name_mappings.json` | 53 筆食材候選、391 筆執行用映射。 |
| `requirements.txt`、`requirements-test.txt`、`settings.example.toml` | 依賴與宿主停用設定範例。 |
| `tests/`、`README.md`、`MANIFEST.sha256` | 合成 Mock、離線測試、交接及 SHA-256 清單。 |

公開交付僅含白名單內的程式、凍結資產、執行用詞表、合成測資及文件。

核對 SHA-256 時請使用 Git 提交中的原始檔案位元組。若 Windows checkout 自動把未指定換行的文字檔轉為 CRLF，請在獨立 checkout 使用 `core.autocrlf=false` 與 `core.eol=lf`，維持凍結資產與清單一致。

## 驗收紀錄

| 項目 | 結果 |
| --- | --- |
| 正式交付測試 | 19 項離線通過，含驗證器、Mock API、六欄、候選去重、日期、收據委派、證據隔離及上游失敗。 |
| 專案回歸 | 95 項通過，2 項 Flask 範例因測試環境未安裝 Flask 而跳過。 |
| 私有歷史回放 | 52 筆既有回覆、83 組、110 個原始候選。離線驗證日期、候選獨立處理、同義詞去重及內部證據保存。 |
| 正式封裝的真實 Gemini 回歸 | 先前從本機宿主實測 5/5，Gemini 與 API 均回 HTTP 200。這批是在最後兩項 Adapter 修正（日期正規化、候選獨立處理／公開去重）之前執行。修正後驗收以離線回放為準。 |
| 乾淨環境 | 獨立 Windows Python 3.12.10 安裝、`pip check` 和 loopback Mock 通過。 |
| 基本實機 | 依既有使用者驗收，Windows、Android、iOS 通過。iOS 拍照約 7 秒多、相簿約 3 秒多，為既有約略觀測。 |
| 檔案指紋 | `MANIFEST.sha256` 核對 20 個交付檔案，清單本身另計。 |

本次 Git 交付使用合成資料離線驗收，Gemini 額度用量為 0。團隊正式宿主與資料庫、裝置及模型部署的聯合驗收待安排。

## 待確認事項

| 事項 | 協調對象 |
| --- | --- |
| API-021 食材分支接線 | 後端、M2 |
| 移除食材信心度驗證及保留收據行為 | 後端 |
| OpenAPI 契約同步 | 契約負責人 |
| 六欄位與候選互動 | UI／UX、前端 |
| 正式分類 ID 與主檔 | 資料庫、M2 |
| 保存方式格式 | M3 |
| 保存期限起算與缺值補全 | M3 |
| 食材名稱比對 | 食譜負責人 |
| 會員辨識證據保存權限 | 後端 |
| M3 共用檔案及合併順序 | 整合負責人 |

真實模型、服務端金鑰、外送授權與帳本啟用由 VLM 窗口處理。
