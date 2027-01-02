# 6. 其他需求（Other Requirements）

> SRS 第 6 章：不屬於單一功能、也不屬於第 5 章品質屬性的需求。

## 6.1 在地化與格式

| 編號 | 需求 | 依據 |
|---|---|---|
| OR-LOC-01 | 使用者介面與系統訊息應使用繁體中文。 | 前端文案與 API 錯誤訊息 |
| OR-LOC-02 | 與日期有關的判斷（即將到期、已過期、週起日）應以台北時區的日期計算。 | FR-M3-03；`backend/kernel/clock.py` 的 `today_tw` |
| OR-LOC-03 | 金額一律以新台幣（TWD）計算與顯示；非 TWD 的報價不得納入估價。 | FR-M6-04、FR-M7-03 |
| OR-LOC-04 | 日期在 API 與畫面一律使用 `YYYY-MM-DD`。 | FR-M2-04、FR-M3-07 |

## 6.2 法律與免責

| 編號 | 需求 | 依據 |
|---|---|---|
| OR-LEG-01 | 飲食限制與健康相關功能應以「食材資訊」呈現，不得宣稱為醫療建議、營養處方或過敏安全保證。 | PRD §3.2；FR-M4-06、FR-M4-12 |
| OR-LEG-02 | 食譜來自整理、AI 改寫或外部來源且未經人工試做者，應提醒份量、時間與熟度請自行確認，並標示來源與授權。 | FR-M4-08、FR-M4-10 |
| OR-LEG-03 | 報價為展示或即時抓取的參考資訊，不得宣稱即時、正確或有庫存；「暫無報價」不代表門市缺貨。 | PRD §3.2；FR-M7-03、FR-M7-04 |
| OR-LEG-04 | 第三方資料（食藥署、農業部、FoodKeeper、TheMealDB、政府食譜教材、Wikimedia 圖）在公開上線前應確認授權並顯名。 | NFR-DATA-01；附錄 B Q11 |

## 6.3 資料保存

| 編號 | 需求 | 依據 |
|---|---|---|
| OR-DAT-01 | 食材刪除應為軟刪除；管理者操作應寫入稽核紀錄。 | FR-M3-01、FR-AD-03 |
| OR-DAT-02 | 系統不得保存辨識原圖；辨識結果須經會員確認才寫入庫存。 | NFR-PRI-02、FR-M2-06 |
| OR-DAT-03 | 每會員最多保留 30 筆一週計畫；第 31 筆儲存時移除最早一筆。 | FR-M6-07 |
| OR-DAT-04 | 資料庫結構變更應經 Alembic migration，現有資料庫升級前應先保存可核對的備份。 | [安全與備份](../operations/security-backup.md) |

## 6.4 驗證與驗收

本專案的需求以下列方式驗證，每項需求的「驗證」欄記錄實際使用的測試。

| 層級 | 方式 | 範圍 | 工具與位置 |
|---|---|---|---|
| 單元與領域 | 不連資料庫的自動化測試 | 規則、聚合、純函式 | `tests/`（預設即可執行） |
| 整合 | 連真實 PostgreSQL 16 的自動化測試 | 交易、隔離、約束、API | `tests/test_pg_*.py`（需設定 `FRESHCHEF_PG_TEST=1`，見[本機環境](../operations/setup-local.md)） |
| 結構與契約 | 靜態檢查 | 60 項契約、分層、ORM 快照、路由快照 | `scripts/check_structure.py`、`tests/test_api_snapshot.py`、`tests/test_models_equivalence.py`、`tests/test_layering.py` |
| 端對端 | 真實瀏覽器 | 15 個使用者旅程 | `scripts/run_browser_e2e.py --profile fixture` |
| 部署 | 容器啟動與 HTTP 驗收 | 映像、健康檢查、反向代理 | `scripts/check_docker.py`、CI 的 docker-smoke、demo-smoke |
| 需求一致性 | 檢查 PRD 與 SRS 的需求 ID 與連結 | 文件 | `tests/test_srs_consistency.py` |

「完成」狀態只代表程式與自動化測試存在，不等於正式環境驗收；正式驗收關卡見[發佈關卡](../operations/release-gates.md)（G01～G12）。
