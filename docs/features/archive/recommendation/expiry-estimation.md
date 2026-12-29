# FreshChef W1 更新：今日推薦與食譜資料庫推薦（MVP）

分支：`feature/expiry-mvp`｜更新日期：2026-12-18｜基於 V1.3.5 Batch 16

本次以 MVP 為目標，補齊 **M4 今日推薦** 的主要流程，讓系統**不需要設定 AI 也能完整展示**。原 60 項 API 契約（`docs/FreshChef_API_V1.3.5.yaml`）未修改，新增內容皆為向下相容的擴充，詳見 [API 擴充說明](../../../api_extensions.md)。

> **2026-12-18 調整：移除效期與庫存（M3）的 W1 功能。** 依分工，庫存與效期由 M3 負責同學實作。本分支先前加入的效期估算（`shelf_life_rules` 規則表與匯入腳本）、保鮮提醒 tip、估算／標示標記、首頁「還有剩嗎？」、用完後詢問加入採買清單已移除；庫存、首頁、效期通知相關檔案還原為 Batch 16 的版本（`/ingredients/estimate-expiry` 恢復為一律回「無法估算」）。今日推薦仍讀取現有的庫存資料，待 M3 完成後改接 M3 提供的函式。

---

## 一、使用者看得到的新功能

### 今日推薦
| 功能 | 說明 |
|---|---|
| **食譜資料庫推薦** | 未設定 AI 時，自動改從共用食譜資料庫（`recipe_catalog`）挑選菜色；設定 AI 後行為不變 |
| **推薦排序** | ① 食材齊全且廚具齊全 → ② 食材齊全但缺廚具 → ③ 部分食材且廚具齊全 → ④ 部分食材且缺廚具；組內依「已有食材比例 → 即期食材 → 已有數量 → 難度」排序 |
| **齊全標示** | 每道菜顯示「✅ 食材齊全」或「缺 N 項：…」；缺廚具顯示「🍳 需要：…（你目前沒有）」 |
| **取消主要食材** | 推薦頁不再需要選「主要食材」 |
| **常備調味料** | 鹽、醬油、糖、油、醋、米酒、胡椒等不算缺料 |
| **食材同義詞** | 絞肉／豬五花 → 豬肉、鮮奶 → 牛奶、雞胸肉 → 雞肉、蔥 → 青蔥等，推薦與過敏判斷共用 |
| **過敏從嚴判斷** | 過敏詞會展開同義詞與衍生品（如蛋 → 雞蛋、蛋黃、皮蛋）；芝麻過敏排除香油／麻油類；花生或芝麻過敏時，若用到一般食用油會加註提醒 |
| **少油少鹽** | 依每人份油（≤ 10 毫升）、鹽（≤ 2 克）與是否油炸判定，資料庫 94 筆中 43 筆符合。門檻為參考值，非醫學標準 |

### 其他
| 功能 | 說明 |
|---|---|
| **營養資訊** | 健康專區 · 食材營養支援食藥署「食品營養成分資料庫」2025 版（2,213 種食品），頁面附官方顯名聲明 |

---

## 二、修正的既有問題
- 健康檢查 `/api/v1/health` 寫死資料庫版本 0001，升級後會誤報服務異常 → 改為自動讀取 Alembic head。
- 「優先使用即期食材」勾選後沒有效果 → 已恢復。
- 食譜資料庫的來源連結沒有網址安全檢查 → 改用 `safeSource`，僅允許 http(s)。
- 備份工具只認得 0001 的 29 張表，升級後備份會失敗並漏掉 `recipe_catalog` → 改以實際資料庫表清單為準。
- 推薦回應與食譜詳細的欄位不一致 → 共用同一個序列化函式。
- CI 前端測試斷言過期、結構檢查因新增 `/recipe-catalog` 而失敗 → 新增「擴充端點」登記機制，原 60 項仍嚴格比對。

---

## 三、部署與資料匯入（升級既有環境必讀）

```powershell
# 資料庫升級到 0006（0005 建立的 shelf_life_rules 表會在 0006 刪除，表內規則一併刪除）
uv run --locked alembic upgrade head
uv run --locked python scripts/check_db.py

#（選用）匯入食藥署營養資料：步驟見 docs/database/nutrition-sources.md
```

- 營養資料**不會**被 migration、seed 或部署流程自動匯入，需由維運者確認後手動執行。
- 前端開發與測試請使用 Node 22（`.nvmrc`）；Node 26 會使 `scripts/check_frontend.py` 失敗。

---

## 四、資料來源與授權
| 資料 | 來源 | 筆數 | 授權／注意事項 |
|---|---|---|---|
| 營養資料 | 食藥署 食品營養成分資料庫 2025版UPDATE1 | 2,213 | 政府資料開放授權條款第 1 版，須顯名（營養頁已附聲明） |

完整出處與「上線前待確認」事項見 [docs/database/nutrition-sources.md](../../../database/nutrition-sources.md)。原始下載檔（營養資料 ZIP）不納入 Git。

---

## 五、測試結果
移除 M3 功能後需重新執行下列檢查；先前 341 passed 的結果包含已移除的效期測試，不再適用。

| 檢查 | 指令 |
|---|---|
| 後端 pytest（含隔離 PostgreSQL 5434） | `uv run --locked pytest` |
| 結構檢查 | `uv run --locked python scripts/check_structure.py` |
| 儲存庫檢查 | `uv run --locked python scripts/check_repository.py --require-locks --require-git` |
| 前端（Node 22） | `uv run --locked python scripts/check_frontend.py`、`npm run build` |

Docker 全服務、PostgreSQL 版瀏覽器 E2E 與備份還原 job 由 GitHub Actions 執行。

---

## 六、已知限制（MVP 範圍外）
- 食材比對為「整個名稱」比對（加上同義詞表），未列入同義詞的名稱不會互相對應。
- 食譜資料庫目前 94 筆，推薦結果數量受限於資料量。
- 少油少鹽未計入火腿、起司、泡菜等本身含鹽的食材。
- 今日推薦目前直接讀 `ingredients` 表；M3 的庫存函式（如 `get_remaining_batches`）完成後需改接。
- 營養搜尋排序沿用既有規則（例如查「雞蛋」時「初卵雞蛋」排在前面）。
- 推薦頁的「我確認可傳送上述資料給設定的 AI」在資料庫推薦模式下仍需勾選。

---

## 七、主要異動檔案
- 後端：`backend/food_knowledge/domain/synonyms.py`、`backend/food_knowledge/domain/health.py`、`backend/recipes/domain/rules.py`、`backend/recipes/interface/router.py`、`backend/ops/router.py`
- 資料庫：`alembic/versions/0003`～`0004`（食譜資料庫，接在組員 M3 的 `0002` 之後）；`0005` 建立、`0006` 移除 `shelf_life_rules`
- 前端：`frontend/src/recipes.ts`、`frontend/src/nutrition.ts`
- 工具：`scripts/schema_state.py`、`scripts/backup_restore.py`、`scripts/check_db.py`、`scripts/check_structure.py`
- 文件：`docs/api_extensions.md`、`docs/database/nutrition-sources.md`
