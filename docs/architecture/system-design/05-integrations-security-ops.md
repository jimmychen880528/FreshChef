# 05 外部整合、安全與營運

> 範圍：§9–§12

本篇說明外部依賴、安全、可觀測性，以及擴展到多副本前必須處理的限制。各服務的設定見 [外部服務](../../operations/external-services.md)，備份見 [安全與備份](../../operations/security-backup.md)，監控見 [可觀測性](../../operations/observability.md)。

上一份：[04 部署與資料模型](04-deployment-and-data-model.md)　｜　[回索引](../system-design.md)　｜　下一份：[06 架構決策紀錄](06-adr.md)

---

## 9. 外部依賴

**表：外部依賴矩陣**

| 依賴 | 用途 | 啟用條件 | Timeout | Fallback | 成本 | 失敗模式 | 證據 |
|---|---|---|---|---|---|---|---|
| Gemini 視覺（`M2_GEMINI_MODEL`） | 拍照或收據辨識候選 | `GEMINI_API_KEY` 與合法模型名稱 | socket 90s | 無；會員可手動新增 | 依 Google 計費；每會員每日 20 次、全站每日 500 次上限（`M2_DAILY_USER_LIMIT`、`M2_DAILY_GLOBAL_LIMIT`，呼叫前預留且失敗不退回） | 429 `M2_QUOTA_EXCEEDED`、503 `M2_PROVIDER_AUTH` 或 `SERVICE_UNAVAILABLE`、504 `M2_TIMEOUT` | `backend/intake/infrastructure/m2_acl.py`、`backend/m2/gemini_e_core.py`、`backend/intake/infrastructure/quota.py` |
| Gemini 文字 LLM（`GEMINI_LLM_MODEL`，最多 3 個） | 需求解析、推薦排序、翻譯、週菜單排程 | `GEMINI_LLM_ENABLED=1` 與金鑰 | 預設 15s（1–120） | 下一個型號，再到 Ollama，最後規則；429/503/逾時冷卻 300s | 依 Google 計費，無上限 | 會員照樣拿到規則結果，`ranked_by` 標規則 | `backend/integrations/llm/client.py` |
| Ollama（`OLLAMA_BASE_URL`、`OLLAMA_MODEL`） | 地端 LLM 備援、網頁食譜整理備援 | 兩個 env 皆設定 | 預設 20s（1–120），首次載入可能超時 | 規則 | 本機 GPU | 同上 | `backend/integrations/llm/client.py` |
| Tavily + Gemini 整理 | 網路食譜搜尋與結構化 | `WEB_RECIPES_ENABLED=1`、`TAVILY_API_KEY`、Gemini 或 Ollama 至少一個 | 預設 25s（夾在 5–60） | 只用食譜庫；結果在程序內快取 600s、64 筆 | Tavily 與 Gemini 計費 | 回空清單，note 說明 | `backend/recipes/infrastructure/web_recipes.py` |
| TheMealDB | 英文外部食譜 | `MEALDB_ENABLED=1`，且家中**沒有任何**過敏或忌口 | 預設 4s（1–15） | 食譜庫 | 免費 key `1` | 回空清單 | `backend/recipes/infrastructure/mealdb_source.py`、`backend/recipes/interface/router.py` |
| 5 家賣場網站 | 即時比價、週菜單報價快取 | 永遠可用（M7）；M6 需 `M6_MARKET_CACHE` | 每連線 10s，整體等 20s；好市多 Chromium launch 6s、頁面 9.5s | 賣場失敗視為無商品；M6 沿用 24 小時內快取 | 免費；有被封鎖或改版風險 | 結果少一家；例外被吞掉沒有 log（M7 路徑） | `backend/pricing/infrastructure/live_markets.py` |
| AMIS 批發行情 | 週菜單蔬菜價補充 | M6 快取刷新 | httpx 10s，**follow_redirects=True** | 沿用舊 `amis.json` | 免費 | 刷新失敗記 `log.exception` | `backend/pricing/infrastructure/amis.py`、`backend/pricing/infrastructure/price_cache.py` |
| SMTP | 密碼重設信 | `SMTP_HOST`、`SMTP_FROM` 等 | 10s，同步在請求內 | 無 | 依供應商 | 未設定時 forgot-password 對所有帳號一律回 500；寄送失敗只記通用錯誤 | `backend/integrations/mail/smtp.py`、`backend/identity/router.py` |
| OpenAI-compatible（`AI_*`） | 歷史通道，目前只剩設定檢查與 CLI 探測 | `AI_ENABLED=1` | 預設 30s（1–120） | 回 503，不造假 | 依供應商 | — | `backend/integrations/llm/openai_compat.py`、`backend/ops/router.py` |

**組態傳遞**：`compose.full.yaml` 的 api 服務已傳入 `GEMINI_LLM_*`、`OLLAMA_*`、`TAVILY_API_KEY`、`WEB_RECIPES_*`、`MEALDB_*`（`compose.full.yaml:46-64`，自 `9461c77`；`d7d56db` 時沒有傳入，Docker 模式下這些功能是靜默關閉）。預設值仍是關閉（`GEMINI_LLM_ENABLED`、`WEB_RECIPES_ENABLED`、`MEALDB_ENABLED` 預設 0），而且映像不含 `.env`（`backend/kernel/db.py` 的 `load_dotenv` 在容器內讀不到檔案），所以要在啟動 compose 的環境或專案 `.env`（由 compose 讀取）明確開啟，否則 Docker 模式仍只有規則推薦。

---

## 10. 安全

### 10.1 認證模型

這張圖回答：登入、驗證 token 與登出各自對 DB 做了什麼。

```mermaid
sequenceDiagram
  participant C as Client
  participant A as auth router
  participant S as security
  participant PG as PostgreSQL
  C->>A: POST /auth/login
  A->>A: Limiter 同 email 10 次每分鐘, 同 IP 50 次每分鐘
  A->>PG: SELECT users FOR UPDATE, 不存在時以 DUMMY_HASH 比對防計時
  A->>S: issue role=user
  S->>PG: INSERT user_sessions token_hash=SHA-256 JWT, expires_at=now+3600s
  S-->>C: access_token HS256, iss freshchef-api, aud freshchef-user, jti
  C->>S: 之後每個請求 Bearer token
  S->>S: require 驗簽, 必填 sub role jti iat exp iss aud, aud 必須等於 freshchef 加 role
  S->>PG: authorized FOR UPDATE principal, 查 session 未撤銷且未過期
  C->>A: POST /auth/logout
  A->>PG: user_sessions.revoked_at=now
```

**表：認證與 session 控制**

| 控制 | 內容 | 證據 |
|---|---|---|
| Token | HS256，TTL 3600 秒，`JWT_SECRET_KEY` 至少 32 bytes，否則 500 | `backend/kernel/security.py` |
| 雙重驗證 | JWT 驗簽後，還要在 DB 找到未撤銷、未過期且 hash 相符的 session，所以登出與重設密碼能立即讓 token 失效 | `backend/kernel/security.py`、`backend/identity/service.py` |
| 角色分離 | `user` 與 `admin` 用不同的表、不同的 audience；角色不符回 403 | `backend/kernel/security.py` |
| 密碼 | Werkzeug `generate_password_hash`；帳號不存在時用 `DUMMY_HASH` 比對，避免從回應時間推測帳號 | `backend/identity/router.py` |
| 防帳號列舉 | forgot-password 不論帳號是否存在都回同一句話 | `backend/identity/router.py` |
| 重設密碼 | 一次性 token，15 分鐘；成功後撤銷所有 session 與其他重設 token | `backend/identity/router.py` |
| 前端 token | `sessionStorage`，401/403 時清除 | `frontend/src/api.ts:12-16,39` |

### 10.2 Rate limit

`Limiter` 是程序內的滑動視窗（最多 10000 個 bucket），位於 `backend/kernel/ratelimit.py`（`d7d56db` 時在 `backend/identity/router.py`），用在 `login`、`forgot`（5 次）、`admin-login`（超過時回 403）與即時比價的真實查價（每會員每分鐘 20 次）（`backend/identity/router.py`、`backend/shopping/actions.py`）。

已知缺口：

- Uvicorn 以 `--no-proxy-headers` 啟動（`deploy/docker_runtime.py:66`、`deploy/cloud_start.py:22`），在 nginx 或雲端 ingress 後面，`request.client.host` 是代理的 IP。因此 IP bucket 實際上是「所有會員共用一個 bucket」，同時有 50 次登入嘗試就會讓其他人也被擋。
- `/recipes/chat`（可能呼叫文字 LLM 與 Tavily）沒有限流。`POST /ingredients/recognize` 沒有每分鐘限流，但有每日額度（第 9 節）；`/shopping/live-prices` 以 15 分鐘快取加每會員每分鐘 20 次真實查價限流。

### 10.3 上傳與請求大小

**表：上傳與請求大小限制（由外而內）**

| 層 | 限制 | 證據 |
|---|---|---|
| nginx | `client_max_body_size 8m`，header 15s、body 30s 逾時，超過回 JSON 413 | `deploy/nginx.conf:28-39` |
| ASGI `ResponseSafetyMiddleware` | API 寫入請求在解析前緩衝並限制 8 MiB；Content-Length 重複、非數字或與實際長度不符回 400 | `backend/kernel/http_safety.py` |
| recognize 路由 | 再限制 5 MiB 加 64 KiB 的 multipart 總量，`max_files=1,max_fields=1`，只接受 `file` 與 `consent` | `backend/intake/interface/router.py` |
| 影像處理 | 只接受靜態 JPEG/PNG，2000 萬像素上限，攔截 decompression bomb，去 EXIF 後重新編碼為 JPEG | `backend/intake/infrastructure/image_rules.py` |
| 頭像 | 5 MiB | `backend/identity/avatar.py` |
| JSON 欄位 | Pydantic 嚴格模式；週菜單 snapshot 上限 100000 字元，signature 必須是 64 位 hex | `backend/inventory/interface/schemas.py`、`backend/meal_planning/interface/draft_router.py` |

### 10.4 SSRF 與對外呼叫

- 對外 URL 不接受使用者輸入：賣場 URL 是固定模板（`backend/pricing/infrastructure/live_markets.py`），Gemini、Tavily、TheMealDB 都是常數主機（`backend/integrations/llm/client.py`、`backend/recipes/infrastructure/web_recipes.py`、`backend/recipes/infrastructure/mealdb_source.py`）。
- 網路食譜的 `source_url` 只接受 https、沒有帳密、1000 字以內（`backend/recipes/infrastructure/web_recipes.py`）。
- 賣場轉址最多 3 次，而且只允許同主機的 https（`backend/pricing/infrastructure/live_markets.py`）；商品連結若不同主機就改回賣場列表頁（`backend/pricing/infrastructure/live_markets.py`）。
- LLM 與 MealDB 一律 `ProxyHandler({})` 加 `NoRedirect`；`OLLAMA_BASE_URL` 不得帶帳密、只允許 http(s)；`AI_BASE_URL` 外部必須 https，只有 loopback 可用 http（`backend/integrations/llm/client.py`、`backend/integrations/llm/openai_compat.py`）。
- 例外：AMIS 用 `httpx` 且 `follow_redirects=True`（`backend/pricing/infrastructure/amis.py`），沒有限制轉址目標主機。

### 10.5 秘密與瀏覽器

**表：秘密、標頭與瀏覽器防護**

| 項目 | 現況 | 證據 |
|---|---|---|
| 秘密來源 | 只從環境變數讀；compose 對 `JWT_SECRET_KEY`、DB 密碼使用 `:?` 強制要求 | `compose.full.yaml:3-4,39` |
| 週菜單草稿簽章 | 與 JWT 共用 `JWT_SECRET_KEY`，以 `m6-draft:` 前綴做 domain separation | `backend/meal_planning/interface/draft_router.py` |
| 日誌 | 不記 prompt、使用者原文、例外文字、URL、IP（見第 11 節） | `backend/kernel/observability.py`、`backend/integrations/llm/client.py` |
| 回應標頭 | `nosniff`、`DENY`、`no-referrer`、Permissions-Policy；API 加 `no-store` | `backend/kernel/http_safety.py` |
| CSP | 靜態頁 `default-src 'self'`、`script-src 'self'`、`frame-ancestors 'none'` | `deploy/nginx.conf:57` |
| XSS | 前端大量以字串組 HTML 寫入 `innerHTML`（例如 `frontend/src/member.ts:39,94`），防護依賴每處手動 escape；CSP 禁止 inline script 是第二道防線 | `frontend/src/member.ts:39` |
| 公開端點 | `GET /shopping/prices` 不需登入 | `backend/pricing/interface/router.py` |

---

## 11. 可觀測性

**表：可觀測性元件**

| 元件 | 行為 | 證據 |
|---|---|---|
| Request ID | 每個請求產生 32 位 hex，放進 `scope.state` 與 `X-Request-ID` 回應標頭；nginx log 記錄 `api_request_id` 以便串接 | `backend/kernel/observability.py`、`deploy/nginx.conf:9-10` |
| 事件日誌 | logger `freshchef.events` 輸出單行 JSON：`request`（method、路由範本、status、duration）、`service`（ai_text、ai_vision、smtp）、`llm`（model、task、outcome、duration） | `backend/kernel/observability.py`、`backend/integrations/llm/client.py` |
| 隱私規則 | 路由只取程式定義的範本（不取實際 path）；不記 query、header、body、IP、例外文字；第三方 log 由 `SafeRuntimeFormatter` 只輸出 component 與 level | `backend/kernel/observability.py`、`deploy/logging.json` |
| Monitor | 程序內統計：總數、狀態分類、平均與 P95（256 筆樣本）、最近 20 筆、外部服務結果；`scope` 明確標為 `single_process` | `backend/kernel/observability.py` |
| 健康檢查 | `/health/live` 只代表程序活著；`/health` 與 `/health/ready` 會用獨立短逾時連線（connect 2s、statement 1.5s）確認 DB 可連且 `alembic_version` 等於 head，結果快取 5 秒，同時只跑一個 probe | `backend/ops/router.py` |
| 後台狀態 | `GET /admin/system-status` 回 Monitor 快照與外部服務設定檢查（不外送） | `backend/ops/router.py` |
| 未涵蓋 | 沒有 metrics exporter、trace、告警；Gemini 視覺、Tavily、賣場、AMIS 沒有 `observe_service` 計數；M7 比價的賣場失敗被吞掉沒有 log | `backend/kernel/observability.py`、`backend/pricing/infrastructure/live_markets.py` |

---

## 12. 擴展性與已知限制

目前的部署是單一 Uvicorn 程序（`deploy/docker_runtime.py:64-67`），雲端文件也要求單一實例（`docs/operations/cloud-deploy.md` [第 2 節](01-overview-and-context.md)）。下列限制在這個前提下可以接受，但會阻擋多 worker 或多副本。

### 12.1 程序內狀態

**表：程序內狀態與多副本後果**

| 狀態 | 位置 | 多副本時的後果 | 建議 |
|---|---|---|---|
| `Limiter`（登入、即時比價） | `backend/kernel/ratelimit.py`、`backend/main.py` | 每個副本各算各的，防暴力破解失效 | 移到 PG 或 Redis；同時修正代理 IP 問題 |
| LLM 冷卻 `_cooling` | `backend/integrations/llm/client.py` | 每個副本各自撞 429 才冷卻 | 可接受；或移到共用儲存 |
| 網路食譜快取 `_cache` | `backend/recipes/infrastructure/web_recipes.py` | 命中率下降，Tavily 成本增加 | 改存 `recipe_catalog`（已有 `save_web_recipes`） |
| 價格刷新節流 `_next_refresh`、`_refresh_lock` | `backend/pricing/infrastructure/price_cache.py` | 多個副本同時爬同一批賣場；磁碟快取沒有跨程序鎖 | PG advisory lock，或改成獨立排程 job |
| 即時比價快取 `_cache` | `backend/pricing/infrastructure/live_markets.py` | 每個副本各存一份，命中率下降，真實查價次數增加 | 可接受；或改用 `price_comparisons` |
| Monitor | `backend/kernel/observability.py` | 統計只代表一個副本 | 改用 Prometheus 等外部 metrics |
| `DatabaseProbe` | `backend/ops/router.py` | 無害 | — |

### 12.2 每個請求都 `FOR UPDATE`

`authorized()` 每次都對 `users`（或 `admins`）列下 `SELECT ... FOR UPDATE`（`backend/identity/service.py`），讀取請求也一樣。同一位會員的並行請求因此被序列化；一次對話推薦會進出這個鎖 6 次以上（[第 6.3 節](03-flows-and-sequences.md)），一次 recognize 最多 3 次（[第 6.1 節](03-flows-and-sequences.md)）。部分寫入流程依賴這個隱含的序列化，例如 `trim_plan_history` 的註解（`backend/meal_planning/interface/draft_router.py`）與 `confirm` 的冪等檢查（`backend/meal_planning/interface/draft_router.py`）。

建議：拆成不加鎖的 `get_current_principal` 與只在寫入 service 內顯式 `with_for_update()`；拆之前先為 photo-intake、confirm、restock 補並發測試。

### 12.3 Playwright 與爬蟲在請求路徑

`/shopping/live-prices` 與 `/shopping/items/{id}/live-prices` 在請求執行緒同步呼叫 `compare_cached()`：它在 `compare()` 外包一層 15 分鐘、最多 200 筆的程序內快取，只有未命中才真的爬取，且每會員每分鐘最多 20 次真實查價，超過回 429（`backend/pricing/infrastructure/live_markets.py`、`backend/shopping/actions.py`；`d7d56db` 時沒有這兩層）。未命中時 `compare()` 仍在請求執行緒內：全域 10 執行緒池、Chromium 同時最多 2 個、Chromium 名額最多等 8 秒（取不到就略過瀏覽器列表）、整體等待 20 秒（`backend/pricing/infrastructure/live_markets.py`）。FastAPI 的同步路由跑在 AnyIO 預設執行緒池，不同食材的並行未命中查價仍可能占用工作執行緒。`fetch` 在 Playwright 不可用時靜默退回空結果。M6 已經示範正確做法：背景刷新加磁碟快取（`backend/pricing/infrastructure/price_cache.py`）。

建議：M7 改用與 M6 相同的磁碟快取，未命中時回 202 加輪詢，並把每家賣場拆成 `PriceSource` adapter。

### 12.4 Gemini 呼叫上限

視覺辨識已有每日額度：`recognize` 在真正呼叫 Gemini 前，以 `reserve()` 預留次數（每會員每日 20、全站每日 500，台北日期，存 `gemini_usage`），超過回既有的 429 `M2_QUOTA_EXCEEDED`、不送出影像（`backend/intake/interface/router.py`、`backend/intake/infrastructure/quota.py`）。`intake 的 m2_acl recognize` 仍沒有傳 m2 核心的 `ledger`（`backend/intake/infrastructure/m2_acl.py`、`backend/m2/gemini_e_core.py`），預留由宿主端負責。`d7d56db` 時這一層不存在，任何登入會員都能無上限觸發付費視覺呼叫。

仍沒有上限的是文字 LLM（`GEMINI_LLM_*`）與 `/recipes/chat`：沒有每日額度也沒有限流。

建議：文字 LLM 比照視覺補每會員每日上限，並對 `/recipes/chat` 加限流。

### 12.5 其他限制

錯誤處理已統一：領域規則違反丟 `kernel.errors.DomainError` 的子類別，由 `backend/main.py` 的全域 handler 轉成原契約的狀態碼與信封，不再需要 domain 程式碼 import `APIError` 或 FastAPI。

**表：其他已知限制**

| 限制 | 證據 |
|---|---|
| 週菜單草稿每次讀 154 個快取檔（153 個食材加 `amis.json`），沒有記憶體快取 | `backend/pricing/infrastructure/price_cache.py` |
| SMTP 在請求內同步寄送，最長阻塞 10 秒 | `backend/integrations/mail/smtp.py`、`backend/identity/router.py` |
| `GET /notifications` 每次都寫入 | `backend/notifications/router.py` |
| 設定分散在多個檔案的 `os.getenv`，多數在請求時才讀，缺設定要等到請求時才 500 | `backend/kernel/security.py`、`backend/integrations/mail/smtp.py`、`backend/integrations/llm/client.py` |
| `backend/models.py` 已改成各 context ORM 的註冊表（不再是單檔），並有 `tests/fixtures/models_snapshot.json` 守住 ORM 結構；但 snapshot 只比對 ORM metadata，Alembic 仍沒有對實際資料庫的 schema 漂移檢查 | `backend/models.py`、`tests/test_models_equivalence.py`、`alembic/env.py:4` |
| 頭像存本機磁碟，雲端沒有持久磁碟時重新部署會遺失 | `docs/operations/cloud-deploy.md` [第 2 節](01-overview-and-context.md) |
| DB 連線池使用 SQLAlchemy 預設大小，`pool_timeout=5` | `backend/kernel/db.py` |

### 12.6 多副本前的必要改動

1. Limiter 移出程序，並修正代理後的 client IP（設定 `--forwarded-allow-ips` 為已知代理）。
2. M6 價格刷新改成單一排程 job（或 PG advisory lock）；M7 比價離開請求路徑（目前只有程序內快取與限流）。
3. 文字 LLM 與 `/recipes/chat` 的每會員限流（視覺辨識已有每日額度）。
4. `authorized()` 鎖拆分。
5. 頭像改成物件儲存。
6. Metrics 外部化。

---

上一份：[04 部署與資料模型](04-deployment-and-data-model.md)　｜　[回索引](../system-design.md)　｜　下一份：[06 架構決策紀錄](06-adr.md)
