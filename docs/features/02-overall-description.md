# 2. 整體描述（Overall Description）

> SRS 第 2 章：說明需求所處的背景。這裡不新增需求；需求都在第 3～6 章。

## 2.1 產品觀點（Product Perspective）

FreshChef 是獨立的網頁應用，不是更大系統的子系統。它由瀏覽器前端、後端 API、PostgreSQL 與數個可選的外部服務組成；任何外部服務不可用時，核心流程（登入、庫存、規則推薦、採買）仍須可用（NFR-AVL-01）。

```mermaid
flowchart LR
  member["會員／家庭成員（瀏覽器）"]
  admin["管理者（瀏覽器）"]
  subgraph freshchef["FreshChef"]
    web["前端（Vite、TypeScript）"]
    api["後端 API（FastAPI，模組化單體）"]
    db[("PostgreSQL 16")]
  end
  ext_ai["Gemini／Ollama（LLM、視覺）"]
  ext_recipe["Tavily、TheMealDB（外部食譜）"]
  ext_price["五家賣場網站、AMIS 批發行情"]
  ext_mail["SMTP"]
  member --> web
  admin --> web
  web --> api
  api --> db
  api -.可選.-> ext_ai
  api -.可選.-> ext_recipe
  api -.可選.-> ext_price
  api -.可選.-> ext_mail
```

### 2.1.1 模組與後端領域的對照

需求以產品模組（M1～M7）編號；後端依 DDD bounded context 組織。兩者的對照如下，細節見[系統設計](../architecture/system-design.md)與[程式碼地圖](../architecture/codebase-map.md)。

| SRS 章節 | 產品模組 | 主要後端領域 |
|---|---|---|
| [4.1](04-system-features/) | M1 帳號、家庭、通知 | `identity`、`household`、`notifications` |
| 4.2 | M2 拍照辨識入庫 | `intake`、`inventory`（批次入庫）、`m2`（第三方辨識碼，原樣保留） |
| 4.3 | M3 庫存與效期 | `inventory`、`food_knowledge` |
| 4.4 | M4 今日推薦、對話、飲食限制 | `recipes`、`food_knowledge` |
| 4.5 | M5 評價與偏好 | `recipes` |
| 4.6 | M6 一週菜單 | `meal_planning`、`pricing` |
| 4.7 | M7 採買與比價 | `shopping`、`pricing` |
| 4.8 | 營養查詢 | `nutrition` |
| 4.9 | 後台與營運 | `identity`、`food_knowledge`、`pricing`、`ops` |

### 2.1.2 與既有契約的關係

原 V1.3.5 規格定義 60 項有效 API（API-001～063，API-023～025 依原契約取消、編號保留）。本產品**不得破壞**這份契約（NFR-COMP-01）；新增功能只能以擴充端點與選填欄位加入，並登記在 [API 擴充說明](../api_extensions.md)，由 `scripts/check_structure.py` 在 CI 驗證。

## 2.2 產品功能摘要（Product Functions）

| 模組 | 一句話描述 | 需求範圍 |
|---|---|---|
| M1 | 註冊登入、家庭成員與過敏忌口、廚具、到期提醒 | FR-M1-01 ～ 12 |
| M2 | 拍照或收據辨識出食材候選，會員確認後才入庫 | FR-M2-01 ～ 10 |
| M3 | 食材增修刪、狀態、效期估算、首頁統計 | FR-M3-01 ～ 09 |
| M4 | 依庫存與限制排序的推薦；用自然語言找食譜；20 種飲食限制 | FR-M4-01 ～ 13 |
| M5 | 對料理打 1～5 星，推薦與菜單依偏好調整 | FR-M5-01 ～ 05 |
| M6 | 預算內的七天晚餐草稿、換菜、確認、轉採買 | FR-M6-01 ～ 10 |
| M7 | 採買清單、五家賣場比價、買完入庫 | FR-M7-01 ～ 07 |
| 營養 | 食藥署營養成分查詢 | FR-NU-01 ～ 02 |
| 後台 | 管理者登入、會員查詢、主檔、展示報價、稽核、健康檢查 | FR-AD-01 ～ 08 |

主旅程（食材生命週期）：登記食材（M2 或 M3）→ 看到即期項目（M3、M1 通知）→ 決定煮什麼（M4）→ 完成料理並更新庫存（M4）→ 規劃一週（M6）→ 採買（M7）→ 買完入庫（回到 M3）。詳見 [PRD §5.1](../product/PRD.md)。

## 2.3 使用者類別與特性（User Classes and Characteristics）

| 使用者類別 | 說明 | 技術程度 | 主要使用的模組 |
|---|---|---|---|
| 會員（家庭主要採買者） | 替 2～4 人家庭備餐的註冊使用者，持有一個帳號與一份庫存 | 一般使用者 | M2、M3、M4、M6、M7 |
| 家庭成員 | 帳號內的設定資料（過敏、忌口、不喜歡），**沒有登入** | — | 由會員代為設定 |
| 重視口味的單身會員 | 一人份為主，常用對話找食譜 | 一般使用者 | M4、M5 |
| 管理者 | 與會員分屬獨立帳號與 session，維護主檔與展示報價 | 具操作後台能力 | 後台 |
| 維運／開發者 | 部署、匯入資料、設定外部服務；非產品角色 | 工程師 | 全部（非功能需求） |

Persona 的情境與主要需求見 [PRD §4](../product/PRD.md)。

## 2.4 運作環境（Operating Environment）

| 項目 | 規定 |
|---|---|
| 使用者端 | 現代瀏覽器；桌面與手機（直向、橫向、極窄視窗）；前端以 Node 22 建置（NFR-COMP-03） |
| 後端 | Python 3.11 以上（`pyproject.toml`）、FastAPI、SQLAlchemy 2、Alembic |
| 資料庫 | PostgreSQL 16 |
| 部署 | Docker Compose（api、web、postgres、migrate）；容器 read-only、non-root、有健康檢查（NFR-AVL-02）；亦提供雲端部署路徑，見[營運文件](../operations/) |
| 外部服務 | 皆為可選且預設關閉，見 [03 §3.3](03-external-interface-requirements.md) |

## 2.5 設計與實作限制（Design and Implementation Constraints）

| 編號 | 限制 | 來源 |
|---|---|---|
| C-01 | 不得破壞 V1.3.5 的 60 項 API 契約（path、method、operationId、必填欄位、錯誤格式）；驗證錯誤回 400 | NFR-COMP-01 |
| C-02 | 環境變數名稱只新增別名、不改名；資料庫既有欄位值（如 `RecipeCatalog.source`、`prompt_version`）不改 | NFR-COMP-02 |
| C-03 | 安全規則（過敏、忌口、廚具、庫存）由程式決定；LLM 只做排序與理解，不得放寬限制 | PRD G2、G3；FR-M4-04 |
| C-04 | 會員資料以 token 中的使用者隔離，不信任前端傳入的使用者識別 | NFR-SEC-02 |
| C-05 | 外部 HTTP 呼叫不走系統 proxy、不跟隨轉址、限制回應大小 | NFR-SEC-04 |
| C-06 | 後端以模組化單體組織，領域間只能透過對方的 `api.py` 溝通；規則由 `tests/test_layering.py` 與 `.importlinter` 強制 | [系統設計](../architecture/system-design.md) |
| C-07 | 第三方資料上線前須確認授權並顯名 | NFR-DATA-01 |

## 2.6 假設與相依（Assumptions and Dependencies）

| 編號 | 假設或相依 | 若不成立的影響 |
|---|---|---|
| A-01 | 會員願意在入庫前確認辨識結果 | 辨識錯誤會直接進庫存；因此系統不得自動入庫（FR-M2-06） |
| A-02 | 展示報價不代表真實價格；真實報價需另行匯入並附來源與觀測時間 | 比價結果僅供示範（FR-M7-03） |
| A-03 | 營養資料需先依 `docs/database/nutrition-sources.md` 匯入 | 未匯入時營養查詢回 503（FR-NU-01） |
| A-04 | 食譜庫內容為整理或 AI 改寫，未經人工試做 | 份量、時間與熟度須提醒使用者自行確認（FR-M4-08） |
| A-05 | 外部服務（Gemini、Tavily、賣場網站等）的可用性與條款不受本專案控制 | 各服務需有降級路徑（NFR-AVL-01） |
| A-06 | 角色模型為「會員」與「管理者」；一個帳號即一個隔離範圍 | 多人共享家庭帳號屬非目標（PRD §3.2、Q12） |

更多開放問題見[附錄 B](appendix-b-tbd-and-open-issues.md)。
