# FreshChef W1 更新：效期、保鮮提醒與資料庫推薦（MVP）

分支：`feature/expiry-mvp`｜更新日期：2026-12-15｜基於 V1.3.5 Batch 16

本次以 MVP 為目標，補齊「庫存與效期」及「今日推薦」兩條主要使用流程，讓系統**不需要設定 AI 也能完整展示**。原 60 項 API 契約（`docs/FreshChef_API_V1.3.5.yaml`）未修改，新增內容皆為向下相容的擴充，詳見 [API 擴充說明](api_extensions.md)。

---

## 一、使用者看得到的新功能

### 庫存與效期
| 功能 | 使用方式 | 說明 |
|---|---|---|
| **效期估算** | 新增食材 → 填名稱、保存方式、購買日 → 按「估算到期日」 | 顯示建議日期、資料來源與保存建議；按「採用此日期」才會填入，不會自動覆蓋使用者輸入。查不到規則時顯示「無法估算，請依包裝標示」 |
| **估算／標示區分** | 庫存列表、詳細頁、首頁 | 日期旁顯示「估算」（虛線框）或「標示」，讓使用者分辨日期來源 |
| **保鮮提醒** | 效期通知、即將到期清單、首頁 | 每筆即期食材附「💡 建議：…」，例如「絞肉比整塊肉更不耐放」 |
| **還有剩嗎？** | 首頁 | 列出已過期或 14 天未確認的食材，提供「還有剩／已用完／刪除」；按「還有剩」後 14 天內不再詢問 |
| **用完加入採買清單** | 標記已用完、完成料理後 | 詢問是否加入採買清單；已有同名同單位的待買項目時不重複新增 |
| **營養資訊** | 健康專區 · 食材營養 | 支援食藥署「食品營養成分資料庫」2025 版（2,213 種食品），頁面附官方顯名聲明 |

### 今日推薦
| 功能 | 說明 |
|---|---|
| **食譜資料庫推薦** | 未設定 AI 時，自動改從共用食譜資料庫（`recipe_catalog`）挑選菜色；設定 AI 後行為不變 |
| **推薦排序** | ① 食材齊全且廚具齊全 → ② 食材齊全但缺廚具 → ③ 部分食材且廚具齊全 → ④ 部分食材且缺廚具；組內依「已有食材比例 → 即期食材 → 已有數量 → 難度」排序 |
| **齊全標示** | 每道菜顯示「✅ 食材齊全」或「缺 N 項：…」；缺廚具顯示「🍳 需要：…（你目前沒有）」 |
| **取消主要食材** | 推薦頁不再需要選「主要食材」 |
| **常備調味料** | 鹽、醬油、糖、油、醋、米酒、胡椒等不算缺料 |
| **食材同義詞** | 絞肉／豬五花 → 豬肉、鮮奶 → 牛奶、雞胸肉 → 雞肉、蔥 → 青蔥等，推薦、效期估算與過敏判斷共用 |
| **過敏從嚴判斷** | 過敏詞會展開同義詞與衍生品（如蛋 → 雞蛋、蛋黃、皮蛋）；芝麻過敏排除香油／麻油類；花生或芝麻過敏時，若用到一般食用油會加註提醒 |
| **少油少鹽** | 依每人份油（≤ 10 毫升）、鹽（≤ 2 克）與是否油炸判定，資料庫 94 筆中 43 筆符合。門檻為參考值，非醫學標準 |

---

## 二、修正的既有問題
- 健康檢查 `/api/v1/health` 寫死資料庫版本 0001，升級後會誤報服務異常 → 改為自動讀取 Alembic head。
- 「優先使用即期食材」勾選後沒有效果 → 已恢復。
- 食譜資料庫的來源連結沒有網址安全檢查 → 改用 `safeSource`，僅允許 http(s)。
- 備份工具只認得 0001 的 29 張表，升級後備份會失敗並漏掉 `recipe_catalog` → 改以實際資料庫表清單為準。
- 食材 `updated_at` 只在修改分類時更新 → 所有實際變動都會更新。
- 推薦回應與食譜詳細的欄位不一致 → 共用同一個序列化函式。
- CI 前端測試斷言過期、結構檢查因新增 `/recipe-catalog` 而失敗 → 新增「擴充端點」登記機制，原 60 項仍嚴格比對。

---

## 三、部署與資料匯入（升級既有環境必讀）

```powershell
# 1. 資料庫升級到 0004（新增 shelf_life_rules 表，不含資料）
uv run --locked alembic upgrade head
uv run --locked python scripts/check_db.py

# 2. 匯入保存期限規則（預設只預檢；確認後加 --apply --confirm-source 才寫入）
uv run --locked python scripts/import_shelf_life_rules.py docs/shelf_life/rules_draft.csv
uv run --locked python scripts/import_shelf_life_rules.py --apply --confirm-source docs/shelf_life/rules_draft.csv

# 3.（選用）匯入食藥署營養資料：步驟見 docs/nutrition/SOURCES.md
```

- 規則與營養資料**不會**被 migration、seed 或部署流程自動匯入，需由維運者確認後手動執行。
- 前端開發與測試請使用 Node 22（`.nvmrc`）；Node 26 會使 `scripts/check_frontend.py` 失敗。

---

## 四、資料來源與授權
| 資料 | 來源 | 筆數 | 授權／注意事項 |
|---|---|---|---|
| 保存期限規則 | 衛福部食藥署〈食材安全衛生管理〉PDF | 18 | 餐飲業用 0–5°C 標準，取天數下限；授權待上線前確認 |
| 保存期限規則 | 農業部 食農教育資訊整合平臺 | 3 | 著作權保護，僅合理引用並註明出處；畫面只顯示改寫後的建議 |
| 保存期限規則 | 美國農業部 FoodKeeper v128 | 43 | 美國聯邦政府資料；僅補台灣來源未涵蓋的品項，畫面標示「美國保存條件」 |
| 營養資料 | 食藥署 食品營養成分資料庫 2025版UPDATE1 | 2,213 | 政府資料開放授權條款第 1 版，須顯名（營養頁已附聲明） |

完整出處、原文摘錄與「上線前待確認」事項見 [docs/shelf_life/SOURCES.md](shelf_life/SOURCES.md) 與 [docs/nutrition/SOURCES.md](nutrition/SOURCES.md)。原始下載檔（FoodKeeper JSON、營養資料 ZIP）不納入 Git。

---

## 五、測試結果
| 檢查 | 結果 |
|---|---|
| 後端 pytest（含隔離 PostgreSQL 5434） | 341 passed、1 skipped（Windows 無法建立 symlink），PG 測試 15 項全過 |
| `scripts/check_structure.py` | 5/5 PASS（原 60 項 + 1 項登記擴充端點） |
| `scripts/check_repository.py --require-locks --require-git` | PASS |
| `scripts/check_frontend.py`（Node 22） | 全數 PASS |
| 前端 `npm run build` | 通過 |
| 瀏覽器 E2E（fixture profile） | 15/15 PASS |

Docker 全服務、PostgreSQL 版瀏覽器 E2E 與備份還原 job 由 GitHub Actions 執行。

---

## 六、已知限制（MVP 範圍外）
- 食材比對為「整個名稱」比對（加上同義詞表），未列入同義詞的名稱不會互相對應。
- 食譜資料庫目前 94 筆，推薦結果數量受限於資料量。
- 少油少鹽未計入火腿、起司、泡菜等本身含鹽的食材。
- 保鮮提醒為站內提醒（查詢時產生），尚無推播或 Email。
- 營養搜尋排序沿用既有規則（例如查「雞蛋」時「初卵雞蛋」排在前面）。
- 推薦頁的「我確認可傳送上述資料給設定的 AI」在資料庫推薦模式下仍需勾選。

---

## 七、主要異動檔案
- 後端：`backend/shelf_life_rules.py`、`backend/synonyms.py`、`backend/health_rules.py`、`backend/recipe_rules.py`、`backend/recipes.py`、`backend/ingredients.py`、`backend/notifications.py`、`backend/ops.py`
- 資料庫：`alembic/versions/0004_shelf_life_rules.py`
- 前端：`frontend/src/inventory.ts`、`frontend/src/recipes.ts`、`frontend/src/dashboard.ts`、`frontend/src/stock_prompts.ts`、`frontend/src/nutrition.ts`、`frontend/src/common.ts`
- 工具：`scripts/import_shelf_life_rules.py`、`scripts/schema_state.py`、`scripts/backup_restore.py`、`scripts/check_db.py`、`scripts/check_structure.py`
- 文件：`docs/api_extensions.md`、`docs/shelf_life/`、`docs/nutrition/`
