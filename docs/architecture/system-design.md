# FreshChef System Design

FreshChef 系統設計文件的索引。本文件本身很短，內容拆在 `system-design/` 之下的六份文件，用下面的閱讀順序與問題對照表找到你要的那一份。

## 文件資訊

**表：文件資訊**

| 欄位 | 值 |
|---|---|
| 文件 | FreshChef 系統設計文件（System Design） |
| 版本 | v1.0 draft |
| 日期 | 2026-12-24 |
| 狀態 | Draft |
| 對應程式版本 | `refactor/architecture-restructure` @ `d7d56db`（main 基線 `c9f569b`）。第 6.1、6.4、8、9、10.2、12 節已依 `fb6d88b` 補上之後的變更：每日 Gemini 辨識額度、即時比價快取與限流、Limiter 移到 `backend/kernel/`、後端改成 bounded context 套件、compose 傳入 LLM 設定 |
| 對應產品文件 | [PRD](../product/PRD.md) |
| 相關文件 | [前端架構](frontend.md)、[ERD 與資料字典](../database/erd-and-dictionary.md)、[端點清單](../api/endpoint-catalog.md)、[外部服務](../operations/external-services.md)、[Docker](../operations/docker.md)、[雲端部署](../operations/cloud-deploy.md)、[可觀測性](../operations/observability.md)、[安全與備份](../operations/security-backup.md) |
| 取代 | `docs/archive/handover-2026-12-12/02_系統架構與目錄導覽.md`（Batch 09 基線，沒有 M2/M6/M7、部署拓樸與分層） |

**證據慣例**：後端程式只附檔案路徑（bounded context 重構後行號變動頻繁，不再標行號）；`deploy/`、`frontend/`、`compose*.yaml` 等未重構的檔案仍附 `path:line`，行號以 `d7d56db` 為準。後端結構以 [第 4 節](system-design/02-containers-and-components.md) 與 [ADR-0007](system-design/06-adr.md)、[ADR-0010](system-design/06-adr.md) 為準，已實作並由測試強制。

## 系統摘要

FreshChef 是家庭冰箱與備餐系統：記錄家裡有哪些食材與到期日，依庫存、廚具、家人的過敏與忌口、評價偏好推薦料理，排出一週晚餐，再產生採買清單並比對賣場價格；買回來的東西回到庫存，形成循環。技術上是單一 FastAPI 程序（Uvicorn）加 PostgreSQL 16，前端是 Vite 打包的兩入口 MPA（會員 `index.html`、管理者 `admin.html`），以 Docker Compose 部署（nginx、api、migrate、postgres），也可以單一實例部署到雲端並由 GitHub Pages 提供前端。LLM 只做排序與解析，不做決策，任何失敗退回規則；外部依賴有 Gemini、Ollama、Tavily、TheMealDB、5 家賣場、AMIS 與 SMTP。

## 閱讀順序

**表：依角色建議的閱讀順序**

| 你是誰 | 先讀 | 再讀 |
|---|---|---|
| 第一次接觸專案 | [01 概述與系統脈絡](system-design/01-overview-and-context.md) | [02 容器與元件](system-design/02-containers-and-components.md)、[codebase-map.md](codebase-map.md) |
| 後端開發者 | [02 容器與元件](system-design/02-containers-and-components.md) | [03 資料流與時序](system-design/03-flows-and-sequences.md)、[class-diagrams.md](class-diagrams.md)、[api-map.md](api-map.md) |
| 前端開發者 | [frontend.md](frontend.md)、[api-map.md](api-map.md) | [03 資料流與時序](system-design/03-flows-and-sequences.md) |
| 維運、部署 | [04 部署與資料模型](system-design/04-deployment-and-data-model.md) | [05 外部整合、安全與營運](system-design/05-integrations-security-ops.md) |
| 資安或架構審查者 | [05 外部整合、安全與營運](system-design/05-integrations-security-ops.md) | [06 架構決策紀錄](system-design/06-adr.md)、[review-2026-12-24.md](review-2026-12-24.md) |
| 做資料庫或 migration 的人 | [04 部署與資料模型](system-design/04-deployment-and-data-model.md) | [ERD 與資料字典](../database/erd-and-dictionary.md) |

## 文件結構

**表：六份文件的範圍**

| 文件 | 章節 | 內容 |
|---|---|---|
| [01 概述與系統脈絡](system-design/01-overview-and-context.md) | §1–§2 | 系統定位、範圍、名詞、C4 Level 1 |
| [02 容器與元件](system-design/02-containers-and-components.md) | §3–§4 | C4 Level 2、後端現況模組、目標分層（提案） |
| [03 資料流與時序](system-design/03-flows-and-sequences.md) | §5–§6 | 食材生命週期、四條主要時序 |
| [04 部署與資料模型](system-design/04-deployment-and-data-model.md) | §7–§8 | Compose、容器硬化、雲端、CI、migration、ERD |
| [05 外部整合、安全與營運](system-design/05-integrations-security-ops.md) | §9–§12 | 外部依賴、安全、可觀測性、擴展限制 |
| [06 架構決策紀錄](system-design/06-adr.md) | §13 | ADR-0001 到 ADR-0009 |

## 問題對照

**表：問題對應的文件**

| 你想知道 | 去哪裡 |
|---|---|
| 系統由哪些容器組成、請求怎麼走 | [02 第 3 節](system-design/02-containers-and-components.md) |
| 後端有哪些 context、誰依賴誰、哪裡還有結構債 | [02 第 4.1 節](system-design/02-containers-and-components.md) |
| 依賴規則與怎麼被測試強制 | [02 第 4.3 節](system-design/02-containers-and-components.md)、[ADR-0007](system-design/06-adr.md)、[ADR-0010](system-design/06-adr.md)、[ADR-0011](system-design/06-adr.md) |
| 拍照辨識如何入庫 | [03 第 6.1 節](system-design/03-flows-and-sequences.md) |
| 週菜單草稿為什麼不寫 DB | [03 第 6.2 節](system-design/03-flows-and-sequences.md)、[ADR-0005](system-design/06-adr.md) |
| LLM 失敗時推薦怎麼退回 | [03 第 6.3 節](system-design/03-flows-and-sequences.md)、[ADR-0002](system-design/06-adr.md) |
| 即時比價怎麼查、會不會卡住 | [03 第 6.4 節](system-design/03-flows-and-sequences.md)、[05 第 12.3 節](system-design/05-integrations-security-ops.md) |
| 怎麼啟動、哪些 compose 檔做什麼 | [04 第 7 節](system-design/04-deployment-and-data-model.md) |
| 有哪些表、migration 到哪一版 | [04 第 8 節](system-design/04-deployment-and-data-model.md) |
| 外部服務的 timeout、fallback、成本 | [05 第 9 節](system-design/05-integrations-security-ops.md) |
| 認證、rate limit、上傳限制、SSRF | [05 第 10 節](system-design/05-integrations-security-ops.md) |
| 日誌與健康檢查 | [05 第 11 節](system-design/05-integrations-security-ops.md) |
| 為什麼不能直接開多副本 | [05 第 12 節](system-design/05-integrations-security-ops.md) |
| 某個設計決定的理由 | [06 架構決策紀錄](system-design/06-adr.md) |
| 某個端點在哪個檔案 | [api-map.md](api-map.md) |
| 資料在模組間怎麼走 | [data-flow.md](data-flow.md) |
| 類別與函式關係 | [class-diagrams.md](class-diagrams.md) |
| 某個檔案是做什麼的 | [codebase-map.md](codebase-map.md) |

## 相關文件

- [PRD](../product/PRD.md)：功能需求、persona、成功指標。
- [api-map.md](api-map.md)、[data-flow.md](data-flow.md)、[class-diagrams.md](class-diagrams.md)、[codebase-map.md](codebase-map.md)：從端點、資料流、類別與目錄四個角度補充本文件。
- [review-2026-12-24.md](review-2026-12-24.md)：同日的架構審查。
- [frontend.md](frontend.md)：前端結構。

下一份：[01 概述與系統脈絡](system-design/01-overview-and-context.md)
