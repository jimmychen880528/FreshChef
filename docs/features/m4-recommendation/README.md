# M4 工作交接（給 agent 和組員看）

M4 是 FreshChef 的今日推薦與食譜庫後端。使用者會在兩台電腦（學校、家裡）輪流工作，這份文件讓兩邊的 agent 接得上進度。

更新日期：2026-12-29（學校電腦）

## 給 agent：開始時
1. 先讀完這份文件。
2. 用 git 核對。文件可能過期，**以 git 的實際狀態為準**：
   ```
   git status --short --branch
   git remote -v
   git fetch --all
   git log --oneline -8
   ```
3. 本機沒有未提交的改動時，才 `git pull --ff-only`。有改動或兩邊分岔時，先告訴使用者，不要自行覆蓋、重設或強制推送。
4. 用幾句話告訴使用者：另一台電腦上次做了什麼、目前進度、建議的下一步。不要叫使用者重講背景。

## 給 agent：結束時
使用者說「更新進度」或工作告一段落時：
1. 改上面的「更新日期」和是哪台電腦。
2. 更新「目前進度」「待辦」「已決定」「等使用者決定」，移除做完或過期的內容。
3. 在「工作紀錄」最上面加一筆：日期、哪台電腦、做了什麼、測試結果、做到一半的事。只留最近 10 筆。
4. 沒測過的要寫「未測」，不要寫成完成。
5. 徵得使用者同意後，和該次工作一起 commit，推送到使用者的 fork。**沒推送，另一台電腦就看不到。**

## 目前進度

### 版本
- 團隊 `main`：`f45f4a4`（12/25，後端重構完成）。
- 已把它合併進 `feature/expiry-mvp`（合併 commit `64e30f1`）。
- 還沒進團隊 `main` 的 M4 功能：`5556266`（官方食譜查重後匯入、飲食限制補上醬料與湯底）。

### 已完成
1. **合併團隊 main**：匯入路徑改用重構後的位置，保留 `SAME_DISH` 查重清單。
2. **M4 程式排版**：24 個檔案，只改排版，已比對程式邏輯和註解與排版前相同。
3. **整理 `database/recipes/`**：159 個檔案減為 105 個，約 21 MB 降到 6.5 MB。
   - 分成 `gov/`、`original/`、`opendata/`、`common_ingredients/`、`db/`。
   - 刪除 `data.sql`（可用 `build_sql.py` 產生）、重複的 catalog、47 個和 JSON 內容相同的 CSV、`w2_audit/`、壞掉的 `import_catalog.py`。
   - 刪除 4 支舊腳本：`enrich_recipe_catalog`、`import_wikibooks_recipes`、`normalize_catalog_traditional`、`restore_wikibooks_content`。
   - 1,894 道原始食譜與授權說明都保留。舊檔可從 fork 的 `recipes-db` 分支（`a1a3704`）或 git 歷史找回，所以不要刪那個分支。

如果 git 裡看不到第 2、3 項，代表還沒從另一台電腦推送過來，先問使用者，不要重做。

檢查結果：1031 個測試通過、123 個略過；架構規則 15 項全過；匯入腳本試跑正常。

## 待辦
- [ ] 開 Docker，補跑被略過的 PostgreSQL 測試。
- [ ] 推送前通知組員，排版改動的行數多，容易衝突。
- [ ] 由使用者決定何時送 PR 到團隊 `main`。
- [ ] 團隊 PR #24（食材名稱統合）合併後，重跑推薦與食材比對的測試。
- [ ] 團隊 PR #23 也改了 `diets.py`，合併時可能衝突。

## 已決定
- `data/recipes/` 的 4 個檔案都保留，M5 的那份不動。
- 不改寫 git 歷史來縮小倉庫，會影響所有組員。

## 等使用者決定
- `database/recipes/待確認.md` 裡的食譜來源與份量問題。

## 工作紀錄

### 2026-12-29 學校電腦
- 合併團隊 main、M4 程式排版、整理 `database/recipes/`、建立這份交接文件。
- 測試：1031 個通過，123 個略過（沒開 PostgreSQL）。
- 做到一半的事：無。

<!-- 範本
### YYYY-MM-DD 家裡電腦
- 做了什麼、改了哪些檔案：
- 測試：
- 做到一半的事：
-->

## 和使用者合作的規則
- 一律用繁體中文回覆，先講結論，用白話說明。
- commit、push、開 PR 前都要先得到同意。是否送 PR 到團隊 main 由使用者決定。
- 推送要少而完整：同一件事整理成一筆 commit，累積後一次推送，不要每改一小段就推。
- 刪除檔案前先列清單和理由，等使用者確認。
- **放寬過敏原比對一定要先問使用者**，不能自行決定。
- M5 的檔案不要動，除非使用者明確要求：`backend/recipes/**/{taste,rating,rating_store,preferences}.py`、`data/recipes/freshchef_catalog.json`、`scripts/import_freshchef_catalog.py`。
- 倉庫是公開的：金鑰、帳號、個資、私下的評語不寫進任何會提交的檔案，包括這份文件。

## 倉庫
- 使用者的 fork：`jimmychen880528/FreshChef`，工作分支 `feature/expiry-mvp`。
- 團隊：`ppuus1y-crypto/FreshChef`，主線 `main`。
- 每台電腦的 remote 名稱可能不同，先看 `git remote -v`。

## M4 的位置
| 內容 | 位置 |
|---|---|
| 推薦、對話、排序、上網找食譜、API | `backend/recipes/` |
| 飲食限制、過敏原、食材比對 | `backend/food_knowledge/domain/` 的 `diets.py`、`allergens.py`、`matching.py` |
| 正式食譜檔 | `data/recipes/` |
| 食譜原始資料（網站執行時不讀） | `database/recipes/`，說明見該資料夾的 README.md |
| 功能說明與決定 | `docs/features/m4-recommendation/` |
| 專案結構 | `docs/architecture/codebase-map.md` |

- 網站讀的是 PostgreSQL 的 `recipe_catalog` 表，不是 JSON 檔。
- 各模組只能透過對方的 `<模組>/api.py` 互相使用，import-linter 會檢查。

`data/recipes/` 的檔案**不要合併成一個**，來源、授權和匯入規則都不同：

| 檔案 | 道數 | 來源 | 匯入腳本 |
|---|---|---|---|
| `recipe_library_w2.json` | 1,585 | AI 撰寫，未試做 | `scripts/import_recipe_library.py` |
| `official_recipes.json` | 1,723（預設匯入 1,006） | 多為政府教材 | `scripts/import_official_recipes.py` |
| `wikibooks_curated.json` | 94 | 維基教科書，CC BY-SA 4.0 | `scripts/import_curated_recipes.py` |
| `freshchef_catalog.json` | 1,723 | M5 保留的副本，有 8 道菜系是舊的 | 只用來檢查 |

匯入腳本預設只檢查，加 `--apply` 才寫入。先匯入食譜庫，再匯入官方食譜。不要加 `--replace`，會刪掉其他來源的食譜。

## 換一台電腦
`.env`、資料庫內容、`instance/` 都不在 git 裡，每台電腦要自己準備：
1. 依 `.env.example` 建立 `.env`，金鑰由使用者自己填，不要請使用者把金鑰貼到對話。
2. 開啟 Docker Desktop，啟動資料庫：`docker compose up -d`。
3. 安裝與更新資料表：
   ```
   uv sync --locked --python 3.12
   uv run --locked python -m playwright install --no-shell chromium
   uv run alembic upgrade head
   ```
4. 需要食譜資料時，再執行上面的匯入腳本。

## 改完程式要檢查
```
uv run pytest -q
uv run python scripts/check_structure.py
uv run python scripts/check_repository.py
```
- 沒開 PostgreSQL 時會略過一批測試，回報時要說清楚略過多少。
- 排版用 Ruff，不加進專案相依套件：`uvx ruff format --isolated --line-length 120 --target-version py312 <檔案>`。只排 M4 的檔案；大型詞彙表用 `# fmt: off` / `# fmt: on` 包住，不要拿掉。
