# FreshChef M5 — 五星評價與個人偏好記憶
更新日期：2026-12-22

## 安裝（Windows PowerShell / VS Code）

**使用 FreshChef-M1- 為主程式；不把另一個專案的 backend、frontend 或 schema 覆蓋上去。**
請先備份目前專案與 PostgreSQL，確認使用的 .env 為欲更新的資料庫（不是其他組員正式 DB）。
若使用「更新包」，將其解壓後的檔案覆蓋至原 FreshChef-M1- 根目錄（與 README.md 同層）。
若使用「完整專案」，解壓至新資料夾，再將原專案的 .env 複製至新根目錄。不要覆蓋原資料庫、不要重新 seed 或刪除 volume；兩個專案不要同時啟動相同埠。

在主程式根目錄操作：
```powershell
uv sync --locked
docker compose up -d --wait postgres
uv run --locked alembic upgrade head
uv run --locked python scripts/import_freshchef_catalog.py
uv run --locked python scripts/import_freshchef_catalog.py --apply
uv run --locked python scripts/check_db.py
```

M5 舊匯入指令已接到 main 官方食譜來源與正規化規則；檢查 1,723 道來源食譜，略過和既有食譜重複的菜，不刪除原有食譜或評價，保留 (source, external_id) 識別碼，可重複執行。不要使用既有的 `--replace` 指令來替代。
全新空白 DB 如尚無廚具/價格等基礎資料，依原 README 先執行 seed；已使用的 DB 不需重設。

以原本方式開兩個 VS Code 終端機啟動：
```powershell
uv run --locked uvicorn backend.main:app --host 127.0.0.1 --port 8000
```
```powershell
cd frontend
npm.cmd ci
npm.cmd run dev
```
開啟 Vite 終端機印出的網址（此主程式預設 http://127.0.0.1:5173，代理後端 8000）。若原 .env 或 Vite config 用不同埠，沿用原專案設定。
macOS 同步驟，將 npm.cmd 改為 npm；已有環境依原 README 啟動。若採完整 Docker API 映像，重新 build 後需在 API 容器執行 import_freshchef_catalog.py --apply。

## 使用與驗收

1. 登入 → 智慧料理推薦 → 查看食譜資料庫；可搜尋料理名、選擇菜系或按顯示更多。
2. 點 1～5 顆星，API 成功才顯示已儲存；再點其他星數即可修改。同一道不同推薦快照共享星等。
3. 到料理日記確認已評價料理，即使沒有按「完成料理」仍會出現；評價不扣庫存，也不等於料理已完成。
4. 回到推薦，勾選「套用偏好」再重新生成；4–5 星優先、1–2 星隱藏，相關食材、菜系影響排序。關閉開關時不套用偏好但仍顯示星等，過敏與忌口篩選永遠優先。
5. 一週食譜規劃有兩種玩法：
   - 原預算方案：保留原 7 道完整晚餐候選，再擴充至多 5 道具完整同名、同單位報價的目錄食譜。確保在預算內，優先多樣性，再比較星等偏好及整包成本。可評價已保存計畫中的料理，更新後的偏好影響**新建立**的方案。
   - 不估價・偏好一週食譜：直接從匯入目錄推薦七天，優先高偏好，適用報價不完整時；只使用已擁有廚具且通過家庭限制的食譜。若不足七道則可能重複。非預算計畫、不存週快照；評價本身仍存 DB。
6. 重新整理與登出再登入，評價仍存在；用另一個會員登入，評價與日記互不影響。

### 偏好權重
| 評價 | 同道菜直接分數 |
|---|---:|
| 1 星 | -8 |
| 2 星 | -4 |
| 3 星 | 0 |
| 4 星 | +4 |
| 5 星 | +8 |

未評價食譜根據已評價的非調味料食材和菜系計算關聯分數（同義詞正規化、每項評價投票縮減），避免只重複同一道菜。今日推薦遵照 M4 開關與順位，週食譜保留原本的偏好權重；既有明確需求和安全條件仍先篩選。星等不是過敏或忌口設定。評價不重新訓練 LLM、不需要 Colab，模型可停用仍能使用。舊版推薦快照沒有來源固定 ID，無法可靠推斷與目錄哪一道是同菜；其評價依舊快照識別碼保存，不會用相同菜名強行合併。

### 資料與限制
- 原始來源資料：FreshChef-recipes-db.zip 中 database/recipes/catalog/freshchef_catalog.json；本更新保留原 JSON 及其來源、授權資訊，未加工或編造新食譜。
- Alembic 0008 新增 recipe_ratings 與 recipes.preference_key / preference_features。會員與識別碼組成主鍵；星等 CHECK 約束為 1–5；會員和快照使用複合外鍵。原料理日記與庫存資料不刪除。已評價的同一道料理在日記中合併顯示，原完成事件留在 cooking_history。
- 匯入資料有些未標示真實人份或時間，來源提供的 servings 僅能作原始資料參考；請核對份量、調味料、過敏原及廚具。評價只代表個人口味。
- 原展示價格的名稱及單位不足以完整匹配任何匯入食譜；不會編造報價或把不確定重量換算成價格。預算模式仍可由食材偏好影響原 7 道菜，新增正確報價後才可納入直接符合的目錄食譜。另一個「不估價」模式不受報價限制。
- 既有已存預算計畫不會因修改評價自動改菜或重算預算；請重新建立。
- 安裝前備份；不提供破壞性 downgrade。

## 驗收指令

```powershell
uv run --locked python scripts/check_structure.py
uv run --locked python scripts/check_release_manifest.py
uv run --locked pytest -q
cd frontend
npm.cmd run build
```
完整 PG 測試依原 README 的隔離資料庫流程啟用 FRESHCHEF_PG_TEST=1，禁止指向正式庫。

### 2026-12-22 原 M5 更新包驗證（非本次合併結果）
- 1,723/1,723 道目錄食譜可轉成推薦候選，來源 JSON 與使用者提供檔案逐位元相同。
- 422 個 pytest 測試通過，19 個需隔離 PostgreSQL 的測試略過，另有 247 個 subtests 通過。
- TypeScript 型別檢查、Vite production build、前端離線邏輯檢查，以及 60/60 原始 API 靜態契約檢查通過。
- Alembic 0008 唯一 head，已檢查 0007 → 0008 產生的 PostgreSQL DDL；本環境沒有可用的 PostgreSQL/Docker，未實際執行資料庫 migration、真實會員 API 整合測試或瀏覽器 E2E。已附隔離 PG 驗收測試 `tests/test_pg_recipe_preferences.py`。請於本機備份後執行遷移並驗收。
- 測試使用可用的已安裝依賴；受網路限制未重新下載完整鎖檔依賴。未修改 uv.lock 或 package-lock.json。
