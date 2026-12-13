# FreshChef AI V1.3.5 Modern Batch 09｜AI／正式資料來源／SMTP

**範圍：服務接線、設定、來源預檢與驗收。** 版本依然 V1.3.5，保留 29 張業務表及原 60 支 API；拍照辨識歷史／圖片／修正資料表擴充留待 V1.3.6。沒有修改原資料庫、原 YAML、Alembic、seed、前後台排版或 Postman 請求。新 CLI 是本機維運工具，不是新增 HTTP API。

## A. 升級（Windows、VS Code）

1. 停止舊 API 及 Vite；Docker PostgreSQL 保留。解壓本 ZIP 到新路徑。
2. 複製原 Modern 的 .env 和 instance（若有），禁止覆蓋密碼/JWT、不重做 seed/create_admin，不執行 docker compose down -v。
3. 在根目錄：

```powershell
docker compose up -d
uv sync
uv run python scripts/check_db.py
uv run python scripts/check_services.py
uv run uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

4. 開新 terminal：`cd frontend`、`npm.cmd install`、`npm.cmd run dev`。前台 http://127.0.0.1:5173/，後台 http://127.0.0.1:5173/admin.html，Swagger http://127.0.0.1:8000/docs。
5. 沒有外部服務仍可操作會員、庫存、家庭、採買和展示報價；AI 會回 503，官方營養未匯入回 503，SMTP 未設定不能寄重設信。原週晚餐使用固定候選及已存在的報價，非 LLM 自由生成。

## B. AI 服務（API-021、036）

使用先前的 OpenAI-compatible Chat Completions 介面；不指定供應商或購買方案。若已有服務，先確認支援文字 JSON、視覺 image_url/base64、多模態及費用、資料用途。只在 .env 本機填設定；先保持 AI_ENABLED=0：

```dotenv
AI_ENABLED=0
AI_BASE_URL=
AI_API_KEY=
AI_TEXT_MODEL=
AI_VISION_MODEL=
AI_TIMEOUT_SECONDS=30
AI_MAX_OUTPUT_TOKENS=4096
AI_TOKEN_LIMIT_FIELD=max_tokens
AI_JSON_MODE=0
```

- AI_BASE_URL 填供應商 API 根路徑（實際服務可能是 /v1；不要加 /chat/completions）。外部須 HTTPS，只有 loopback 可 HTTP；不使用環境代理，不接受 HTTP 轉址。
- AI_TEXT_MODEL / AI_VISION_MODEL 各填該供應商帳號可用模型。只設一種時另一種仍回 503。AI_API_KEY 依供應商實際要求；永遠不放進前端、Git、Postman 或截圖。
- AI_TIMEOUT_SECONDS 控制 socket timeout（1～120 秒，不是請求整體硬期限）；AI_MAX_OUTPUT_TOKENS 128～32768 限制單次請求輸出上限（供應商仍須遵守，不是總成本限制）。
- 若供應商只接受 max_completion_tokens，可改 AI_TOKEN_LIMIT_FIELD；若支援 response_format JSON object，再把 AI_JSON_MODE=1。避免自動 fallback 造成重複計費、重送食材或照片。
- 啟用 AI_ENABLED=1 及設定完成，重啟 API。先執行 `uv run python scripts/check_services.py`；只檢查本機設定，不會外送任何內容。

如你已同意供應商費用、資料處理，再主動執行以下其中一項：

```powershell
uv run python scripts/check_services.py --probe-ai text
uv run python scripts/check_services.py --probe-ai vision
```

這會實際送合成文字或合成小色塊影像，可能產生費用；不是食材辨識準確率測試。不要先傳真實收據、家人姓名或敏感照片。

前台測試：登入，/#5/recognize 上傳已裁切 JPEG/PNG（5 MiB），確認候選、不自動入庫；手動確認食材後才新增。/#8 料理推薦先設定有效期、廚具、家庭飲食限制，人工核對過敏原、步驟與食材，不保證模型答案安全。ocr_records 照既有設計只保存成功辨識結果，不新增原圖／修正紀錄。

## C. 食藥署食品營養成分

原契約指定來源：[食品營養成分資料集 8543](https://data.gov.tw/dataset/8543)，提供機關衛生福利部食品藥物管理署。該頁已核對主要欄位：整合編號、樣品名稱、俗名、內容物描述、分析項、含量單位、每100克含量等；頁面列 CSV 下載連結（https://data.fda.gov.tw/data/opendata/export/20/csv），說明資料量大可能以 ZIP 壓縮。頁面查核日期 2026-12-12。該下載資源在交付環境無法直接取得；沒有實際官方數字或檔案放入本 ZIP。

1. 開官方資料集頁，核對提供機關、版本及使用條款，下載 CSV 或含單一 CSV 的 ZIP，保留原檔。
2. 先不寫入 DB，將路徑與版本（實際資料版本或下載日期）替換為自己的值：

```powershell
uv run python scripts/import_nutrition.py "C:\資料\nutrition.zip" --source-version "實際下載日期" --inspect
```

輸出 SHA256、總列數、有效樣品、每營養素涵蓋筆數、未知分析項、單位不符、缺值/非法數字與略過列。只使用既有契約映射的 7 種分析項，g/mg/kcal 單位對應；未對應與缺值保持 null，不猜測。若覆蓋異常（例如熱量全空），檢查實際官方檔案內容再調整規則；不要直接補數值。

3. 核對檔案與預檢結果，先備份，再匯入：

```powershell
uv run python scripts/import_nutrition.py "C:\資料\nutrition.zip" --source-version "實際下載日期" --expected-sha256 "剛剛預檢顯示的完整64位SHA256"
```

用 SHA256 確保預檢檔案與提交檔案一致（不是來源簽章）。同來源同 ID 更新，其他來源碰撞整批回滾，未出現的舊樣品不刪除。source_version 記錄版本及雜湊。登入後查 /#15 或 GET /nutrition?q=實際樣品名稱；依原契約顯示每100公克、來源、缺值，不提供全日熱量或減重計畫。

## D. 有來源報價（手動維運、非零售商即時 API）

目前 seed 仍是合成展示報價，本包未接入任何零售商資料服務、未爬取價格。管理者 API-063 仍只允許 demo；verified 只能從受信任的維運控制台匯入。本工具驗證格式、時間與唯一鍵，不能證明價格、來源或授權真實性；操作者必須人工核對每筆來源及使用條款。不要使用人工測試/虛構價格當正式資料。

1. 將 `templates/verified_prices.csv` 複製到非 Git 的私有資料夾；模板只有標題，請填實際觀測：
   - store：全聯、家樂福、愛買、大全聯、好市多。
   - product_name：實際商品名稱（80 字內）。
   - price：TWD 每包價格，正數，最多兩位小數；currency 固定 TWD。
   - package_quantity：實際每包數量，正數，最多三位小數；兩個數值都不得超過 999999。unit 是實際單位。
   - source_url：已核對且可公開查看的 HTTPS 網址，不可含帳密、私人資料或臨時憑證。
   - observed_at：實際觀測時間（ISO 8601 含時區，例如格式 YYYY-MM-DDTHH:MM:SS+08:00；不可未來時間）。
   - availability：in_stock、out_of_stock、unknown，無法確認時用 unknown。
2. CSV 以 UTF-8（允許 BOM）保存；最多 5000 筆及 5 MiB；預檢不連線 DB：

```powershell
uv run python scripts/import_verified_prices.py "C:\資料\verified_prices.csv"
```

3. **確認 .env 目標資料庫、已備份且逐筆核對來源**，才使用：

```powershell
uv run python scripts/import_verified_prices.py "C:\資料\verified_prices.csv" --apply --confirm-source
```

交易以資料表鎖序列化，僅對 verified 以 store+product_name+unit+package_quantity 查找。沒有列則新增；更新只接受較新觀測；同時間同內容重送不變；較舊或同時間內容衝突會整批回滾。不刪除其他列、不更新 demo、不更改已保存週計畫。保留輸出 SHA256 與新增/更新/未變更筆數作維運紀錄（DB 未另增匯入紀錄表）。預檢不檢查現存 DB 衝突。更新後前台 /#13 及後台 #prices 查看；來源有標籤但不是現時價格保證。

## E. SMTP 密碼重設（API-004、005）

在 .env 填實際郵件服務設定；不要提供聊天中的密碼：
```dotenv
SMTP_HOST=
SMTP_FROM=
SMTP_PORT=587
SMTP_SECURITY=starttls
SMTP_USER=
SMTP_PASSWORD=
```

依郵件供應商指定設定；若要求隱式 TLS（常用 465），改 SMTP_SECURITY=ssl 並填對應 port。支援有驗證帳密或兩欄皆空的授權 relay；拒絕關閉 TLS、半套帳密與不合法收件資訊。登入依供應商規則，可能需要專用應用程式密碼（不是一般登入密碼）。

`uv run python scripts/check_services.py` 只檢查本機設定。不會寄信。若你已同意寄送一封測試郵件，可填自己的測試信箱：

```powershell
uv run python scripts/check_services.py --send-test-email "你的測試信箱"
```

SMTP 接受信件不代表已收到；開收件匣／垃圾信查核。接著前台忘記密碼，實際重設只可使用自己控制的測試會員；15 分鐘一次性 token，重設完成撤銷舊 session。既有回應不因信箱是否存在而改變；投遞失敗只記錄通用失敗訊息、不輸出 token 或供應商錯誤原文。

## F. 測試結果與限制

本次在交付環境已執行：

| 項目 | 結果 |
|---|---|
| 結構/原契約與 Postman | 5/5 PASS（60/60 路由） |
| Python Pydantic/規則 | 72/72 PASS |
| Batch 08 HTTP 安全標頭 | 2/2 PASS |
| AI／SMTP 測試替身 | 10/10 PASS |
| AI 真的本機 HTTP 測試（合成伺服器、轉址拒絕） | 2/2 PASS |
| verified CSV 規則 | 5/5 PASS |
| 營養覆蓋統計 | 2/2 PASS |
| 前端 Node 純邏輯 | 28/28 PASS |
| Python/TS 語法 | PASS |
| 實機 FastAPI / PG / Vite / TypeScript 完整型別檢查 / 瀏覽器 / GitHub CI | 待驗 |

Python 合計 93 項。新 PG 驗收 tests/test_pg_service_sources.py：驗證 demo 與 verified 隔離、同時間重送、較新更新、較舊整批回滾、公開比價、郵件替身密碼重設、一次性 token、舊登入撤銷；只在隔離測試 DB 啟用（詳 MIGRATION_PLAN.md），尚未執行。原測試持續保留。

本次 uv sync --offline 缺 Alembic cache；npm install --offline 缺 @types/node cache。當前環境也缺完整 SQLAlchemy/Psycopg/Werkzeug/pytest、PostgreSQL/Docker/Vite，不能執行完整 pytest 或 Vite build。請在你的 Windows 開發機執行 Batch 08 驗收腳本與隔離 DB 測試。實際模型、營養原檔、觀測報價、SMTP 帳號、資料移轉與正式部署均未完成，不將測試替身當正式資料。

下一階段 Batch 10：單一 GitHub Repository、版本鎖定、CI／分支及交付整合。無外部發布未經授權。
