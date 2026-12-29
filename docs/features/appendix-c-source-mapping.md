# 附錄 C　原始功能筆記與本 SRS 的對照

> 這個目錄過去以「交付批次」（M2、W1、W2）為單位存放功能筆記，內容混合了需求、設計、操作步驟與交付紀錄。現在需求已依 SRS 結構重寫，原始筆記移到 [archive/](archive/)，不再維護。各功能節最後一小節「來源對照」列出每個原始段落轉入的位置。

## C.1 檔案對照

| 原始位置（改版前） | 現在位置 | 轉入的 SRS 章節 |
|---|---|---|
| `docs/features/m2-photo-intake/overview.md` | [archive/photo-intake/overview.md](archive/photo-intake/overview.md) | [4.2 拍照辨識入庫](04-system-features/02-photo-intake.md)；效期估算部分見 [4.3](04-system-features/03-inventory.md) |
| `docs/features/m2-photo-intake/local-setup.md` | [archive/photo-intake/local-setup.md](archive/photo-intake/local-setup.md) | 4.2（外部服務設定）；操作步驟屬營運，見[本機環境](../operations/setup-local.md) |
| `docs/features/m2-photo-intake/category-lexicon.md` | [archive/photo-intake/category-lexicon.md](archive/photo-intake/category-lexicon.md) | 4.2（FR-M2-03 分類投影與詞表） |
| `docs/features/m3-inventory/w1-api-draft.md` | [archive/inventory/api-draft.md](archive/inventory/api-draft.md) | [4.3 庫存與效期](04-system-features/03-inventory.md) |
| `docs/features/m4-recommendation/ai-recipes-chat.md` | [archive/recommendation/ai-recipes-chat.md](archive/recommendation/ai-recipes-chat.md) | [4.4 今日推薦、對話與飲食限制](04-system-features/04-recommendation.md) |
| `docs/features/m4-recommendation/diets.md` | [archive/recommendation/diets.md](archive/recommendation/diets.md) | 4.4（FR-M4-06 與 BR-M4 的 20 種飲食限制表） |
| `docs/features/m4-recommendation/w1-expiry-mvp.md` | [archive/recommendation/expiry-estimation.md](archive/recommendation/expiry-estimation.md) | 效期與保存規則見 4.3；推薦排序與少油少鹽見 4.4 |
| `docs/features/m4-recommendation/w2-today-recommendation.md` | [archive/recommendation/today-recommendation.md](archive/recommendation/today-recommendation.md) | 4.4 |
| `docs/features/m5-preference/preference-memory.md` | [archive/preference/preference-memory.md](archive/preference/preference-memory.md) | [4.5 評價與偏好](04-system-features/05-preference.md) |
| `docs/features/m6-weekly-menu/README.md` | [archive/weekly-menu/weekly-menu.md](archive/weekly-menu/weekly-menu.md) | [4.6 一週菜單](04-system-features/06-weekly-menu.md) |
| `docs/features/m7-shopping-pricing/integration.md` | [archive/shopping-pricing/store-integration.md](archive/shopping-pricing/store-integration.md) | [4.7 採買與比價](04-system-features/07-shopping-pricing.md) |

M1、營養、後台沒有原始功能筆記；4.1、4.8、4.9 的來源是 PRD 與程式碼。

## C.2 命名規則的改變

| 項目 | 舊做法 | 新做法 |
|---|---|---|
| 目錄名稱 | 以交付批次與模組代號開頭（`m4-recommendation`） | 以功能命名（`recommendation`） |
| 檔名 | 以週次或批次開頭（`w1-api-draft.md`、`w2-today-recommendation.md`），或一律 `README.md` | 描述內容（`api-draft.md`、`today-recommendation.md`、`weekly-menu.md`） |
| SRS 章節檔 | 無 | 兩位數字序號加功能名（`03-inventory.md`），序號即第 4 章的節號（4.3） |
| 需求 ID | `FR-M3-01`（不變） | `FR-M3-01`（不變；ID 與檔名序號是兩套編號，ID 沿用 PRD） |

## C.3 搬移的影響

文件與程式中對舊路徑的引用（PRD、`docs/api_extensions.md`、`docs/architecture/`、`CHANGELOG.md`、`backend/food_knowledge/domain/diets.py` 的註解）已一併改到新路徑。歸檔筆記內部的相對連結也已重新計算。
