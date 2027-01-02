# 3. 外部介面需求（External Interface Requirements）

> SRS 第 3 章：系統與使用者、其他軟體之間的介面。每個介面的行為需求放在第 4 章對應的功能需求；本章只列介面清單與共通規則。

## 3.1 使用者介面

前端是 Vite 與 TypeScript 的單頁應用，以 hash 路由 `#<頁碼>` 切換頁面。需求中的「UI 欄」使用這些頁碼（UI-001 對應 `#1`，依此類推）。頁面標題取自 `frontend/src/member.ts`。

| 頁碼 | 頁面 | 需要登入 | 主要對應的需求模組 |
|---|---|---|---|
| 1 | 登入 | 否 | M1 |
| 2 | 會員註冊 | 否 | M1 |
| forgot、reset | 忘記密碼、重設密碼 | 否 | M1 |
| 3 | 首頁總覽 | 是 | M3 |
| 4 | 我的冰箱 | 是 | M3 |
| 5 | 食材登記（含 `#5/recognize` 拍照辨識） | 是 | M2、M3 |
| 6 | 食材詳細資料 | 是 | M3 |
| 7 | 我的廚具 | 是 | M1 |
| 8 | 智慧料理推薦（含 `#8/catalog` 食譜庫） | 是 | M4、M5 |
| 9 | 料理推薦結果 | 是 | M4 |
| 10 | 料理詳細頁 | 是 | M4、M5 |
| 11 | 料理完成確認 | 是 | M4 |
| 12 | 採買清單 | 是 | M7 |
| 13 | 賣場比價 | 是 | M7 |
| 14 | 商品詳細資訊 | 是 | M7 |
| 15 | 健康專區（營養查詢） | 是 | 營養 |
| 16 | 一週食譜規劃 | 是 | M6、M5 |
| 17 | 一週食材採買 | 是 | M6、M7 |
| 18 | 效期通知中心 | 是 | M1 |
| 19 | 家庭成員管理 | 是 | M1 |
| 20 | 個人資料設定 | 是 | M1 |
| 21 | 料理日記 | 是 | M4、M5 |
| 22 | AI 料理 Q 版生成 | — | 未實作（暫緩至 V1.3.6，PRD §3.2） |
| 23 | 管理者後台（獨立入口，含 login、members、logs、categories、tools、prices、status） | 管理者 | 後台 |

**介面共通需求**

| 編號 | 需求 |
|---|---|
| EIR-UI-01 | 前端應支援桌面與手機，含直向、橫向與極窄視窗（NFR-COMP-03）。 |
| EIR-UI-02 | 前端應以 `sessionStorage` 保存會員 token，收到 401 或 403 時清除；管理者與會員使用各自的 token，不得混用。 |
| EIR-UI-03 | 前端動態產生的 HTML 應 escape 後再輸出（NFR-SEC-05；目前為部分達成，見該需求）。 |
| EIR-UI-04 | 辨識中、查價中等等待狀態應顯示進度，失敗時顯示可理解的訊息並保留使用者已輸入的資料。 |
| EIR-UI-05 | 頁面不得載入模擬資料來冒充真實結果；尚未遷移的頁面顯示「此模組尚未遷移到 Modern 版本」。 |

驗證：瀏覽器 E2E 共 15 項（`scripts/run_browser_e2e.py --profile fixture`，案例清單見[營運文件 e2e](../operations/e2e.md)）。

## 3.2 軟體介面：FreshChef API

| 項目 | 規定 |
|---|---|
| 協定 | HTTP／JSON，前綴 `/api/v1` |
| 契約 | 原 V1.3.5 的 60 項有效 API（[契約檔](../FreshChef_API_V1.3.5.yaml)）；擴充端點與選填欄位見 [API 擴充說明](../api_extensions.md)；端點與程式位置的對照見[端點目錄](../api/endpoint-catalog.md) |
| 認證 | `Authorization: Bearer <JWT>`；會員與管理者角色分離；JWT 需在資料庫找到未撤銷、未過期的 session（FR-M1-02、FR-AD-01、NFR-SEC-01） |
| 回應格式 | 成功 `{"success":true,"data":…}`；失敗 `{"success":false,"error":{"code":…,"message":…}}`；驗證錯誤回 400（NFR-COMP-01） |
| 追蹤 | 每個回應帶 `X-Request-ID`（NFR-OBS-01） |
| 大小上限 | 請求 8 MiB、影像 5 MiB（NFR-SEC-03） |
| 相容性 | 不得變更既有 path、method、operationId 與必填欄位；新增只能是擴充端點或選填欄位（NFR-COMP-01）；由 `scripts/check_structure.py` 與 `tests/test_api_snapshot.py` 檢查 |

各端點的方法、路徑、狀態碼與錯誤碼，列在第 4 章各節的「介面需求」。

## 3.3 軟體介面：外部服務

所有外部服務皆為可選，預設關閉或可缺席；不可用時須降級而不是讓核心流程失敗（NFR-AVL-01）。環境變數與設定步驟見[外部服務](../operations/external-services.md)。

| 服務 | 用途 | 啟用條件 | 逾時 | 降級方式 | 使用的需求 |
|---|---|---|---|---|---|
| Gemini 視覺（`M2_GEMINI_MODEL`） | 照片與收據辨識候選 | `GEMINI_API_KEY` 與合法模型名稱；會員逐張同意 | socket 90 秒 | 無辨識；會員可手動新增 | FR-M2-01、02、07、08 |
| Gemini 文字（`GEMINI_LLM_MODEL`，最多 3 個） | 需求解析、推薦排序、翻譯、週菜單排程 | `GEMINI_LLM_ENABLED=1` 與金鑰 | 預設 15 秒（1～120） | 下一個型號，再到 Ollama，最後規則 | FR-M4-04、05、FR-M6-09 |
| Ollama（`OLLAMA_BASE_URL`、`OLLAMA_MODEL`） | 地端 LLM 備援、網頁食譜整理備援 | 兩個環境變數皆設定 | 預設 20 秒（1～120） | 規則 | FR-M4-04、09 |
| Tavily 加 Gemini 整理 | 食譜庫不足時上網找食譜 | `WEB_RECIPES_ENABLED=1`、`TAVILY_API_KEY` 與至少一個 LLM | 預設 25 秒（5～60） | 只用食譜庫 | FR-M4-09 |
| TheMealDB | 英文外部食譜 | `MEALDB_ENABLED=1`，且家中沒有任何過敏、忌口或不喜歡 | 預設 4 秒（1～15） | 食譜庫 | FR-M4-10 |
| 五家賣場網站 | 即時比價 | 永遠可用 | 每連線 10 秒，整體 20 秒；好市多瀏覽器啟動 6 秒、頁面 9.5 秒 | 該賣場視為無商品 | FR-M7-04 |
| AMIS 批發行情 | 週菜單蔬菜價補充 | `M6_MARKET_CACHE` 刷新 | 10 秒 | 沿用舊快取 | FR-M6-04 |
| SMTP | 密碼重設信 | `SMTP_HOST`、`SMTP_FROM` 等 | 10 秒 | 無（未設定時忘記密碼回 500，見 PRD Q9） | FR-M1-04 |

逾時、降級與成本數據引自[系統設計 05 外部整合](../architecture/system-design/05-integrations-security-ops.md)；若兩者不一致以程式為準。

**共通需求**

| 編號 | 需求 |
|---|---|
| EIR-SW-01 | 對外 HTTP 呼叫應不走系統 proxy、不跟隨轉址（既有例外見系統設計 05）、限制回應大小並對 URL 編碼；來源連結只允許 http 或 https（NFR-SEC-04）。 |
| EIR-SW-02 | 送給 LLM 的資料不得含使用者 ID 或姓名；對話原文不得存入資料庫或寫入 log（NFR-PRI-01）。 |
| EIR-SW-03 | 需付費的外部 API 應有每會員與全站每日上限，超過回 429（NFR-COST-01；目前只有 Gemini 視覺達成）。 |
| EIR-SW-04 | 外部服務失敗不得以假資料取代；未設定時應回明確的 503 或降級為規則結果，不得造假（FR-M2-07、FR-M4-01）。 |

## 3.4 資料介面

| 項目 | 規定 |
|---|---|
| 資料庫 | PostgreSQL 16；結構由 Alembic migration 管理，ERD 與欄位見[資料字典](../database/erd-and-dictionary.md) |
| 匯入腳本 | 官方食譜（`scripts/import_official_recipes.py`）、自編食譜庫（`scripts/import_recipe_library.py`）、營養資料（`scripts/import_nutrition.py`，支援 `--inspect`）、verified 報價（`scripts/import_verified_prices.py`）、種子資料（`scripts/seed.py`） |
| 靜態資料檔 | `backend/data/storage_rules.json`（保存規則）、分類詞表與同義詞表（隨程式版本管理） |
| 備份與還原 | 見[安全與備份](../operations/security-backup.md)；CI 有 backup-restore 作業 |

## 3.5 通訊介面

| 項目 | 規定 |
|---|---|
| 對外埠 | Docker 模式由 `DOCKER_WEB_PORT`、`DOCKER_API_PORT` 設定；資料庫埠由 `POSTGRES_PORT` 設定 |
| 反向代理 | 前端由 nginx 提供並代理 `/api`；後端以 `--no-proxy-headers` 啟動，代理後的來源 IP 判斷限制見系統設計 05 §10.2 |
| TLS | 由部署環境（雲端 ingress 或外部代理）終止；本專案目前不含公開上線（NFR-AVL-03） |
