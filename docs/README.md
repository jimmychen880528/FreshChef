# FreshChef 文件索引

文件按「讀者要做什麼」分類，不再按交付批次（Batch）堆疊。批次時期的驗收紀錄都移到 `archive/`，保留供追溯，但不代表現況。

| 目錄 | 放什麼 | 先讀 |
|---|---|---|
| [product/](product/) | 產品需求、原始 V1.3.5 規格 | [PRD.md](product/PRD.md) |
| [architecture/](architecture/) | 資料流、API 位置、類別圖、資料夾地圖、系統設計 | [README.md](architecture/README.md) |
| [api/](api/) | 端點清單與契約說明 | [endpoint-catalog.md](api/endpoint-catalog.md) |
| [database/](database/) | ERD、欄位字典、資料來源 | [erd-and-dictionary.md](database/erd-and-dictionary.md) |
| [features/](features/) | 軟體需求規格書（SRS）：各功能需求、驗收準則、追溯矩陣 | [README.md](features/README.md) |
| [operations/](operations/) | 安裝、Docker、E2E、備份、監控、發布、雲端 | [setup-local.md](operations/setup-local.md) |
| [guides/](guides/) | 使用手冊、DEMO、GitHub 協作 | [user-guide.md](guides/user-guide.md) |
| [archive/](archive/) | 遷移批次紀錄、交接包、測試證據（不再維護） | — |

## 不可搬動的檔案

下列檔案留在 `docs/` 根目錄，因為程式、gate 或 Docker 映像直接讀取它們：

| 檔案 | 依賴者 |
|---|---|
| `FreshChef_API_V1.3.5.yaml` | `backend/main.py`（`/openapi.yaml`）、`scripts/check_structure.py`（SHA256 鎖）、`deploy/*.Dockerfile` |
| `W2_M2_API.yaml`、`W2_PHOTO_INTAKE_API.yaml` | `backend/main.py` 合併進 OpenAPI、`deploy/*.Dockerfile` |
| `api_extensions.md` | `scripts/check_structure.py`、`tests/test_llm_realrun_fixes.py`：每個擴充端點都必須在這裡登記 |

## 功能模組對照

| 代號 | 功能 | 文件 |
|---|---|---|
| M1 | 帳號、家庭、通知 | [SRS 4.1](features/04-system-features/01-account-household.md) |
| M2 | 拍照辨識入庫 | [SRS 4.2](features/04-system-features/02-photo-intake.md) |
| M3 | 庫存與效期 | [SRS 4.3](features/04-system-features/03-inventory.md) |
| M4 | 今日推薦、對話找食譜、飲食限制 | [SRS 4.4](features/04-system-features/04-recommendation.md) |
| M5 | 評價與偏好記憶 | [SRS 4.5](features/04-system-features/05-preference.md) |
| M6 | 一週菜單 | [SRS 4.6](features/04-system-features/06-weekly-menu.md) |
| M7 | 採買與比價 | [SRS 4.7](features/04-system-features/07-shopping-pricing.md) |
| 營養、後台 | 營養查詢；後台與營運 | [SRS 4.8](features/04-system-features/08-nutrition.md)、[4.9](features/04-system-features/09-admin-operations.md) |

W1、W2 是衝刺週次（W1：M3、M4 MVP；W2：M2、M4 食譜庫、M5、M6、M7），Batch 02–16 是 Flask→FastAPI 遷移的交付批次。代號定義見 [PRD 附錄 A](product/PRD.md)。

## 新增文件的規則

1. 先判斷讀者，再放進對應目錄；不要再新增 `BATCHxx_*.md` 或 `UPDATE_*.md` 這類按時間命名的檔案。
2. 檔名用小寫英文加連字號，不用中文或空白。
3. 改了程式行為，就同步更新對應的 feature 或 operations 文件；過時的內容移到 `archive/`，不要留在原位。
