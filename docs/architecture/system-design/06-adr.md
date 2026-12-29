# 06 架構決策紀錄

> 範圍：§13

本篇記錄十一項架構決策（ADR）：背景、決策與後果。後端分層的現況見[第 4 節](02-containers-and-components.md)，ADR-0007、ADR-0010、ADR-0011 說明它為何長這樣。

上一份：[05 外部整合、安全與營運](05-integrations-security-ops.md)　｜　[回索引](../system-design.md)　｜　下一份：（無）

---

## 13. ADR 清單

**表：ADR 一覽**

| ADR | 標題 | 狀態 |
|---|---|---|
| ADR-0001 | 基線 SQL 加手寫 Alembic | Accepted |
| ADR-0002 | LLM 只排序，不做決策 | Accepted |
| ADR-0003 | 報價快取放 Docker volume | Accepted（暫行） |
| ADR-0004 | m2 vendored，經 facade 存取 | Accepted（facade 待補） |
| ADR-0005 | 週菜單草稿用 HMAC 無狀態快照 | Accepted |
| ADR-0006 | 前端無框架 MPA | Accepted |
| ADR-0007 | 後端 bounded context 分層（feature-sliced 加 DDD） | Accepted（已實作） |
| ADR-0008 | v1.3.5 YAML 凍結加擴充 overlay | Accepted |
| ADR-0009 | 過敏規則只會更嚴 | Accepted |
| ADR-0010 | context 之間只經 `api.py` 溝通，以 AST 測試與 import-linter 強制 | Accepted |
| ADR-0011 | 路由、OpenAPI 與 ORM snapshot 護欄 | Accepted |

### ADR-0001 基線 SQL 加手寫 Alembic

- **背景**：原系統是 MySQL 版 V1.3.5，29 張表與資料字典是交付契約，`scripts/check_structure.py` 會驗證表數。ORM 只覆蓋已遷移的模組。
- **決策**：`database/001_schema.sql` 保存 PostgreSQL 基線，`0001_baseline` 在執行時讀檔執行（`alembic/versions/0001_baseline.py:9-13`）。之後每次變更手寫 migration，不用 autogenerate（`alembic/env.py:4`）；含會員資料的 downgrade 一律拒絕。
- **後果**：基線與原規格一對一，可審查；代價是 ORM 與 schema 可能漂移（`ingredient_usage_logs` 至今沒有 ORM），需要 CI 在 `upgrade head` 後比對 schema 快照。不做 squash migration。

### ADR-0002 LLM 只排序，不做決策

- **背景**：LLM 可能編造食譜、寫錯日期、忽略過敏原，而且會有額度與逾時問題。
- **決策**：程式先依忌口、過敏、廚具篩出候選；LLM 只能回候選的 index，用 Pydantic 驗證；理由由 `rule_reason` 依真實資料產生；任何失敗退回規則分數排序（`backend/recipes/application/rerank.py`）。週菜單的 LLM 只能回 0 到 6 的排列，重排若破壞庫存扣抵或預算就還原（`backend/meal_planning/interface/draft_router.py`）。對話的回覆文字一律由程式組成（`backend/recipes/interface/router.py`）。
- **後果**：沒有 LLM 時功能完整可用（Docker 預設就是如此），安全規則不依賴模型；代價是推薦的多樣性與自然語言能力受限。

### ADR-0003 報價快取放 Docker volume

- **背景**：一週菜單需要約 150 種食材的報價，逐一即時爬取要數分鐘，不可能放在請求內。
- **決策**：`m6_markets` named volume 存每個食材一個 JSON；請求只讀檔，過期時由背景 daemon thread 刷新，節流 600 秒，`tmp` 加 `replace` 原子寫入（`backend/pricing/infrastructure/price_cache.py`、`compose.full.yaml:59-61`）。lifespan 可以預熱（`backend/main.py`）。
- **後果**：不必新增表，容器重建後快取仍在；代價是只能單一程序、每次請求讀 154 個檔、雲端映像沒有這個路徑（退回 DB 報價）。長期改存 `price_comparisons`（`source_type=live`）加 advisory lock。

### ADR-0004 m2 vendored，經 facade 存取

- **背景**：M2 辨識引擎由另一組開發，有自己的測試、`MANIFEST.sha256` 與提交基準（`backend/m2/README.md`）。
- **決策**：程式原封放在 `backend/m2/`，宿主透過 `build_service()` 注入金鑰、模型、傳輸與主檔查詢（`backend/intake/infrastructure/m2_acl.py`），app 只持有 `app.state.m2_food` 這個 callable（`backend/main.py`），測試可注入替身。
- **後果**：m2 可以獨立更新與驗證；目前 `intake` 仍直接 import 數個 m2 內部模組（[第 4.5 節](02-containers-and-components.md)），facade 尚未完成。修改 m2 要同步重算 MANIFEST。

### ADR-0005 週菜單草稿用 HMAC 無狀態快照

- **背景**：會員會反覆產生草稿與換菜，只有少數會確認；把每份草稿寫 DB 會累積垃圾資料，也需要清理 job。
- **決策**：draft 與 swap 回傳 JSON snapshot 加 `HMAC-SHA256(JWT_SECRET_KEY, "m6-draft:" + snapshot)`，30 分鐘到期，綁定 `user_id`（`backend/meal_planning/interface/draft_router.py`）。只有 confirm 寫 DB，以 `draft_signature` UNIQUE 做冪等（`alembic/versions/0012_draft_confirmation.py:13`、`backend/meal_planning/interface/draft_router.py`），並在確認時重新檢查評價與家庭限制。
- **後果**：草稿不占 DB，伺服器可水平擴展；代價是 snapshot 最大 100 KB 往返、與 JWT 共用金鑰（輪替 JWT 金鑰會讓所有草稿失效），payload 結構錯誤時會變成 500。建議新增 `DRAFT_SIGNING_KEY`，未設定時退回 JWT 金鑰以維持相容。

### ADR-0006 前端無框架 MPA

- **背景**：專題團隊以 HTML、CSS、TypeScript 為共同技能；原交付規格要求不用 React/Vue（`docs/archive/handover-2026-12-12/02_系統架構與目錄導覽.md` 技術棧表）。
- **決策**：Vite 打包兩個入口（`index.html` 會員、`admin.html` 管理者），會員端用 hash 路由；部署是 nginx 靜態檔加同源代理，或 GitHub Pages 加 `VITE_API_ORIGIN`（`frontend/vite.config.ts`、`frontend/src/api.ts:1-6`）。
- **後果**：沒有執行期依賴、打包小、CSP 可以很嚴格；代價是 `member.ts` 成為 god module、字串拼 HTML 加 `innerHTML` 的 XSS 風險、沒有元件測試。先以 tagged template 自動 escape 加事件委派改善，是否導入 lit-html 之後再評估。

### ADR-0007 後端 bounded context 分層（Accepted，已實作）

- **背景**：重構前 `backend/` 根層有 70 多個檔案平鋪，沒有 service 與 repository 層，router 互相 import 業務函式。團隊是一人負責一個 M 模組，需要讓責任邊界與資料夾一致。
- **決策**：後端切成 bounded context 套件，頂層 package 維持 `backend`（`backend.main:app`、`alembic/env.py` 都寫死這個路徑）。共用層是 `kernel`（db、security、deps、envelope、errors、ratelimit、observability 等）與 `integrations`（llm、mail、http）。13 個 context：`identity`、`household`、`food_knowledge`、`inventory`、`intake`、`recipes`、`meal_planning`、`shopping`、`pricing`、`nutrition`、`notifications`、`ops`，加上維持原位的 `m2`（vendored）與 `data`。分層深度依複雜度決定：`inventory` 是完整 DDD（`StockBatch` aggregate、repository port、領域事件、use case）；`recipes`、`meal_planning`、`pricing`、`intake` 是分層但務實；`identity`、`household`、`shopping`、`nutrition`、`notifications`、`ops` 維持平鋪；`food_knowledge` 有 domain、interface、infrastructure 與 `api.py`。根層只留 `main.py` 與 `models.py`（ORM 註冊表）。
- **後果**：一個功能的程式集中在一個資料夾，與責任歸屬一致，`inventory` 可以用 fake repository 做單元測試；API 路徑、operation_id、DB schema 完全不變，由 ADR-0011 的 snapshot 守住。代價是 `identity` 與 `household` 在 context 層級互相呼叫，其餘平鋪 context 仍有 router 內混 SQL 的舊習慣。原先提案的 `modules/<feature>/service.py`、`core`、`api`、`db` 目錄結構與 import-linter 沒有採用。細節見 [backend-ddd-plan.md](../backend-ddd-plan.md)。

### ADR-0008 v1.3.5 YAML 凍結加擴充 overlay

- **背景**：`docs/FreshChef_API_V1.3.5.yaml` 是原 60 支 API 的驗收契約，受 SHA256 鎖定；W2 之後新增的端點不能改這份檔案。
- **決策**：`/openapi.yaml` 原樣提供凍結檔；Swagger 用的 `/openapi.json` 只保留原 YAML 中且已實作的操作，再 overlay `W2_M2_API.yaml` 與 `W2_PHOTO_INTAKE_API.yaml`（`backend/main.py`）。其他擴充端點列在 `docs/api_extensions.md`。
- **後果**：原契約永遠可驗證；代價是擴充端點（例如 `/meal-plans/draft`、`/shopping/live-prices`）不在 Swagger 裡，前端型別只能手寫。建議 CI 另外產出 `openapi.generated.yaml` 作為現況契約。

### ADR-0009 過敏規則只會更嚴

- **背景**：過敏誤判會造成實際傷害，LLM 的理解不可靠。
- **決策**：飲食限制由程式先解析（`diets.resolve`）；LLM 聽出的限制只能合併進來，不能取消會員說過的（`backend/food_knowledge/domain/diets.py`）。過敏與忌口在產生候選時由程式檢查，不交給 LLM（`backend/recipes/application/rerank.py`）。家中有任何限制時不查無法做中文忌口檢查的 TheMealDB（`backend/recipes/interface/router.py`）；完成料理時含家庭過敏食材一律拒絕（`backend/recipes/interface/router.py`）；週菜單 confirm 時重新檢查（`backend/meal_planning/interface/draft_router.py`）。
- **後果**：寧可少推薦也不誤推；代價是有限制的家庭可選菜色較少。規則目前是字串包含加 regex，下一步改成資料檔，加上 table-driven 與 property test，保證每個過敏原至少命中一次。


### ADR-0010 context 之間只經 `api.py` 溝通，以 AST 測試與 import-linter 強制

- **背景**：拆成 context 後，若 A 直接 import B 的 `domain`、`infrastructure`、`models` 或 router，邊界很快就失效，回到 router 互相 import 的狀態。
- **決策**：一個 context 只暴露一個 `api.py`（`food_knowledge`、`household`、`identity`、`inventory`、`pricing`、`recipes`、`shopping` 有），其他 context 只能 `from ..other import api` 或 `from ..other.api import X`。`tests/test_layering.py` 用 `ast` 掃描全部 `backend/` 檔案強制這條規則，同時強制：`kernel` 不 import 任何 context、`integrations` 只依賴 `kernel`、各 context 的 `domain/` 不 import `fastapi`、`sqlalchemy`、`pydantic` 等、根層只能有 `__init__.py`、`main.py`、`models.py`。另有一支探針測試故意寫入違規 import，確認規則本身抓得到。
- **後果**：規則在 CI 的 pytest 中就會失敗，不需要額外工具；不採用 import-linter，因為規則簡單、`ast` 十幾行就能寫完。代價是 `api.py` 要手動維護，函式簽章一旦被多個 context 使用就難改；同一個 context 內部的分層（例如 `domain` 不得 import `infrastructure`）只有 `inventory` 以 port 與 adapter 實際落實，其餘靠慣例。

### ADR-0011 路由、OpenAPI 與 ORM snapshot 護欄

- **背景**：重構的硬約束是外部契約不變：端點、路由順序（固定字串路由在 `/{id}` 之前）、OpenAPI 與資料表。人工比對無法在 30 個以上的搬移步驟中維持。
- **決策**：`tests/test_api_snapshot.py` 把 `scripts/api_snapshot.py` 現場產生的路由表、路由順序與 OpenAPI SHA-256 與 `tests/fixtures/api_snapshot.json` 比對；`tests/test_models_equivalence.py` 把 `scripts/models_snapshot.py` 產生的資料表、欄位、約束與索引與 `tests/fixtures/models_snapshot.json` 比對。只有刻意改契約時才以各腳本的 `--write` 重建 snapshot，ORM 變更同時需要 Alembic migration。
- **後果**：搬移檔案時任何一個路由、順序或欄位漂移都會立刻在測試失敗；代價是每次合法的契約變更要多一步重建 snapshot 並在 code review 看 diff。snapshot 比對的是 ORM metadata，不等於資料庫實際 schema，`ingredient_usage_logs` 沒有 ORM 仍不在其中（見 ADR-0001）。

---

上一份：[05 外部整合、安全與營運](05-integrations-security-ops.md)　｜　[回索引](../system-design.md)　｜　下一份：（無）
