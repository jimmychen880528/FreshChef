# 5. 非功能需求（Non-Functional Requirements）

> SRS 第 5 章。需求 ID 與 [PRD §7](../product/PRD.md) 相同，這裡是唯一的詳細出處；PRD §7 為摘要。各功能模組自己的限制（逾時、額度、大小）寫在第 4 章各節的「模組非功能需求與限制」，並引用這裡的 ID，不重複。

**閱讀方式**：「現況與證據」欄記錄實作狀態與檔案；狀態詞沿用 PRD（完成、部分、未做）。含「TBD」的需求代表目標值尚未決定，決策項見[附錄 B](appendix-b-tbd-and-open-issues.md)。

**驗證方式的共通說明**：安全與隔離以 `tests/test_pg_*`（真實 PostgreSQL）驗證；結構與相容性以 `scripts/check_structure.py`、`tests/test_api_snapshot.py`、`tests/test_layering.py` 驗證；部署與可用性以 CI 的 docker-smoke、demo-smoke、backup-restore、browser-e2e 作業驗證；效能與成本目前沒有量測基準。


## 5.1 安全（Security）

| ID | 需求 | 現況與證據 |
|---|---|---|
| NFR-SEC-01 | 會員與管理者憑證分離；JWT 搭配 DB session，可撤銷 | 完成；`backend/kernel/security.py`、`backend/identity/router.py` |
| NFR-SEC-02 | 所有會員資料以 token 中的 user_id 隔離，不信任前端傳入；跨會員複合外鍵 | 完成；DB 設計規格書；`tests/test_pg_*` 跨會員案例 |
| NFR-SEC-03 | 請求上限 8 MiB、影像 5 MiB；回應安全標頭 | 完成；`backend/kernel/http_safety.py`、`backend/intake/infrastructure/image_rules.py` |
| NFR-SEC-04 | 外部 HTTP 呼叫不走系統 proxy、不跟隨轉址、限制回應大小、URL 編碼；來源連結只允許 http(s) | 完成；`backend/integrations/llm/openai_compat.py`、`docs/features/archive/recommendation/ai-recipes-chat.md`「安全與正確性」 |
| NFR-SEC-05 | 前端動態 HTML 一律 escape | 部分：依賴各處手動呼叫 `escape`，約 90 處 innerHTML（`docs/architecture/review-2026-12-24.md` §3.8）；CSP 待評估（K05） |
| NFR-SEC-06 | 限流在多 worker 下仍有效 | 未做：Limiter 為 process 內記憶體（K05） |

## 5.2 隱私（Privacy）

| ID | 需求 | 現況與證據 |
|---|---|---|
| NFR-PRI-01 | 送給 LLM 的資料不含使用者 ID 或姓名；對話原文不存 DB、不寫 log | 完成；`docs/features/archive/recommendation/ai-recipes-chat.md`「資料不外流」、`backend/food_knowledge/domain/diets.py` |
| NFR-PRI-02 | 照片外送前需逐張同意；不保存辨識原圖 | 完成；FR-M2-02、`docs/guides/user-guide.md` |
| NFR-PRI-03 | 秘密只放伺服器環境變數；repo 不含 .env、真實帳密、DB dump | 完成；`docs/operations/known-issues.md`「交付安全核查」 |

## 5.3 效能（Performance）

| ID | 需求 | 現況與證據 |
|---|---|---|
| NFR-PERF-01 | 今日推薦 P95 回應時間 ≤ TBD 秒（規則模式）；LLM 模式另計 | 無基準。本機 Qwen 首次載入約 10～60 秒、之後每次約 2～3 秒，逾時預設 20 秒（`docs/features/archive/recommendation/ai-recipes-chat.md`） |
| NFR-PERF-02 | 即時比價不佔用 API 請求執行緒；結果快取 TTL TBD | 部分：已有 15 分鐘快取與限流，但抓取仍佔用請求執行緒；完整做法是背景工作（`docs/architecture/review-2026-12-24.md` §3.4，假設） |
| NFR-PERF-03 | 同一會員的唯讀請求不互相序列化 | 未做：`authorized()` 每個請求對 users 下 `FOR UPDATE`（`backend/kernel/security.py`） |

## 5.4 可用性與可靠度（Availability）

| ID | 需求 | 現況與證據 |
|---|---|---|
| NFR-AVL-01 | 任何外部服務（Gemini、Ollama、Tavily、TheMealDB、賣場、AMIS、SMTP）不可用時，核心流程（登入、庫存、規則推薦、採買）仍可用 | 完成；各 provider 預設關閉並有回退（`docs/features/archive/recommendation/ai-recipes-chat.md`「沒有安裝 AI 也能完整使用」） |
| NFR-AVL-02 | 容器化部署：read_only、non-root、健康檢查、資料卷持久化；備份與還原可驗證 | 完成程式與 CI job；真實環境驗收待 G04、G07 |
| NFR-AVL-03 | 正式環境可用率目標 TBD | 無基準；本專案目前不含公開上線（G12 另計畫） |

## 5.5 成本（Cost）

| ID | 需求 | 現況與證據 |
|---|---|---|
| NFR-COST-01 | 付費外部 API（Gemini 視覺、Gemini 文字、Tavily）有每會員與全站每日上限，超過回 429 | 部分：Gemini 視覺已有每日上限（FR-M2-08，每會員 20、全站 500）；Gemini 文字與 Tavily 仍未設上限 |
| NFR-COST-02 | 每月外部 API 成本上限 TBD；成本可觀測（每次呼叫記錄 provider 與模型） | 部分：呼叫有記錄模型（commit `b8d924a`），無計費彙總 |

## 5.6 相容性（Compatibility）

| ID | 需求 | 現況與證據 |
|---|---|---|
| NFR-COMP-01 | **不破壞 API V1.3.5 契約**：60 項的 path、method、operationId、必填欄位、錯誤格式 `{"success":false,"error":{code,message}}`、驗證錯誤回 400 不變；新增只能是擴充端點或選填欄位，且須登記於 `docs/api_extensions.md` | 完成；`docs/FreshChef_API_V1.3.5.yaml` SHA256 由 `scripts/check_structure.py` 鎖定，CI 比對 60/60 operationId 與擴充登記；`backend/main.py` |
| NFR-COMP-02 | 環境變數名稱只新增別名、不改名；DB 欄位值（`RecipeCatalog.source`、`prompt_version`）不改 | 現行約束（`docs/architecture/review-2026-12-24.md` §5.4 C13） |
| NFR-COMP-03 | 前端支援桌面與手機直向、橫向、極窄視窗；Node 22 | 部分：M2 頁面以 Chromium 模擬驗收；原生手機相機未測（`docs/features/archive/photo-intake/overview.md`） |

## 5.7 可觀測性（Observability）

| ID | 需求 | 現況與證據 |
|---|---|---|
| NFR-OBS-01 | 每個回應帶 `X-Request-ID`；log 不記 request body、密碼、token、prompt | 完成；`backend/kernel/observability.py`、`backend/main.py` |

## 5.8 資料授權（Data Licensing）

| ID | 需求 | 現況與證據 |
|---|---|---|
| NFR-DATA-01 | 第三方資料（食藥署、農業部、FoodKeeper、TheMealDB、政府食譜教材、Wikimedia 圖）在公開上線前確認授權並顯名 | 部分：來源已記錄，多項標「上線前待確認」 |

## 5.9 品質屬性的取捨

| 屬性 | 取捨 |
|---|---|
| 安全優先於推薦數量 | 過敏、忌口的比對採「只會更嚴」；寧可少推薦，也不放過可能含禁忌食材的食譜（FR-M4-03、FR-M4-06） |
| 可用性優先於 AI 功能 | 所有 AI 路徑都有規則降級；AI 設定缺漏不得讓推薦回 503（FR-M4-01、NFR-AVL-01） |
| 契約相容優先於介面整潔 | 即使內部已重構，也不改 V1.3.5 契約的 path、operationId 與錯誤格式（NFR-COMP-01） |
| 成本控制 | 付費外部 API 以每日額度與快取限制（NFR-COST-01、FR-M2-08） |
