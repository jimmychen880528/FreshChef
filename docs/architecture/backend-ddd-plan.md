# FreshChef 後端 DDD 重構規劃（討論稿）

> 狀態：**步驟 0-14 已於 2026-12-25 執行完畢**（`recipes` 與 `meal_planning` 的戰術 DDD 深化除外），結果見 [§0 執行結果](#0-執行結果2026-12-25)；§1-§11 是執行前的決策紀錄，保留原貌。
> 基準（執行前）：分支 `refactor/architecture-restructure`，HEAD `c237799`；`backend/` 共 78 個 `.py`（不含 `m2/`），ORM 32 張表在單一 `models.py`。
> 取代範圍：[codebase-map.md](codebase-map.md) 原先 §3 的後端目標結構（feature-sliced 的 `modules/`）改以本文為準。
> 相關文件：[class-diagrams.md](class-diagrams.md)（ORM 與模組依賴圖）、[api-map.md](api-map.md)、[review-2026-12-24.md](review-2026-12-24.md)（已知問題）、[system-design.md](system-design.md)。
> 方向：owner 要求採用標準 DDD（策略設計 + 戰術設計），資料夾不必固定兩層，選最合適的版型。
> 本文所有跨 context 依賴數字來自對 `backend/**/*.py` 的 `ast` 掃描（只算 `from .x import`，不含 `m2/`）。

---

## 0. 執行結果（2026-12-25）

> 本文其餘章節（§1-§11）是執行前寫的決策紀錄，保留原貌，內文的「提案」「尚未」「現況」都指執行前。實際結果以本節與程式碼為準。目前的目錄樹見 [codebase-map.md](codebase-map.md)，類別與依賴圖見 [class-diagrams.md](class-diagrams.md)。

### 0.1 步驟對照

分支 `refactor/architecture-restructure`，commit 範圍 `f8ee6dc..16da594`。每一步都是獨立 commit；護欄是 `tests/test_api_snapshot.py`（86 條路由、順序與 OpenAPI 雜湊）與 `tests/test_models_equivalence.py`（32 張表逐表比對），每一步都要維持綠燈。

| 步 | 內容 | 狀態 | commit |
|---:|---|---|---|
| 0 | 基線：路由、路由順序、OpenAPI 雜湊快照（`scripts/api_snapshot.py`） | 完成 | `f8376e3`（規劃書本身是 `3b1fd04`） |
| 1 | `kernel/` 共用核心 | 完成 | `d9e616b` |
| 2 | `integrations/`（http、llm、mail） | 完成 | `e1131d3` |
| 3 | ORM 依 context 拆檔；`models.py` 變註冊表；先加 schema 等價測試 | 完成 | `0b03263`（護欄）、`3c58463` |
| 4 | `food_knowledge/` | 完成 | `5cab13c` |
| 5 | `identity/` | 完成 | `985a53f` |
| 6 | `nutrition/`（6a）、`household/` 並拆 `masters`（6b） | 完成 | `6c24eb4`、`32a4150` |
| 7 | `inventory/` 完整 DDD 試點 | 完成 | `6528804` |
| 8 | `notifications/` | 完成 | `9705602` |
| 9 | `pricing/` | 完成 | `d8f4d3e` |
| 10 | `intake/`（M2 ACL） | 完成 | `4719803` |
| 11 | `shopping/` | 完成 | `6b1b822` |
| 12 | `recipes/` | 搬移完成；戰術 DDD 未做 | `99ed2ff` |
| 13 | `meal_planning/` | 搬移完成；戰術 DDD 未做 | `6381c4a`（先改走各 context 的 api）、`0b73dd6` |
| 14 | `ops/`、schemas 歸位、移除全部舊路徑 | 完成，但與規劃不同（見下） | `40a85b4`、`16da594` |

結果：`backend/` 根層只剩 `__init__.py`、`main.py`、`models.py`，加上 `kernel`、`integrations`、12 個 bounded context 的 package，以及 vendored 的 `m2` 與 `data`。

### 0.2 與規劃不同的地方

| 規劃 | 實際 |
|---|---|
| 步驟 10 `intake` 在 11 `shopping` 之前 | 先做 `shopping`（`6b1b822`），再做 `intake`（`4719803`）；兩者互不依賴，順序對調沒有影響 |
| 步驟 6 一個 commit | 拆成 6a `nutrition`、6b `household`（同時把 `masters` 拆成 `household/kitchenware.py` 與 `food_knowledge/interface/admin_router.py`） |
| 永久保留 7 個舊路徑 shim | **全部刪除**（`16da594`）：57 個 `sys.modules` 別名、3 個相容模組、空的 `core/` 與 `api/` 一起移除；tests、scripts、e2e、deploy、alembic 都改寫到新路徑。根層由 `test_layering` 鎖成只能有 `main`、`models` |
| import-linter 契約強制（§3.6、§9.4） | **已採用**（後續 PR `refactor/finish-contexts`）：`.importlinter` 15 條契約（kernel 在最底層、integrations 不依賴領域、`*.domain` 不碰 web／ORM／HTTP 套件、12 個 context 只經 `api` 被使用），`uv run lint-imports`，`tests/test_layering.py` 內會呼叫它，所以 CI 的 pytest 也會執行（沒有另開獨立 CI 步驟）；AST 測試保留當第二道、獨立的檢查 |
| core context 都做四層 | 只有 `inventory` 是完整四層 DDD；`recipes`、`meal_planning`、`pricing`、`intake` 是務實分層。`recipes` 的規則與對話依賴 pydantic 與其他 context，放不進純 `domain/`，所以放 `application/`；`domain/` 只留給真正純的程式（`inventory`、`food_knowledge`、`pricing`） |
| 共用型別放哪裡未決（§5.5） | `StrictBody` 與共用型別放 `kernel/schemas.py`；`inventory_schemas.py` 搬進 `inventory/interface/schemas.py`（`40a85b4`） |
| `inventory/application/queries.py` | 不做，由 `infrastructure/read_queries.py` 直接投影（見 §5.5） |

### 0.3 各 context 的實際形狀

| context | 層次 | `api.py` |
|---|---|---|
| `inventory` | `domain` / `application` / `infrastructure` / `interface`（完整 DDD） | 有 |
| `food_knowledge` | `domain` / `infrastructure` / `interface` | 有 |
| `pricing` | `domain` / `infrastructure` / `interface` | 有 |
| `recipes` | `application` / `infrastructure` / `interface` | 有 |
| `meal_planning` | `application` / `infrastructure` / `interface` | 無（沒有其他 context 依賴它） |
| `intake` | `infrastructure` / `interface` | 無 |
| `identity`、`household`、`shopping` | 平鋪 | 有 |
| `nutrition`、`notifications`、`ops` | 平鋪 | 無 |

### 0.4 還沒做的事

1. **`recipes` 與 `meal_planning` 的戰術 DDD 深化（已完成務實版）**：`meal_planning/domain/` 含 `planner`（七餐規劃與計價，跨領域規則經 `ports.PlanningRules` 注入，真實實作在 `application/planning_rules.py`）、`catalog_options`、`taste`、`measures`、`allocation`、`search`；`application/planner.py` 只是綁定預設規則的薄包裝。`recipes/domain/` 含 `rules`（排序、忌口與過敏判斷、份量換算）、`taste`（偏好與星等計分）、`chat_settings`；依賴 pydantic 的 `validate_candidate`、`catalog_recipes` 在 `application/validation.py`；`interface/router.py` 只剩路由（約 300 行），推薦候選與一次推薦流程拆到 `application/candidates.py`、`application/recommend.py`。聚合與 repository port 也已補上：`recipes/domain/rating.py`（`RecipeRating` 聚合與 `RatingRepository`）、`recipes/domain/cooking.py`（冪等的 `CookingRecord` 與可用食材規則）、`meal_planning/domain/meal_plan.py`（`MealPlan` 聚合與 `MealPlanRepository`），SQLAlchemy 實作在各自的 `infrastructure/repositories.py`／`repository.py`，用例在 `recipes/application/completion.py`。食譜資料也已包成聚合：`recipes/domain/recipe.py` 的 `SavedRecipe`（連同食材、步驟、廚具）、`Recommendation`、唯讀的 `CatalogEntry`，以及 `RecipeRepository`／`CatalogRepository` port；`infrastructure/repositories.py` 的 `SqlRecipeRepository`、`SqlCatalogRepository` 負責 ORM 對應。`recipes` 的 application、interface 與 `api.py` 已不再直接寫 SQLAlchemy 查詢。
2. ~~`inventory` 的跨 context 原生 SQL~~ **已解決**：儀表板的待採買數改由 `main.py` 註冊 `shopping.api.pending_count`（`inventory.api.set_pending_shopping_counter`），inventory 不再碰 `shopping_items`。原描述：：`inventory/infrastructure/read_queries.py` 的 `pending_shopping_count` 仍直接查 `shopping_items`（程式內有 TODO）。`shopping.api` 已存在，但 `shopping` 依賴 `inventory.api`，讓 `inventory` 反向 import 會形成 context 層級的環；要先決定改由呼叫端組裝，或抽出讀取 port。
3. **`IngredientUsageLog` 仍沒有 ORM class**：`ingredient_usage_logs` 由 `SqlStockBatchRepository.save` 以 `text()` 寫入，所以 ORM 是 32 張表、DB 是 33 張。
4. ~~`identity` 與 `household` 互相 import 對方的 `api`~~ **已解決**：註冊時 identity 不再呼叫 household，改成 `identity.api.on_member_registered` 訂閱點，由組裝點 `main.py` 接上 `household.api.create_default_settings`；`tests/test_layering.py::test_contexts_do_not_depend_on_each_other_in_a_cycle` 會擋住任何新的 context 循環。
5. ~~import-linter 不採用~~ **已採用**，見 §0.2。
6. **行為變更類**（仍是各自獨立 PR）：`FOR UPDATE` 鎖拆分、notifications GET 寫入、normalize 單一化。
7. **repo 層級命名**（不屬於 backend 搬移）：見 [codebase-map.md](codebase-map.md) §4。

### 0.5 心得

- **機械搬移用工具，不手改**。每一步先用腳本做 `git mv`，再批次改寫 import（絕對、相對、以及測試裡的字串 monkeypatch 目標），最後用 `ast` 掃描找漏網的引用。最後一個 commit 動了 178 個檔，手改一定漏；字串目標漏掉時測試還會「綠但沒測到」。
- **先立護欄，再動刀**。路由快照與 ORM 等價測試在第一個搬移之前就先 commit；之後每一步只要這兩個測試沒變就能繼續，路由順序（`/expiring` 在 `/{id}` 前）這類隱性行為也被鎖住。
- **別名 shim 是過渡工具，不是終點**。搬移期間用 `sys.modules` 別名讓舊測試與 deploy 路徑不必同時改；別名必須是模組本身，不能是 `import *`，否則 monkeypatch 會打到兩份物件。全部搬完後一個 commit 清光（`16da594`），比長期留著便宜。
- **規則寫成測試，才會一直成立**。`test_layering` 含一個故意製造違規、確認會被抓到的探針測試，避免掃描器壞掉卻一直綠。
- **務實分層勝過一律四層**。`domain/` 只放真正純的程式；依賴 pydantic 或別的 context 的規則放 `application/`。判準是「看資料夾就知道改動範圍」，不是層數。
- **跨 context 只剩 `api` 一條路之後，耦合才看得清楚**。這也讓模組圖看不見的原生 SQL 與 `identity` / `household` 的環（已解開）浮出來。
- **搬移與行為分開**。已知缺陷（例如 `estimate_expiry` 溢位時兩個端點狀態碼不同）照舊保留，另開步驟處理。

---

## 1. 結論與取捨

1. **版型：context-first、深度可變（混合式）**。頂層一律是 `backend/<context>/`；有真實領域規則的 context 才長出 `domain / application / infrastructure / interface` 四層，薄 CRUD 的 context 維持平鋪的 `router.py / service.py / models.py / schemas.py`。最深 3 層：`backend/<context>/<layer>/<file>.py`（外部系統適配器多於 3 檔時允許多一層 `infrastructure/<adapter>/`）。
2. **12 個 bounded context + 1 個極小的 shared kernel + 1 個 `integrations/`**：`identity`、`household`、`food_knowledge`、`inventory`、`intake`、`recipes`、`meal_planning`、`shopping`、`pricing`、`nutrition`、`notifications`、`ops`。
3. **Core domain 4 個**（值得投資戰術 DDD）：`inventory`、`recipes`（推薦與對話）、`meal_planning`、`pricing`。Supporting 5 個：`household`、`food_knowledge`、`intake`、`shopping`、`nutrition`。Generic 3 個：`identity`、`notifications`、`ops`。
4. **試點 = `inventory`**：有真實不變條件（已用完不可恢復、別名不重複建批、效期來源）、耦合中等（下游 4 個 context，上游只有 `food_knowledge`），而且 `ingredients.py` 是 router + service + raw SQL 三合一的典型。`meal_planning` 是第二波，因為它上游依賴 5 個 context，現在動不划算。
5. **戰術 DDD 只在 2 個 context 做「完整版」**（`inventory` 試點、`meal_planning` 第二波）：富聚合物件、不依賴 ORM 的 domain、ORM 與 domain 之間的 mapper。其餘用「務實版」：純函式 + value object + SQLAlchemy model 兼當 persistence model + 薄 repository。這是刻意的：這個專案 80% 是「一個請求、一個交易、讀寫幾張表」，聚合物件在那裡只是多一層搬運。
6. **Domain event 先命名、不蓋事件匯流排**。聚合內累積 event 物件（`pull_events()`），由 application 層在同一交易內同步處理；目前只有 `StockStatusChanged`（取代 `ingredient_usage_logs` 的 raw SQL）有真消費者。出現第二個訂閱者再抽 bus。
7. **跨 context 只能經對方的 `api.py`（application 層公開面）**；ORM 與 infrastructure 不可碰。現況有 24 組跨 context 依賴（72 條模組級 import，另有約 12 個模組直接用別人的 ORM），§6 逐條列出解法。以 import-linter 在 CI 強制，初期 report-only，搬完一個 context 才轉 blocking。
8. **刻意不做**：不改 API path / operation_id / env 名稱 / DB schema；搬移階段不改行為；不拆微服務；不導入 CQRS 基礎設施或 event sourcing（只在 `inventory` 的列表查詢做「讀取側直接 SQL」的輕量分離）；不把 `backend/m2` 與 `backend/data` 搬動；`FOR UPDATE` 鎖拆分等行為決策不夾帶進搬移。
9. **成本**：全部約 **116 小時**（§8 逐步估計），其中試點 `inventory` 約 28 小時（單純搬檔只要 6 小時，差額是戰術 DDD 的價格）。收益：改動範圍可由資料夾判斷；跨 context 耦合由工具擋住；核心規則可脫離 DB 做單元測試。
10. **需要你先決定的 3 件事**：D1 戰術 DDD 的範圍（建議如上：試點完整、其餘務實）；D2 `food_knowledge` 是獨立 context 而非 shared kernel（建議獨立）；D3 食譜庫是否與推薦拆開（建議現在不拆）。完整清單見 §11。

---

## 2. 策略設計（Strategic Design）

### 2.1 子領域分類

| Context | 類型 | 為什麼 | 投資策略 |
|---|---|---|---|
| `inventory` 食材庫存 | **Core** | 產品名稱就是「AI 冰箱」；效期、狀態、別名合併是別的產品沒有的規則 | 完整戰術 DDD（試點） |
| `recipes` 食譜推薦 | **Core** | 把「庫存 + 忌口 + 偏好 + 廚具」變成推薦，是賣點；規則多（`recipe_rules` 443 行、`recipe_chat` 405 行） | domain 純函式 + value object，application 拆用例；不做 ORM mapper |
| `meal_planning` 一週菜單 | **Core** | 預算、庫存扣抵、簽章草稿、swap/confirm；演算法 319 行 | 第二波完整 DDD（`WeeklyPlan` 聚合） |
| `pricing` 比價 | **Core（偏供應面）** | 即時比價與驗證價是差異化功能，但價值在資料與穩定性而非領域規則 | 務實：`Quote` value object + 報價選擇純函式；爬蟲留在 infrastructure ACL |
| `household` 家庭 | Supporting | 成員與忌口是推薦的輸入，規則簡單 | 務實，平鋪 |
| `food_knowledge` 食物知識 | Supporting（但是其他人的語言來源） | 同義詞、過敏原、飲食限制、儲存規則；安全關鍵，但沒有生命週期，是參考資料 + 純函式 | domain 純函式 + 資料檔；不做聚合 |
| `intake` 拍照入庫 | Supporting | 價值在 m2 引擎與 Gemini，宿主只做接線與額度 | ACL + 務實 |
| `shopping` 採買清單 | Supporting | 清單合併規則小（取最大需求不累加），但有 restock / repurchase | 務實，平鋪；第三波可升級 |
| `nutrition` 營養 | Supporting | 一張表、一個查詢端點、一支匯入腳本 | 務實，平鋪 |
| `identity` 帳號 | **Generic** | 註冊、登入、JWT、重設密碼；沒有任何 FreshChef 特有規則 | 不投資 DDD；維持平鋪；長期考慮換成現成方案 |
| `notifications` 通知 | **Generic** | 效期提醒的呈現；沒有獨立規則 | 平鋪 |
| `ops` 營運 | **Generic** | 健康檢查與系統狀態 | 平鋪 |

### 2.2 通用語言（Ubiquitous Language）與詞義衝突

同一個英文字在現行程式裡指好幾件事，這是目前最容易讀錯的地方。**詞彙只在 domain 與 application 層重新命名；API path、operation_id、DB 欄位與表名不變**，所以對外名稱（`/ingredients`、表 `ingredients`）保留，內部型別用精確的名字。

| 詞 | 現況意義 | 新的精確用語（context） |
|---|---|---|
| Ingredient | (1) 表 `ingredients` = 使用者冰箱裡的一批東西；(2) `RecipeIngredient` = 食譜需要的料；(3) `FoodCatalog` = 食材主檔 | (1) `StockBatch` 庫存批次（inventory）；(2) `RecipeIngredient`（recipes）；(3) `Food` / `FoodCatalogEntry`（food_knowledge） |
| Recipe | 表 `recipes` = 某位會員被推薦過的一份食譜快照；表 `recipe_catalog` = 全站食譜庫 | `RecommendedRecipe`（recipes，屬於會員）、`CatalogRecipe`（recipes，全站共用） |
| Preferences | 舊 `Preferences` 與新 `PreferenceProfile` 並存 | `TasteProfile`（由評價推導，recipes 的 published language） |
| Price / Offer / Quote | `PriceComparison` 表、`get_offers`、`select_quotes` | `PriceOffer`（觀測到的價格）、`Quote`（針對某需求算出的報價）（pricing） |
| Member | 會員（User）與家庭成員（FamilyMember） | `Account`（identity）與 `HouseholdMember`（household） |
| Depleted | `stock_status="depleted"` | `StockStatus.DEPLETED`「已用完」；不可回到 `REMAINING` |
| Draft / Plan | `weekly.draft` 簽章草稿；`meal_plans` 確認方案 | `PlanDraft`（未入庫、帶簽章）與 `WeeklyPlan`（已確認）（meal_planning） |
| Restock / Repurchase | `m7_restock`、`m7_repurchase` | `Restock` 買回後入庫；`Repurchase` 由已買項目重新加入清單（shopping） |
| Intake | photo-intake 與 recognize | `Recognition`（辨識，不寫庫存）、`PhotoIntake`（確認後批次入庫）（intake） |

### 2.3 Context map

箭頭方向 = 上游 -> 下游。標籤：**CS** customer-supplier、**OHS/PL** open host service + published language、**CF** conformist、**ACL** anti-corruption layer、**SK** shared kernel。

```mermaid
flowchart TB
  subgraph generic["Generic"]
    identity["identity 帳號"]
    notifications["notifications 通知"]
    ops["ops 營運"]
  end
  subgraph supporting["Supporting"]
    household["household 家庭"]
    food_knowledge["food_knowledge 食物知識"]
    intake["intake 拍照入庫"]
    shopping["shopping 採買"]
    nutrition["nutrition 營養"]
  end
  subgraph core["Core"]
    inventory["inventory 庫存"]
    recipes["recipes 推薦"]
    meal_planning["meal_planning 一週菜單"]
    pricing["pricing 比價"]
  end
  kernel["kernel 共享核心"]
  m2["backend/m2 vendored"]
  scrapers["量販 / AMIS 來源"]
  recipe_web["TheMealDB / Tavily"]
  llm["integrations/llm"]
  smtp["integrations/mail"]

  identity -->|"OHS/PL: Claims, authorized"| inventory
  identity -->|"OHS/PL"| household
  identity -->|"OHS/PL"| recipes
  identity -->|"OHS/PL"| shopping
  identity -->|"OHS/PL"| meal_planning
  food_knowledge -->|"OHS/PL: normalize, allergen, diet"| inventory
  food_knowledge -->|"OHS/PL"| recipes
  food_knowledge -->|"OHS/PL"| intake
  food_knowledge -->|"OHS/PL"| shopping
  food_knowledge -->|"OHS/PL"| meal_planning
  household -->|"CS: restrictions, tools, servings"| recipes
  household -->|"CS"| meal_planning
  inventory -->|"CS: stock pool, consume"| recipes
  inventory -->|"CS: stock snapshot"| meal_planning
  inventory -->|"CS: add_batch"| shopping
  inventory -->|"CS: add_batch"| intake
  inventory -->|"CS: expiring"| notifications
  recipes -->|"CS: missing ingredients"| shopping
  recipes -->|"CS: catalog, TasteProfile"| meal_planning
  pricing -->|"CS: live quotes"| shopping
  pricing -->|"CS: offers, quotes"| meal_planning
  shopping -->|"CS: merge_pending"| meal_planning
  kernel -.->|"SK"| inventory
  kernel -.->|"SK"| identity
  m2 -->|"ACL"| intake
  scrapers -->|"ACL"| pricing
  recipe_web -->|"ACL"| recipes
  llm -->|"OHS"| recipes
  llm -->|"OHS"| meal_planning
  smtp -->|"ACL"| identity
  ops -.->|"read only status"| llm
  ops -.->|"read only status"| smtp
```

整理成表（每條邊的模式與理由）：

| 邊 | 模式 | 理由 |
|---|---|---|
| `identity` -> 全部 | OHS + PL（`Claims`、`authorized`、`audit`） | 全站同一套登入；下游只能 conformist，沒有談判空間 |
| `food_knowledge` -> inventory / recipes / intake / shopping / meal_planning | OHS + PL（純函式 `canonical`、`norm`、`allergens_of`、`diet_blocks`） | 一份語言給所有人；改正規化會影響配對結果，所以需要版本與 golden snapshot（見 §8 步驟 12） |
| `household` -> recipes / meal_planning | Customer-Supplier | recipes 需要忌口與廚具；household 承諾 `restrictions_for(uid, member_ids)` 契約穩定 |
| `inventory` -> recipes / meal_planning / shopping / intake / notifications | Customer-Supplier | inventory 是供應方，下游需求（庫存池、扣庫存、入庫、即將到期）列在 `inventory.api`；供應方不依賴下游 |
| `recipes` -> shopping / meal_planning | Customer-Supplier + PL（`TasteProfile`、`RecipeRef`） | 採買要缺料清單；菜單要候選食譜與偏好分數 |
| `pricing` -> shopping / meal_planning | Customer-Supplier | `offers`、`live_quotes`、`select_quotes` |
| `shopping` -> meal_planning | Customer-Supplier | 確認菜單後把缺料併入清單（`merge_pending`），不累加 |
| `m2`（vendored）-> `intake` | **ACL** | 不改 m2（MANIFEST、`.gitattributes`）；宿主只經 `intake/infrastructure/m2_acl.py` 取用，把 m2 的 candidate 轉成 FreshChef 的 `RecognizedItem` |
| 量販 / AMIS -> `pricing` | **ACL** | 每家賣場的 HTML / JSON 差異止於 adapter，輸出統一的 `PriceOffer` |
| TheMealDB / Tavily -> `recipes` | **ACL** | 外部食譜轉成 `CatalogRecipe` 候選，並套 `food_knowledge` 的收錄規則 |
| `integrations/llm` | OHS | 兩個 context（recipes、meal_planning）共用；提供 `LLMClient` Protocol 與 fallback |
| `kernel` | **Shared Kernel** | 只放技術原語與 `Claims`；任何改動必須全部 context 的測試綠燈（見 §3.5） |
| `ops` -> integrations | Conformist（唯讀） | 只讀狀態，不寫 |

反向依賴（目前存在、要消除）：`food_knowledge -> recipes`（`diets` 為了 `food_names` import `recipe_chat`）、`pricing -> shopping`（`price_schemas`、`prices`、`verified_price_rules` 借 `shopping_*`）、`inventory -> intake`（`ingredients` 借 `OFFICIAL_CATEGORIES`）。見 §6。

### 2.4 food_knowledge：獨立 context，不是 shared kernel

Shared kernel 的定義是「兩個以上團隊共同擁有、改動要協調」。`food_knowledge` 有自己的擁有者（管理者維護的分類與主檔）、自己的表（`food_categories`、`food_catalog`、`food_catalog_categories`）、自己的管理端點（`/admin/categories`），而且會演進（同義詞、過敏原、規則資料檔）。放進 kernel 會讓 kernel 變大、讓每次詞彙改動都像在改全站基礎。所以：

- 它是 **supplier + open host service**：`food_knowledge/api.py` 只 re-export 純函式與 value object，**呼叫它不需要 session**（`canonical(name)`、`allergens_of(name)`、`storage_rule(name)`）。
- 資料型查詢（食材主檔搜尋）才需要 session，走 `food_knowledge.api.search_catalog(session, ...)`。
- 代價：每個下游 domain 層都要 import 一個別的 context。import-linter 對此開一個明確例外：任何 `domain` 層可以 import `backend.food_knowledge.api`（契約見 §3.6），因為 `food_knowledge.api` 的純函式部分不 import 任何 I/O。

---

## 3. 版型評估與建議

### 3.1 三種版型 + 混合式

- **A. context-first，每個 context 固定四層**：`backend/<context>/{domain,application,infrastructure,interface}/`。教科書 modular monolith。
- **B. layer-first**：頂層 `backend/{domain,application,infrastructure,interface}/`，裡面再分 context。
- **C. context-first，內部平鋪**：`backend/<context>/` 內只放 `router.py service.py rules.py models.py`，不分層資料夾。
- **H（建議）. context-first，深度可變**：C 為預設；達到「升級條件」才長出 A 的四層。

評分（1 最差、5 最好；權重依這個專案的痛點給）：

| 準則（權重） | A | B | C | **H** | 說明 |
|---|---:|---:|---:|---:|---|
| 找功能的速度（3） | 4 | 2 | 4 | **5** | 改「庫存」只開 `inventory/`；B 要在 4 個頂層資料夾各找一次 |
| 依賴方向可被工具強制（3） | 5 | 3 | 2 | **4** | A 資料夾即層；B 的 context 邊界要靠命名；C 的層靠檔名後綴；H 對平鋪 context 用「檔名對應層」的契約 |
| context 邊界清晰（3） | 5 | 2 | 5 | **5** | B 讓 `domain/` 變成所有 context 的大雜燴，正是現在 `backend/` 的問題換個樣子 |
| 對薄 CRUD context 的儀式成本（2） | 1 | 2 | 5 | **5** | A 對 `nutrition`（85 行規則 + 27 行 router）要建 4 個資料夾 |
| 對核心 context 的表達力（3） | 5 | 4 | 2 | **5** | 核心要有 `domain/` 才擋得住 ORM 滲入規則 |
| 遷移風險與工作量（2） | 3 | 2 | 5 | **4** | C 最便宜但治標；H 的平鋪 context 與 C 一樣便宜 |
| 日後抽成獨立服務（1） | 5 | 2 | 4 | **5** | context-first 才抽得出來 |
| **加權總分**（滿分 85） | 70 | 43 | 63 | **80** | |

結論：**B 出局**（它把 context 邊界切碎，與現況的「看檔名前綴找領域」同一種病）。A 與 C 各有一半對：核心 context 需要 A，薄 context 用 A 是浪費。所以選 H。

### 3.2 深度規則（寫進 CONTRIBUTING，工具檢查）

1. 每個 context 是 `backend/<context>/`，內含 `api.py`（對外 facade，**必備**）與 `__init__.py`。
2. **平鋪 context**：只允許這些檔名，且各自歸屬一層（import-linter 用它們當層）：

   | 檔名 | 層 | 允許 import |
   |---|---|---|
   | `router.py`、`schemas.py`、`deps.py` | interface | service、rules、models、kernel |
   | `service.py` | application | rules、models、其他 context 的 `api` |
   | `rules.py` | domain | 只能 kernel 純函式、`food_knowledge.api` |
   | `models.py`、`repository.py` | infrastructure | kernel.db |

3. **升級條件**（任一成立就把該 context 改成四層）：有聚合不變條件需要不連 DB 就能測；有外部系統適配器；任一檔超過 400 行；被兩個以上 context 以非平凡方式使用。升級是機械式的：`rules.py` -> `domain/`、`service.py` -> `application/`、`models.py` -> `infrastructure/`、`router.py` + `schemas.py` -> `interface/`。
4. **四層 context**：只建有內容的層資料夾；層資料夾內平鋪（不再往下分）；例外：一個外部系統有 3 個以上檔案時，在 `infrastructure/` 下開一層 `<adapter>/`（例如 `pricing/infrastructure/markets/`）。
5. 最深：`backend/<context>/<layer>/<adapter>/<file>.py`，4 層路徑段。超過就是壞味道。
6. `backend/main.py` 是 composition root，是唯一允許 import 所有 context 的 interface 與 infrastructure 的地方。

### 3.3 目標樹

```
backend/
├─ __init__.py
├─ main.py                       composition root：建 app、註冊 router（順序逐字保留）、例外處理、OpenAPI 補丁
├─ kernel/                       shared kernel（技術原語；見 3.5）
│  ├─ clock.py errors.py settings.py paths.py db.py security.py
│  ├─ envelope.py deps.py schemas.py ratelimit.py http_safety.py observability.py
├─ integrations/                 兩個以上 context 共用的外部系統
│  ├─ http.py                    NoRedirect、strict_json（safe opener）
│  ├─ llm/       client.py openai_compat.py
│  └─ mail/      smtp.py
├─ identity/            [Generic，平鋪]   router.py service.py schemas.py models.py avatar.py api.py
├─ household/           [Supporting，平鋪] router.py service.py schemas.py models.py api.py
├─ food_knowledge/      [Supporting，四層中的 domain 為主]
│  ├─ api.py
│  ├─ domain/           synonyms.py food_names.py matching.py allergens.py diets.py health.py storage_rules.py reference_lists.py
│  ├─ application/      categories.py catalog.py
│  ├─ infrastructure/   models.py repository.py
│  └─ interface/        admin_router.py schemas.py
├─ inventory/           [Core，完整 DDD，試點]
│  ├─ api.py
│  ├─ domain/           stock_batch.py expiry.py events.py ports.py factory.py
│  ├─ application/      add_batch.py change_status.py patch_batch.py delete_batch.py queries.py dashboard.py
│  ├─ infrastructure/   models.py repository.py mapper.py read_queries.py
│  └─ interface/        router.py schemas.py deps.py presenters.py
├─ intake/              [Supporting，ACL]
│  ├─ api.py
│  ├─ domain/           image_rules.py quota.py
│  ├─ application/      recognize.py confirm_intake.py
│  ├─ infrastructure/   m2_acl.py category_projection.py quota_repository.py models.py
│  └─ interface/        router.py
├─ recipes/             [Core，務實 + 純 domain]
│  ├─ api.py
│  ├─ domain/           rules.py chat_parse.py chat_settings.py taste.py admission.py ports.py
│  ├─ application/      recommend.py chat.py rating.py history.py complete_cooking.py library.py
│  ├─ infrastructure/   models.py repository.py rating_repository.py mealdb_source.py web_recipe_source.py translator.py llm_reranker.py
│  └─ interface/        router.py schemas.py
├─ meal_planning/       [Core，第二波完整 DDD]
│  ├─ api.py
│  ├─ domain/           planner.py allocation.py catalog_options.py search.py draft_signature.py ports.py
│  ├─ application/      draft.py swap.py confirm.py history.py legacy_plan.py preference_preview.py rate_day.py to_shopping.py
│  ├─ infrastructure/   models.py repository.py catalog_reader.py stock_reader.py taste_reader.py
│  └─ interface/        router.py draft_router.py schemas.py
├─ pricing/             [Core，務實 + ACL]
│  ├─ api.py
│  ├─ domain/           quotes.py money.py admin_rules.py verified_import.py
│  ├─ application/      offers.py live_quotes.py admin_prices.py
│  ├─ infrastructure/   models.py repository.py price_cache.py amis.py markets/live.py
│  └─ interface/        router.py schemas.py
├─ shopping/            [Supporting，平鋪]  router.py service.py rules.py schemas.py models.py api.py
├─ nutrition/           [Supporting，平鋪]  router.py rules.py models.py api.py
├─ notifications/       [Generic，平鋪]     router.py service.py rules.py schemas.py models.py api.py
├─ ops/                 [Generic，平鋪]     router.py service.py
├─ m2/                  不動（vendored；MANIFEST.sha256、.gitattributes）
├─ data/                不動
├─ models.py            re-export shim（永久）
├─ api/  core/          shim 套件（最後一步移除）
└─ <舊模組名>.py         sys.modules alias shim（見 §8.3）
```

### 3.4 層規則

```mermaid
flowchart LR
  subgraph ctx["一個 context 內部"]
    interface["interface<br/>router, Pydantic schemas"]
    application["application<br/>use case, DTO, 交易邊界"]
    domain["domain<br/>aggregate, value object, domain service, ports"]
    infrastructure["infrastructure<br/>SQLAlchemy repository, ORM, adapter"]
  end
  other["其他 context 的 api.py"]
  kernel["kernel"]
  interface --> application
  application --> domain
  infrastructure -->|"implements ports"| domain
  interface -.->|"只在 composition 組裝 repository"| infrastructure
  application -->|"只呼叫對方 api"| other
  domain -.->|"純函式與 value object"| kernel
  application --> kernel
  infrastructure --> kernel
  interface --> kernel
```

1. `domain` 不 import `fastapi`、`sqlalchemy`、`pydantic`、`requests/httpx`、`os.environ`，也不 import 別的 context（唯一例外：`food_knowledge.api` 的純函式）。
2. `application` 不 import `infrastructure`、不 import `interface`。它拿到的 repository 是參數（`Protocol`），由 interface 層（或 `main.py`）組裝。
3. `infrastructure` 實作 `domain/ports.py` 的 Protocol，可以 import ORM 與 kernel.db，不 import `application`、`interface`。
4. `interface` 負責 HTTP：把 domain / application 的例外轉成 `APIError`（錯誤碼與訊息逐字保留）。
5. **交易邊界**：目前由 `with authorized(claims) as (s, u, _)` 開啟（同時鎖 users 那一列）。搬移期間**不變**：interface 層保留這個 `with`，把 `session` 交給 use case；use case 不自己開交易。`FOR UPDATE` 拆分是行為變更，另案（D7）。

### 3.5 shared kernel：只放這些

| 成員 | 為什麼在這 | 注意 |
|---|---|---|
| `clock.py` | 每個 context 都要「台北時區的今天」；現在 `clock.py` 與 `inventory_rules.today_tw` 兩套 | 只放時間原語，不放任何領域規則 |
| `errors.py` | `APIError`、`fail()`、新增 `DomainError` 基底 | `domain` 只能 raise `DomainError` 子類，不能 raise `APIError`（HTTP 概念） |
| `security.py` | `Claims`（value object）、JWT decode、`require(role)`、`key()` | **不含 DB**；`issue`、`authorized` 屬於 `identity` |
| `db.py` | `Base`、`MasterFields` mixin、engine、`transaction()` | 只有 infrastructure 層能 import |
| `settings.py`、`paths.py` | 環境設定、`REPO_ROOT`、`pages_origin` | env 名稱不改 |
| `envelope.py`、`deps.py`、`schemas.py` | `ok()` / `message()`、`Member` / `Admin` / `Ident`、`StrictBody` | 只有 interface 層用；`StrictBody` 目前是 8 條假的跨 context 依賴的來源 |
| `ratelimit.py`、`http_safety.py`、`observability.py` | 橫切技術；`deploy/logging.json` 以字串引用 | 只有 `main.py` 與 interface 層用 |

**不進 kernel**：任何有領域詞彙的東西（`synonyms`、`master_lists`、`today_tw` 的「到期判斷」、`Money`）。`Money`/`decimal_number` 只有 shopping 與 pricing 用，放 `pricing/domain/money.py`，shopping 經 `pricing.api` 取用。kernel 的準則：**刪掉它，每個 context 都壞；但沒有一個 context 擁有它**。

### 3.6 import-linter 契約草案

```toml
# pyproject.toml（dev 依賴加 import-linter；CI 加一個 step：uv run lint-imports）
[tool.importlinter]
root_package = "backend"
include_external_packages = true

# 1. context 之間是 DAG（上層可 import 下層，反之不行）
[[tool.importlinter.contracts]]
name = "Bounded contexts form a DAG"
type = "layers"
layers = [
  "backend.meal_planning",
  "backend.shopping | backend.intake | backend.notifications",
  "backend.recipes | backend.pricing",
  "backend.inventory | backend.household | backend.nutrition",
  "backend.food_knowledge",
  "backend.identity",
  "backend.kernel",
]
# ops 與 integrations 不放進 layers：ops 只能 import integrations 與 kernel（契約 5）

# 2. 跨 context 只能碰對方的 api（以 inventory 為例；其餘由 scripts/gen_importlinter.py 產生同型契約）
[[tool.importlinter.contracts]]
name = "Only inventory.api is public"
type = "forbidden"
source_modules = [
  "backend.meal_planning", "backend.shopping", "backend.intake", "backend.notifications",
  "backend.recipes", "backend.pricing", "backend.household", "backend.nutrition",
  "backend.food_knowledge", "backend.identity", "backend.ops",
]
forbidden_modules = [
  "backend.inventory.domain", "backend.inventory.application",
  "backend.inventory.infrastructure", "backend.inventory.interface",
]
allow_indirect_imports = true   # api.py 本來就會間接碰到內層；只禁止「直接」跨進去

# 3. 四層 context 內部：interface > application > domain
[[tool.importlinter.contracts]]
name = "Layered contexts: interface > application > domain"
type = "layers"
containers = [
  "backend.inventory", "backend.intake", "backend.recipes",
  "backend.meal_planning", "backend.pricing", "backend.food_knowledge",
]
layers = ["(interface)", "(application)", "domain"]

# 4. domain 純度與 infrastructure 方向
[[tool.importlinter.contracts]]
name = "Domain is pure"
type = "forbidden"
source_modules = [
  "backend.inventory.domain", "backend.intake.domain", "backend.recipes.domain",
  "backend.meal_planning.domain", "backend.pricing.domain", "backend.food_knowledge.domain",
]
forbidden_modules = ["fastapi", "sqlalchemy", "pydantic", "requests", "httpx",
                     "backend.kernel.db", "backend.kernel.deps", "backend.kernel.envelope"]

[[tool.importlinter.contracts]]
name = "Application does not import infrastructure or interface"
type = "forbidden"
source_modules = [
  "backend.inventory.application", "backend.intake.application", "backend.recipes.application",
  "backend.meal_planning.application", "backend.pricing.application", "backend.food_knowledge.application",
]
forbidden_modules = [
  "backend.inventory.infrastructure", "backend.intake.infrastructure", "backend.recipes.infrastructure",
  "backend.meal_planning.infrastructure", "backend.pricing.infrastructure", "backend.food_knowledge.infrastructure",
  "backend.inventory.interface", "backend.intake.interface", "backend.recipes.interface",
  "backend.meal_planning.interface", "backend.pricing.interface", "backend.food_knowledge.interface",
]

# 5. kernel 與 integrations 是葉子
[[tool.importlinter.contracts]]
name = "Kernel and integrations never import contexts"
type = "forbidden"
source_modules = ["backend.kernel", "backend.integrations"]
forbidden_modules = [
  "backend.identity", "backend.household", "backend.food_knowledge", "backend.inventory",
  "backend.intake", "backend.recipes", "backend.meal_planning", "backend.shopping",
  "backend.pricing", "backend.nutrition", "backend.notifications", "backend.ops",
]
```

- 搬移期間，尚未遷完的耦合以 `ignore_imports` 逐條登記（帶到期的 step 編號），遷完刪掉；清單歸零才算完成。
- 契約 3 使用 `containers`，需要 import-linter 2.x（`uv add --dev import-linter`，版本以 `uv lock` 結果為準）；沒有某一層的 context（例如 food_knowledge 沒有 application 以外的 router）以括號標成 optional layer。
- 平鋪 context 的「檔名對應層」契約用同型的 `layers` 契約，layers 寫成 `backend.shopping.router | backend.shopping.schemas`、`backend.shopping.service`、`backend.shopping.rules`、`backend.shopping.models`（逐 context 一條）。
- 取代 `tests/test_layering.py` 的兩個測試；更新規則見 §8.4。

---

## 4. 戰術設計（逐 context）

通用慣例：

- **Repository**：每個聚合根一個。核心 context 的介面是 `domain/ports.py` 的 `typing.Protocol`，實作在 `infrastructure/repository.py`。平鋪 context 的「repository」是 `models.py` 旁的一組薄函式，不寫 Protocol（沒有第二個實作、也不需要 fake）。
- **Application service**：用例 = 一個函式或一個小類別（建構子拿 ports）。不開交易（見 §3.4-5）。DTO 用 `dataclass(frozen=True)`，不用 Pydantic（Pydantic 屬 interface）。
- **Factory**：只在建構有規則時才有（例如 `StockBatchFactory.register` 決定效期與別名合併）。單純 `__init__` 就夠的不寫 factory。
- **ACL**：所有外部資料在 infrastructure 內轉成 domain 的 value object 才往上傳。
- **完整 DDD 的判準**（任一不成立就用務實版）：(1) 有 >= 2 條不變條件跨欄位或跨實體；(2) 這些條件今天散在 router 裡、靠人記得；(3) 值得為它寫不連 DB 的單元測試。

### 4.1 `inventory`（Core，完整 DDD，試點）

| 項目 | 內容 |
|---|---|
| 職責 | 使用者冰箱裡「還有什麼、什麼時候壞」；入庫、更新、用完、刪除、儀表板、即將到期 |
| 通用語言 | StockBatch 庫存批次、Remaining / Depleted、ExpiryDate、ExpirySource（label / estimated / unknown）、StorageMethod（room_temperature / refrigerated / frozen）、ShelfLife、Purchase / Opened date、Consume、Alias merge |
| 聚合 | `StockBatch`（root）。內含 `category_ids`（`ingredient_categories` 關聯，只能經根修改） |
| 不變條件 | (1) 已用完（DEPLETED）不可回到 REMAINING，要新增批次；(2) 別名合併：入庫時名稱經 `canonical()` 後與既有「剩餘」批次同名、且沒指定效期，就回傳既有批次而不新增（指定效期代表另一批）；(3) `expiry_source`：有效期且未標來源 = `label`；由規則估得 = `estimated`；都沒有 = `unknown`；(4) 軟刪除：`deleted_at` 不為空的批次不參與任何查詢；(5) 所有存取以 `owner_id` 限定 |
| Entity / VO | VO：`ExpiryDate`、`ExpirySource`、`StorageMethod`、`ShelfLife`、`StockStatus`、`FoodName`（NFKC 正規化 + canonical）。**沒有 Quantity**：現行資料模型一批只有 remaining / depleted，沒有數量欄位；不要憑空加 |
| Domain service | `ExpiryEstimator`（`estimate_expiry`：儲存方式 + 購買 / 開封日 + 保存規則 -> 效期；保存規則資料由 `food_knowledge.api.storage_rule` 提供） |
| Domain event | `StockBatchRegistered`、`StockStatusChanged`（= 現在的 `ingredient_usage_logs` 寫入，帶 `cooking_id`）、`StockBatchDiscarded`（軟刪除）。只實作 `StockStatusChanged` 的處理 |
| Repository | `StockBatchRepository` Protocol：`get(owner_id, id, *, for_update)`、`remaining(owner_id)`、`add(batch)`、`save(batch)` |
| Factory | `StockBatchFactory.register(values, existing_remaining, advisor, today)` |
| 用例（application） | `add_batch`（含 photo-intake 批次入庫）、`change_status`（consume 與 PATCH 共用）、`patch_batch`、`delete_batch`、`list_batches`、`dashboard`、`expiring`、`estimate_expiry` |
| 讀取側 | 列表、儀表板、即將到期用 SQL 直接投影成 DTO（`infrastructure/read_queries.py`），**不經聚合**（避免 N+1，現況的 N+1 見 review §3.5） |
| Ports | `StockBatchRepository`、`StorageAdvisor`（由 `food_knowledge.api` 實作的薄 adapter）、`Clock` |
| ACL | 無（上游 `food_knowledge` 是 conformist 用法） |
| Router 端點 | `GET /dashboard`、`GET/POST /ingredients`、`GET /ingredients/expiring`、`GET /ingredients/categories`、`GET /ingredients/catalog`、`POST /ingredients/estimate-expiry`、`GET/PATCH/DELETE /ingredients/{id}`、`POST /ingredients/{id}/consume`（`POST /ingredients/photo-intake` 與 `/ingredients/recognize` 歸 `intake`） |
| 擁有的表 | `ingredients`、`ingredient_categories`、`ingredient_usage_logs`（今天無 ORM class，改為正式 ORM；表不變） |
| 對外 `api.py` | `add_batch(session, owner_id, values, source)`、`remaining_batches(session, owner_id, *, include_expired, today)`、`priority_items(session, owner_id, days, today)`、`expiring_batches(session, owner_id, days, today)`、`consume_for_cooking(session, owner_id, batch_id, cooking_id)`、`stock_snapshot(session, owner_id, start, today)` |
| DDD 深度 | **完整**：富聚合 + persistence-ignorant domain + mapper。理由見 §5 |

### 4.2 `intake`（Supporting，ACL）

| 項目 | 內容 |
|---|---|
| 職責 | 照片 -> 候選食材（辨識），使用者確認後 -> 批次入庫；Gemini 每日額度 |
| 通用語言 | Recognition、RecognizedItem、Candidate、PhotoIntake、DailyQuota、Reserve（預留，失敗也不退還） |
| 聚合 | `DailyQuota`（root；key = `user_id` + `usage_date`）。**務實版**：`reserve()` 現在是一個函式，包含 advisory lock，聚合物件沒有額外價值 |
| 不變條件 | 單人每日上限（預設 20）與全站每日上限（預設 500）都不可超過；預留在呼叫前扣、失敗不退；單次 photo-intake 最多 6 筆、單一交易（既有行為） |
| VO | `RecognizedItem`、`ImageSpec`（清理後的影像資訊）、`QuotaLimit` |
| Domain service | 影像清理規則（`image_rules`）、額度政策（`quota.limit`） |
| Domain event | `PhotoIntakeConfirmed`（確認入庫時）；只命名 |
| Repository | `QuotaRepository`（thin：`reserve`）；`OcrRecordRepository`（thin：存證） |
| 用例 | `recognize`（含 `within_quota`、`save_food_evidence`）、`confirm_photo_intake`（呼叫 `inventory.api.add_batch` x N） |
| ACL | **m2**：`infrastructure/m2_acl.py`（取代 `m2_host.py`）與 `category_projection.py`（`recognition_categories.py` 的 m2 投影部分）。m2 的 candidate / classification 在這裡轉成 `RecognizedItem`；m2 的內部模組（`team_recognition`、`ingredient_classification`、`intake_projection`）只有這兩個檔 import |
| 端點 | `POST /ingredients/recognize`、`POST /ingredients/photo-intake` |
| 擁有的表 | `ocr_records`、`gemini_usage` |
| `api.py` | 無（intake 是下游，沒人呼叫它） |
| DDD 深度 | 務實版 + ACL |

### 4.3 `recipes`（Core，推薦、對話、評價、食譜庫）

| 項目 | 內容 |
|---|---|
| 職責 | 依庫存、忌口、偏好、廚具推薦食譜；對話找食譜；評價與烹飪紀錄；食譜庫收錄 |
| 通用語言 | Recommendation、RecommendedRecipe、CatalogRecipe、Candidate、StockPool、PriorityFood（臨期優先）、Wish（對話想要）、TasteProfile、Rating、CookingHistory、Admission（收錄）、Rerank |
| 聚合 | (1) `Recommendation`（root；含它推薦出的 `RecommendedRecipe` 快照、`RecipeIngredient`、`RecipeStep`、`RecipeKitchenware`）；(2) `RecipeRating`（root；key = user + recipe）；(3) `CatalogRecipe`（root；全站共用，只由匯入與網路收錄寫入） |
| 不變條件 | 推薦快照建立後不可變；評價以 (user_id, recipe_id) 為鍵且 recipe 必須屬於該使用者（現有複合 FK）；食譜庫收錄：主要食材須在 200 樣主檔內（調味料與蛋除外）、同菜名 + 同主要食材只留一筆、菜系與廚具在固定清單；完成烹飪才扣庫存（經 `inventory.api`） |
| Entity / VO | VO：`TasteProfile`、`DishKey` / `CatalogKey`、`Features`、`Restriction`（來自 household 的 published language）、`CandidateScore` |
| Domain service | 候選過濾與排序（`rules`）、對話意圖解析（`chat_parse`，純）、`LibraryAdmission`（收錄規則）、忌口衝突判斷（呼叫 `food_knowledge.api` 的 allergen / diet） |
| Domain event | `RecipeRated`、`RecipeCooked`（完成烹飪 -> 觸發扣庫存；今天是同步呼叫）。只命名 |
| Repository | `RecommendationRepository`、`RatingRepository`、`CatalogRepository`（thin，實作在 `infrastructure/repository.py` 與 `rating_repository.py`）；ports 在 `domain/ports.py`：`Reranker`、`RecipeSource`、`WebRecipeSource`、`Translator` |
| 用例 | `recommend`、`chat`、`rate_catalog`、`rate_recipe`、`history`、`recipe_detail`、`complete_cooking`、`list_catalog`、`admit_to_library` |
| ACL | TheMealDB（`mealdb_source.py`）、Tavily + LLM 結構化（`web_recipe_source.py`）；兩者輸出 `CatalogRecipe` 候選，不讓外部欄位流進 domain |
| 端點 | `POST /recipes/recommendations`、`POST /recipes/chat`、`GET /recipe-catalog`、`PUT /recipe-catalog/{id}/rating`、`GET /recipes/history`、`PUT /recipes/{id}/rating`、`GET /recipes/{id}`、`POST /recipes/{id}/complete` |
| 擁有的表 | `recipe_recommendations`、`recipes`、`recipe_ratings`、`recipe_catalog`、`recipe_ingredients`、`recipe_steps`、`recipe_kitchenware`、`cooking_history` |
| `api.py` | `catalog_rows(session)`、`taste_profile(session, owner_id)`（回傳 `TasteProfile`）、`snapshot_recipe(session, owner_id, ...)`、`owned_recipe(session, owner_id, id)`、`rate(session, ...)`、`missing_ingredients(session, owner_id, recipe_id)`（給 shopping）、`restriction_features`（純函式 `catalog_key`、`features`） |
| DDD 深度 | **務實 + 純 domain**。聚合沒有複雜生命週期，主要複雜度是演算法（排序、過濾、LLM 管線），放 `domain` 的純函式；ORM 兼 persistence model。這是對 621 行 `recipes.py` 最划算的處理：拆成用例檔案，而不是引入富聚合 |

### 4.4 `meal_planning`（Core，第二波完整 DDD）

| 項目 | 內容 |
|---|---|
| 職責 | 一週晚餐菜單：草稿、換菜、確認、歷史；預算、庫存扣抵 |
| 通用語言 | PlanDraft、WeeklyPlan、MealDay、Swap、Confirm、Budget、BudgetShortfall、NoFeasiblePlan、Signature、StockAllocation、DraftScope |
| 聚合 | `WeeklyPlan`（root；`weekly_meal_plans` + 子表 `weekly_meal_plan_days` 的 `MealDay`）。`PlanDraft` 是未持久化的暫存值物件（簽章保證不被竄改） |
| 不變條件 | 確認時快照簽章必須驗證通過（HMAC，用 JWT 金鑰；之後可分 `DRAFT_SIGNING_KEY`）；預算不可短缺（否則 `BudgetShortfall`）；必須有可行方案（`NoFeasiblePlan`）；每位會員保留的歷史方案有上限（`trim_plan_history`）；換菜保留已鎖定的天與限制；day 評價只對自己的方案 |
| VO | `Budget`、`Servings`、`MealSlot`、`Signature`、`PlannedPurchase` |
| Domain service | `Planner`（`meal_plan_rules`，319 行）、`StockAllocator`、`CatalogOptionBuilder`、`DraftSigner` |
| Domain event | `WeeklyPlanDrafted`、`WeeklyPlanConfirmed`、`MealSwapped`。`WeeklyPlanConfirmed` 之後可驅動 shopping 併入缺料，**現在不自動化**（現行是使用者主動 `POST /meal-plans/{id}/shopping`） |
| Repository | `WeeklyPlanRepository`（`get`、`by_week`、`history`、`add`、`trim`）；讀取 ports：`CatalogReader`（recipes.api）、`StockReader`（inventory.api）、`TasteReader`（recipes.api）、`QuoteSelector`（pricing.api）、`RestrictionReader`（household.api）、`PlanArranger`（LLM，integrations） |
| 用例 | `draft`、`swap`、`confirm`、`history`、`by_week`、`legacy_plan`、`preference_preview`、`rate_day`、`to_shopping` |
| ACL | 無外部系統；對 recipes / pricing / inventory / household 的 port adapter 就是 context 邊界的翻譯層 |
| 端點 | `POST /meal-plans`、`POST /meal-plans/draft|swap|confirm`（無 operation_id，維持）、`GET /meal-plans`、`GET /meal-plans/week/{start}`、`GET /meal-plans/{id}`、`POST /meal-plans/preference-preview`、`POST /meal-plans/{id}/shopping`、`PUT /meal-plans/{id}/days/{day}/rating` |
| 擁有的表 | `weekly_meal_plans`、`weekly_meal_plan_days` |
| `api.py` | 無（最下游） |
| DDD 深度 | **完整（第二波）**：`WeeklyPlan` 與 `Planner` 有真實規則，且上游 5 個 context 的資料今天直接當 dict / ORM 穿進演算法，需要 ports 與 mapper 把它們隔開。但上游全部先完成 `api.py` 才做 |

### 4.5 `pricing`（Core，務實 + ACL）

| 項目 | 內容 |
|---|---|
| 職責 | 價格觀測資料維護（管理者匯入 / 取代）、公開查詢、即時比價（五家量販）、批發價（AMIS）、報價選擇 |
| 通用語言 | PriceOffer、Quote、Store、SourceType（verified / demo / live）、PackageQuantity、Availability、LiveLookup、PriceCache |
| 聚合 | `PriceOfferSet`（root；管理者「整批取代」`PUT /admin/price-offers` 是一個整體操作）。務實版：函式 + ORM |
| 不變條件 | 只比較**完全同名同單位**，不換算；缺貨與非 TWD 不列入；報價依 (總價, 單價, 賣場) 排序；管理者取代是整批、有稽核；即時查價有快取與每會員限流、等待有上限（commit fb6d88b） |
| VO | `Money`（`decimal_number`、TWD）、`PackageQuantity`、`Quote`、`Store` |
| Domain service | `select_quotes`、`filter_values`（`pricing/domain/quotes.py`）、驗證價匯入規則 |
| Domain event | `PriceOffersReplaced`（供稽核）；只命名 |
| Repository | `OfferRepository`（thin） |
| 用例 | `offers`、`live_quotes`、`admin_list_offers`、`admin_replace_offers` |
| ACL | `markets/live.py`（五家賣場，之後一家一檔）、`amis.py`、`price_cache.py`；輸出統一 `PriceOffer` |
| 端點 | `GET /shopping/prices`、`GET|PUT /admin/price-offers`（`GET /shopping/live-prices`、`GET /shopping/items/{id}/live-prices` 路徑在 shopping，見 4.6） |
| 擁有的表 | `price_comparisons` |
| `api.py` | `offers(session, keyword, store, source_type)`、`select_quotes(offers, name, quantity, unit, source_type)`、`live_quotes(keyword, store)`、`start_refresher()` |
| DDD 深度 | 務實版 |

### 4.6 `shopping`（Supporting，平鋪）

| 項目 | 內容 |
|---|---|
| 職責 | 採買清單 CRUD、從食譜缺料加入、買回入庫（restock）、再次購買（repurchase）、查價入口 |
| 通用語言 | ShoppingItem、Checked、Pending、MergePending（同名同單位取最大需求，不累加）、Restock、Repurchase |
| 聚合 | `ShoppingList`（root；以 `user_id` 隱含，項目為 `ShoppingItem`）。務實版 |
| 不變條件 | 合併不累加、不改已買；`from-recipe` 只接受該食譜缺料清單內的 (名稱, 單位)；項目皆屬於本人 |
| Domain event | `ShoppingItemRestocked`（買回 -> `inventory.add_batch`）；只命名 |
| 用例（`service.py`） | `list_items`、`create_item`、`patch_item`、`delete_item`、`from_recipe`（經 `recipes.api.missing_ingredients`）、`merge_pending`、`restock`（經 `inventory.api.add_batch`）、`repurchase`、`live_prices`（經 `pricing.api.live_quotes`） |
| 端點 | `GET|POST /shopping/items`、`PATCH|DELETE /shopping/items/{id}`、`POST /shopping/from-recipe`、`POST /shopping/repurchase`、`GET /shopping/live-prices`、`GET /shopping/items/{id}/live-prices`、`POST /shopping/restock`（operation_id `m7_*` 不改） |
| 擁有的表 | `shopping_items` |
| `api.py` | `merge_pending(session, owner_id, items)`、`shopping_list(session, owner_id)` |
| DDD 深度 | 務實；升級條件到了（`restock` 與 `repurchase` 增加規則）再考慮 |

### 4.7 `food_knowledge`（Supporting，domain 為主）

| 項目 | 內容 |
|---|---|
| 職責 | 食物詞彙與安全規則：同義詞、正規化、過敏原、飲食限制、健康規則、保存規則資料、主檔名單與分類；管理者維護分類 |
| 通用語言 | Food、CanonicalName、Synonym、Allergen、Diet、StorageRule、FoodCategory、FoodCatalogEntry、OfficialCategory（五種辨識分類）、Staple（調味料與蛋） |
| 聚合 | `FoodCategory`（root，管理者 CRUD）；`FoodCatalogEntry`（唯讀參考資料）。其餘是純函式與 value object |
| 不變條件 | 過敏原與飲食限制判斷是**安全關鍵**：每個過敏原至少要能命中一次（review §3.2 建議的 table-driven 測試）；分類刪除需檢查被使用（既有行為） |
| VO | `CanonicalName`、`Allergen`、`Diet`、`StorageMethod`（儲存方式的定義，inventory 引用）、`OfficialCategory` |
| Domain service | `canonical`、`norm`、`group`、`allergens_of`、`diet_blocks`、`health_flags`、`food_match` |
| Domain event | 無 |
| Repository | `CategoryRepository`、`CatalogRepository`（thin） |
| 用例 | `list/create/update/delete categories`、`search_catalog` |
| 端點 | `GET|POST /admin/categories`、`PATCH|DELETE /admin/categories/{id}`（從 `masters.py` 分出來） |
| 擁有的表 | `food_categories`、`food_catalog`、`food_catalog_categories` |
| `api.py` | 純函式（不需 session）：`canonical`、`norm`、`group`、`allergens_of`、`diet_blocks`、`food_names`、`storage_rule`、`OFFICIAL_CATEGORIES`；需 session：`search_catalog`、`categories_for` |
| DDD 深度 | 務實（純函式為主，這已經是 domain-first） |

### 4.8 `household`（Supporting，平鋪）

| 項目 | 內容 |
|---|---|
| 職責 | 家庭成員與其忌口、份數設定、廚具擁有 |
| 通用語言 | Household、HouseholdMember、Restriction（kind = allergen / avoid_food / dislike）、Servings、Kitchenware、Ownership |
| 聚合 | `Household`（root，以 `user_id` 隱含）：含 `HouseholdMember`（entity）與其 `Restriction`（VO 集合）、`servings`；`UserKitchenware` 是獨立的擁有關係 |
| 不變條件 | 成員只能由本人存取；更新只改有提供的欄位，`[]` 明確清空；限制集合不重複（DB 唯一鍵 + `on_conflict_do_nothing`）；每批 500 筆避免 bind parameter 上限 |
| Domain event | `RestrictionsChanged`；只命名 |
| 用例（`service.py`） | `list_members`、`create_member`、`patch_member`、`delete_member`、`get/put_settings`、`list_kitchenware`、`set_ownership`、`admin_tools_crud` |
| 端點 | `GET|POST /family/members`、`PATCH|DELETE /family/members/{id}`、`GET|PUT /family/settings`、`GET /kitchenware`、`PUT /kitchenware/{id}/ownership`、`GET|POST /admin/tools`、`PATCH|DELETE /admin/tools/{id}` |
| 擁有的表 | `family_settings`、`family_members`、`member_food_restrictions`、`user_kitchenware`、`kitchenware_catalog` |
| `api.py` | `restrictions_for(session, owner_id, member_ids)`（回傳 `list[Restriction]`，**published language**）、`owned_tools(session, owner_id)`、`servings(session, owner_id)` |
| DDD 深度 | 務實（CRUD + 查詢） |

### 4.9 `identity`（Generic，平鋪）

| 項目 | 內容 |
|---|---|
| 職責 | 註冊、登入 / 登出、忘記 / 重設密碼、個人資料、管理者登入、管理者查會員與稽核紀錄、頭像 |
| 通用語言 | Account、Session（token hash + 到期 + 撤銷）、PasswordReset、Admin、AdminLog、Avatar |
| 聚合 | `Account`（root：`User` + `UserSession` + `PasswordReset`）；`AdminAccount`；`AdminLog` 為 append-only |
| 不變條件 | 登入憑證需 JWT 與 DB session 雙重驗證、未撤銷、未過期；reset token 單次使用；防帳號列舉（reset 對不存在信箱同樣回應）；速率限制 |
| 用例（`service.py`） | `register`、`login`、`logout`、`forgot_password`、`reset_password`、`me`、`update_me`、`change_password`、`admin_login`、`admin_logout`、`admin_members`、`admin_logs`、`issue`、`authorized`、`audit` |
| ACL | SMTP（`integrations/mail/smtp.py`） |
| 端點 | `POST /auth/register|login|logout|forgot-password|reset-password`、`GET|PATCH /users/me`、`PATCH /users/me/password`、`POST /users/me/avatar`、`GET /media/avatars/{filename}`、`POST /admin/login|logout`、`GET /admin/members`、`GET /admin/logs` |
| 擁有的表 | `users`、`admins`、`user_sessions`、`admin_sessions`、`password_resets`、`admin_logs` |
| `api.py` | `authorized(claims)`（context manager，**行為與現在完全相同**，含 FOR UPDATE）、`audit(session, admin_id, ...)`、`issue(...)` |
| DDD 深度 | 不投資（Generic） |

### 4.10 `notifications`、`nutrition`、`ops`（平鋪）

| Context | 職責 / 語言 | 聚合與不變條件 | 端點 | 擁有的表 | DDD 深度 |
|---|---|---|---|---|---|
| `notifications` | 效期提醒；Notification、Read、ReadAll、ExpiryReminder | `Notification`（root）；每個 (user, ingredient, 日期) 只產生一則（`INSERT ... ON CONFLICT`）；只能讀 / 標記自己的。**GET 會寫入**（review §3.1），搬移期不改，之後以 `StockBatchRegistered` / 排程取代 | `GET /notifications`、`PATCH /notifications/{id}`、`POST /notifications/read-all` | `notifications` | 不投資；改走 `inventory.api.expiring_batches` 取代直接讀 `Ingredient` ORM |
| `nutrition` | 營養查詢；FoodNutrition、Per100g | `FoodNutrition`（唯讀參考資料，由 `scripts/import_nutrition.py` 匯入）；`api.py` 提供給之後的推薦使用 | `GET /nutrition`（`operation_API_053`） | `food_nutrition` | 不投資 |
| `ops` | 健康檢查與系統狀態；Health、Readiness、SystemStatus | 無聚合；`include_in_schema=False`；讀 db probe、integrations 設定狀態 | `GET /health`、`/health/live`、`/health/ready`、`/admin/system-status` | 無 | 不投資 |

### 4.11 戰術 DDD 的成本對照

| Context | 做法 | 做到完整會多花 | 值不值 |
|---|---|---|---|
| inventory | 完整 | 約 +22 小時（聚合、mapper、port、單元測試） | **值得**：規則集中、可離線測試、成為其他 context 的範本 |
| meal_planning | 完整（第二波） | 約 +14 小時 | 值得，但要等上游 `api.py` 都在 |
| intake | 務實 | +8 小時（`DailyQuota` 聚合） | 不值得：`reserve()` 一個函式，advisory lock 是 SQL 事務語意，抽成物件反而藏起來 |
| recipes | 務實 + 純 domain | +30 小時（聚合 + mapper，8 張表） | **不值得**：複雜度在演算法不在聚合；ORM 當 persistence model 即可 |
| pricing | 務實 | +10 小時 | 不值得：資料型 context |
| 其餘 | 務實 / 平鋪 | - | 不做 |

---

## 5. 試點：`inventory` 的完整 DDD 骨架

### 5.1 為什麼選它

- **有真實不變條件**（4.1 的 5 條），目前散在 `ingredients.py:84-149`、`:249-252` 與 router 裡，靠人記得。
- **耦合適中**：上游只有 `food_knowledge`（純函式）；下游 4 個（recipes、shopping、notifications、meal_planning）正好是練習 `api.py` 的好對象。
- **內容完整**：router + service + raw SQL（`ingredient_usage_logs`）都有，拆完就是一份完整範本。
- **沒選 `meal_planning`**：上游 5 個 context，現在動等於同時動 5 個邊界；沒選 `recipes`：621 行、17 個本地依賴，是最後的大魚。
- **反面**：`inventory` 是 core 但**資料模型單純**（一張主表）；它證明做法可行，但不證明複雜 context 的 mapper 成本。評估試點成果時要記得這個偏差。

### 5.2 內部結構

```mermaid
flowchart LR
  subgraph interface["interface"]
    router["router.py"]
    schemas["schemas.py"]
    presenters["presenters.py"]
  end
  subgraph application["application"]
    change_status["change_status.py"]
    add_batch["add_batch.py"]
    queries["queries.py / dashboard.py"]
  end
  subgraph domain["domain"]
    stock_batch["stock_batch.py<br/>StockBatch aggregate"]
    expiry["expiry.py<br/>ExpiryEstimator"]
    events["events.py"]
    factory["factory.py"]
    ports["ports.py<br/>StockBatchRepository, StorageAdvisor"]
  end
  subgraph infrastructure["infrastructure"]
    repository["repository.py<br/>SqlStockBatchRepository"]
    mapper["mapper.py"]
    models["models.py<br/>Ingredient ORM"]
    read_queries["read_queries.py"]
  end
  api["api.py facade"]
  router --> change_status
  router --> add_batch
  router --> queries
  router -.-> repository
  change_status --> stock_batch
  add_batch --> factory
  factory --> stock_batch
  stock_batch --> events
  expiry --> stock_batch
  repository -->|"implements"| ports
  repository --> mapper
  mapper --> models
  queries --> read_queries
  read_queries --> models
  api --> add_batch
  api --> queries
```

### 5.3 範例程式（示意，非最終）

`inventory/domain/stock_batch.py`（聚合根；只依賴標準函式庫）：

```python
from dataclasses import dataclass, field
from datetime import date
from enum import StrEnum


class StockStatus(StrEnum):
    REMAINING = "remaining"
    DEPLETED = "depleted"


class ExpirySource(StrEnum):
    LABEL = "label"
    ESTIMATED = "estimated"
    UNKNOWN = "unknown"


class StockTransitionError(Exception):
    """A depleted batch cannot return to remaining; register a new batch instead."""


@dataclass(frozen=True)
class StockStatusChanged:
    owner_id: int
    batch_id: int
    before: StockStatus
    after: StockStatus
    cooking_id: int | None = None


@dataclass
class StockBatch:  # aggregate root
    id: int | None
    owner_id: int
    name: str
    storage: str | None
    purchase_date: date
    opened_date: date | None
    expiry_date: date | None
    expiry_source: ExpirySource
    status: StockStatus = StockStatus.REMAINING
    category_ids: tuple[int, ...] = ()
    deleted: bool = False
    _events: list = field(default_factory=list, repr=False)

    def change_status(self, new: StockStatus, *, cooking_id: int | None = None,
                      log_noop: bool = False) -> None:
        if self.status is StockStatus.DEPLETED and new is StockStatus.REMAINING:
            raise StockTransitionError(self.id)
        if self.status is not new or log_noop:
            self._events.append(StockStatusChanged(self.owner_id, self.id, self.status, new, cooking_id))
        self.status = new

    def discard(self) -> None:
        self.deleted = True

    def pull_events(self) -> list:
        events, self._events = self._events, []
        return events
```

`inventory/domain/ports.py`：

```python
from typing import Protocol, Sequence
from .stock_batch import StockBatch


class StockBatchRepository(Protocol):
    def get(self, owner_id: int, batch_id: int, *, for_update: bool = False) -> StockBatch | None: ...
    def remaining(self, owner_id: int) -> Sequence[StockBatch]: ...
    def add(self, batch: StockBatch) -> StockBatch: ...
    def save(self, batch: StockBatch) -> None: ...   # also persists pulled events
```

`inventory/infrastructure/repository.py`（SQLAlchemy 實作；ORM 與 domain 之間經 `mapper.py`）：

```python
class SqlStockBatchRepository:
    def __init__(self, session):
        self._s = session

    def get(self, owner_id, batch_id, *, for_update=False):
        q = select(Ingredient).where(Ingredient.user_id == owner_id, Ingredient.id == batch_id,
                                     Ingredient.deleted_at.is_(None))
        row = self._s.scalar(q.with_for_update() if for_update else q)
        return None if row is None else to_domain(row, self._category_ids(row.id))

    def save(self, batch):
        row = self._s.get(Ingredient, batch.id)
        apply_to_row(batch, row)                      # domain -> ORM columns
        for event in batch.pull_events():             # was: raw SQL in change_stock_status()
            if isinstance(event, StockStatusChanged):
                self._s.add(IngredientUsageLog(user_id=event.owner_id, ingredient_id=event.batch_id,
                                               cooking_id=event.cooking_id,
                                               before_status=event.before, after_status=event.after))
        self._s.flush()
```

`inventory/application/change_status.py`（用例；不開交易、不 import infrastructure）：

```python
def change_status(repo: StockBatchRepository, owner_id: int, batch_id: int,
                  new: StockStatus, *, cooking_id: int | None = None) -> StockBatch:
    batch = repo.get(owner_id, batch_id, for_update=True)
    if batch is None:
        raise BatchNotFound(batch_id)
    batch.change_status(new, cooking_id=cooking_id)   # may raise StockTransitionError
    repo.save(batch)
    return batch
```

`inventory/interface/router.py`（consume 端點；錯誤碼逐字保留，PATCH 用 400、consume 用 409 的差異留在 interface）：

```python
@router.post("/ingredients/{id}/consume", operation_id="post_ingredients_id_consume")
def consume(id: Ident, data: Consume, claims: Member):
    with authorized(claims) as (s, u, _):               # transaction + FOR UPDATE: unchanged
        try:
            batch = change_status(SqlStockBatchRepository(s), u.id, id, StockStatus(data.stock_status))
        except BatchNotFound:
            fail(404, "NOT_FOUND", "食材不存在或不可存取")
        except StockTransitionError:
            fail(409, "CONFLICT", "已用完不可恢復有剩餘，請新增食材")
        return ok(present(s, u.id, batch))
```

`inventory/api.py`（其他 context 唯一能 import 的東西）：

```python
from .application.add_batch import add_batch
from .application.queries import remaining_batches, priority_items, expiring_batches
from .application.change_status import consume_for_cooking
__all__ = ["add_batch", "remaining_batches", "priority_items", "expiring_batches", "consume_for_cooking"]
```

單元測試（不連 DB）：

```python
def test_depleted_cannot_return_to_remaining():
    batch = StockBatch(id=1, owner_id=7, name="蛋", storage=None, purchase_date=date(2026, 1, 1),
                       opened_date=None, expiry_date=None, expiry_source=ExpirySource.UNKNOWN)
    batch.change_status(StockStatus.DEPLETED)
    with pytest.raises(StockTransitionError):
        batch.change_status(StockStatus.REMAINING)
```

### 5.4 處理的順序與驗收

```mermaid
sequenceDiagram
  participant R as router.py
  participant A as authorized (identity)
  participant U as change_status (application)
  participant Repo as SqlStockBatchRepository
  participant D as StockBatch (domain)
  R->>A: with authorized(claims)
  A-->>R: session, user, session_row
  R->>U: change_status(repo, owner, id, new)
  U->>Repo: get(owner, id, for_update)
  Repo-->>U: StockBatch
  U->>D: change_status(new)
  D-->>U: StockStatusChanged queued
  U->>Repo: save(batch)
  Repo->>Repo: write ingredient_usage_logs from events
  U-->>R: StockBatch
  R-->>R: present and wrap in ok()
```

驗收（每項都要綠才算試點完成）：既有 `tests/test_pg_inventory.py`、`test_quantities.py`、`test_m3_w2_storage.py` 不改就過；新增 `tests/inventory/test_stock_batch.py` 不連 DB 的聚合測試；`/openapi.json` diff 為空；`ingredient_usage_logs` 寫入行數與舊實作逐案相同（含 `log_noop`）。

### 5.5 試點回顧（2026-12-25 已執行）

試點在分支 `refactor/architecture-restructure` 完成：`inventory` 依規劃拆成 `domain / application / infrastructure / interface` 加 `api.py`，原 `ingredients.py` 已刪除。驗收結果：

| 驗收項 | 結果 |
|---|---|
| 既有 `test_pg_inventory`、`test_pg_recipes`、`test_pg_m7…`（建立、consume、完成料理、採買入庫）不改邏輯就過 | 通過；119 個 PG 測試全綠 |
| 不連資料庫的聚合測試 | `tests/test_inventory_domain.py`，16 個 |
| 路由、路由順序、OpenAPI 雜湊 | 與快照一致（`tests/test_api_snapshot.py`） |
| `ingredient_usage_logs` 寫入列數與舊實作相同（含 `log_noop`） | 由 `test_pg_inventory`、`test_pg_recipes` 的計數斷言覆蓋，通過 |
| domain 純度、跨 context 只走 `api` | `tests/test_layering.py` 自動檢查 |

**和規劃不同、實際這樣做**

- 沒有 `application/queries.py`。清單、儀表板、即將到期是純讀取，直接由 `infrastructure/read_queries.py` 投影，router 呼叫它；多一層轉手沒有價值。
- domain 需要的外部知識收斂成兩個 port：`FoodKnowledge`（正規化、同義詞、保存規則）與 `ReferenceCatalog`（分類、品項主檔存在性）。`food_knowledge.api` 提供資料，由 `infrastructure/food_knowledge_adapter.py` 轉接。
- 事件沒有 event bus：`StockStatusChanged` 由聚合累積，`SqlStockBatchRepository.save` 在同一交易寫成 `ingredient_usage_logs`。需要第二個訂閱者時再加。
- 錯誤用 `kernel.errors.DomainError`（帶 `status` 與 `code`），由 `main.py` 的全域 handler 轉成原本的錯誤信封；訊息與狀態碼與舊實作逐字相同。PATCH 與 consume 對「已用完不可恢復」的狀態碼不同（400 與 409），維持不變，由 use case 轉換。
- `estimate_expiry` 溢位時，建立食材回 400、`/estimate-expiry` 端點仍回 500，沿用舊行為；這是既有缺陷，不在搬移步驟順手改。

**成本與觀察（回頭看是否擴大到其他 context 的依據）**

- 檔案：1 個 router 檔（290 行）變成 domain 6、application 1、infrastructure 6、interface 3、`api.py` 共 823 行。程式量約 2.8 倍，但每個檔案都小，規則（4.1 的不變條件）第一次可以不開資料庫就測。
- mapper 成本低，因為 `inventory` 只有一張主表。複雜 context（`recipes`、`meal_planning`）的 mapper 不會這麼便宜，推廣前不要以這個數字估算。
- 別的 context 取得的是 `StockBatch` 聚合而不是 ORM 列；欄位名稱相同，`recipes.py` 只改了 import 與四處呼叫。

**未完成（留給後續步驟）**

- （仍未解決，見 §0.4）`IngredientUsageLog` 仍沒有 ORM class（以原生 SQL 寫入，表不變）。
- （已解決，`40a85b4`）`inventory_schemas.py` 仍在 `backend/` 根層：`ID`、`FoodName`、`Storage` 等型別被多個 context 的 schemas 共用，需要先決定放 `kernel/schemas.py` 還是各自定義。
- （仍未解決，見 §0.4）儀表板的待採買數仍是對 `shopping_items` 的跨 context SQL（程式內有 TODO），`shopping` 抽出後改走 `shopping.api`。
- （已解決，`4719803`）`POST /ingredients/photo-intake` 仍在 inventory 的 router，步驟 10 移到 `intake`。

---

## 6. 現況違規依賴與解法

### 6.1 模組級跨 context import（72 條，24 組）

來源：把 78 個檔指派給 context 後，對 `from .x import` 做 `ast` 掃描（不含 kernel 與 `main.py`）。同一組多條合併列出。

| # | 來源 -> 目標 | 條數 | 代表 import | 解法 |
|---|---|---:|---|---|
| 1 | meal_planning -> recipes | 10 | `meal_plan_rules -> preferences / recipe_rules`；`meal_plans -> recipes（restrictions_for、catalog_rows、snapshot、save_recipe、owned_recipe）/ rating_store / recipe_schemas` | **facade + port**：`recipes.api`；`meal_plan_rules` 改依賴 domain 內的 `TasteProfile` / `QuoteSelector` Protocol，由 infrastructure 的 reader 注入；`restrictions_for` 其實屬 household，搬走 |
| 2 | meal_planning -> inventory | 4 | `meal_plans / weekly -> inventory_rules（today_tw）`、`inventory_schemas`（StrictBody） | `today_tw` 改 `kernel.clock`；`StrictBody` 改 `kernel.schemas`；庫存讀取經 `inventory.api.stock_snapshot` |
| 3 | meal_planning -> pricing | 3 | `meal_plans / weekly -> prices.get_offers`；`weekly -> weekly_prices` | `pricing.api.offers` 與 `live_prices`；`start_refresher` 由 `main.py` 啟動 |
| 4 | meal_planning -> shopping | 3 | `meal_plans -> shopping.merge_pending / shopping_list`；`meal_plan_rules -> shopping_rules.select_quotes` | `shopping.api` 與 `pricing.api.select_quotes`（規則本來就屬 pricing） |
| 5 | meal_planning -> food_knowledge | 2 | `master_lists`（`ALLERGEN_CATEGORIES`、食材清單） | `food_knowledge.api`（允許，domain 例外） |
| 6 | meal_planning -> integrations | 1 | `weekly -> llm_client` | 合法；`PlanArranger` port 在 domain，LLM adapter 在 infrastructure |
| 7 | recipes -> food_knowledge | 19 | `diets`、`allergen_*`、`food_match`、`synonyms`、`ingredient_master`、`master_lists` | 合法（published language）；`food_knowledge.api` 彙整 |
| 8 | recipes -> integrations | 7 | `llm_client`、`ai_provider`（NoRedirect） | 合法；`NoRedirect`、`strict_json` 抽到 `integrations/http.py` |
| 9 | recipes -> inventory | 3 | `recipes -> ingredients（owned、cat_map、serialize、remaining_batches、change_stock_status）`、`inventory_rules` | `inventory.api.remaining_batches`、`consume_for_cooking`、`present_batch`；`StrictBody` 改 kernel |
| 10 | shopping -> inventory | 3 | `shopping_actions -> ingredients.create_batch` | `inventory.api.add_batch` |
| 11 | shopping -> food_knowledge | 1 | `shopping -> synonyms` | 合法 |
| 12 | notifications -> inventory | 1 | `notifications -> inventory_rules` | `inventory.api.expiring_batches` 與 `kernel.clock` |
| 13 | notifications -> household | 1 | `notifications -> household_schemas`（只為共用檔） | 拆檔，各自 `schemas.py` |
| 14 | household -> inventory | 1 | `household_schemas -> inventory_schemas.StrictBody` | `kernel.schemas` |
| 15 | pricing -> shopping | 3 | `price_schemas / verified_price_rules -> shopping_schemas`；`prices -> shopping_rules` | **方向反了**（供應方依賴客戶）。把 `decimal_number`、`select_quotes`、`filter_values`、`STORES`、`FIELDS` 搬進 `pricing/domain`；shopping 反過來 import `pricing.api` |
| 16 | pricing -> inventory | 1 | `price_schemas -> StrictBody` | `kernel.schemas` |
| 17 | pricing -> identity | 1 | `prices -> core.audit` | `identity.api.audit`（合法的 OHS 呼叫） |
| 18 | inventory -> food_knowledge | 2 | `ingredients / inventory_rules -> synonyms` | 合法 |
| 19 | inventory -> intake | 1 | `ingredients -> recognition_categories.OFFICIAL_CATEGORIES` | **方向反了**：`OFFICIAL_CATEGORIES` 是詞彙，搬到 `food_knowledge.domain.reference_lists`；intake 的 m2 投影留 intake |
| 20 | intake -> food_knowledge | 1 | `m2_host -> synonyms` | 合法 |
| 21 | food_knowledge -> recipes | 1 | `diets -> recipe_chat（lazy import food_names）` | **方向反了 + 循環**：`food_names` 搬進 `food_knowledge.domain.food_names`，兩邊都 import 它 |
| 22 | food_knowledge -> identity | 1 | `masters -> core.audit` | 合法（audit 屬 identity api） |
| 23 | food_knowledge -> inventory | 1 | `masters -> inventory_schemas` | `kernel.schemas` |
| 24 | identity -> integrations | 1 | `auth -> mail_provider` | 合法 |

統計：**真正的設計問題只有 #1、#3、#4、#9、#10、#12、#15、#19、#21**（約 30 條）；其餘是 `StrictBody` 與 `today_tw` 放錯位置、或本來就合法的下游對上游呼叫。這是好消息：不需要重寫邏輯，只需要把東西放到對的地方。

### 6.2 直接使用別人的 ORM（無法由模組 import 圖看出）

| 模組 | 用到的別人的 ORM | 解法 |
|---|---|---|
| `shopping` | `Recipe`、`RecipeIngredient`（`from-recipe` 查缺料） | `recipes.api.missing_ingredients(session, owner_id, recipe_id)`；回傳 `(name, unit)` 集合 |
| `notifications` | `Ingredient` | `inventory.api.expiring_batches` |
| `recipes` | `Kitchenware`、`UserKitchenware`、`FamilyMember`、`MemberFoodRestriction` | `household.api` |
| `meal_plans` | `RecipeCatalog`、`Kitchenware`、`UserKitchenware` | `recipes.api.catalog_rows`、`household.api.owned_tools` |
| `weekly` | `Ingredient`、`Kitchenware`、`UserKitchenware` | `inventory.api.stock_snapshot`、`household.api.owned_tools` |
| `weekly_catalog` | `RecipeCatalog` | `recipes.api.catalog_rows` |
| `weekly_preferences` | `Recipe`、`RecipeRating` | `recipes.api.taste_profile` |
| `weekly_stock` | `Ingredient` | `inventory.api.stock_snapshot` |
| `m2_host` | `FoodCatalog`、`FoodCatalogCategory`、`FoodCategory` | `food_knowledge.api.search_catalog` |
| `ingredients` | `FoodCategory`、`FoodCatalog`、`FoodCatalogCategory` | `food_knowledge.api.categories_for`、`search_catalog` |
| `masters` | `Kitchenware`、`UserKitchenware`（household）+ `FoodCategory`（food_knowledge）混在一檔 | 依 context 拆成兩個 router |
| `security`、`core.audit` | `User`、`Admin`、`UserSession`、`AdminSession`、`AdminLog` | 都屬 identity；`security` 拆成 kernel（JWT）與 identity（DB） |

**DB 層的外鍵不算違規**：`user_id -> users.id`（租戶鍵）、`recipe_ingredients.ingredient_id -> ingredients.id`、`notifications.ingredient_id -> ingredients.id` 等 FK 繼續存在（schema 不改）；它們是「以 id 參照另一個聚合」，符合 DDD 規則，只要程式碼不 import 對方的 ORM。ORM 內以字串 `ForeignKey("users.id")` 宣告，不需要 Python import。

### 6.3 context 內的循環

| 循環 | 解法 |
|---|---|
| `diets <-> recipe_chat`、`recipe_rules <-> recipe_chat` | 抽出 `food_names` 到 `food_knowledge`；`chat_parse` 與 `rules` 單向 |
| `preferences <-> rating_store` | `preferences` 成為純 `domain/taste.py`；`rating_store` 在 infrastructure，只由 application 呼叫 |
| `meal_plans <-> weekly`（router 掛 router） | 同 context；`trim_plan_history` 進 application，兩個 router 都只 import application |
| `avatar -> auth.user_data` | 同 context，提到 `identity/service.py` |

---

## 7. 完整新舊對照表

涵蓋 `backend/` 下全部 78 個 `.py`（`m2/` 與 `data/` 不動）。動作：**搬** = `git mv` + alias shim；**拆** = 一檔拆成多檔；**併** = 多檔併成一檔。風險：Low = 沒有 patch / 字串引用；Med = 有 monkeypatch、deploy / alembic / logging.json 字串引用、或要先解循環；High = 同時動多個耦合點。

### 7.1 檔案對照

| 現檔 | 行 | 新位置 | 動作 | 風險 | 備註 / 外部引用 |
|---|---:|---|---|---|---|
| `__init__.py` | 1 | `__init__.py` | 不動 | - |  |
| `main.py` | 144 | `main.py`（composition root） | 改 import | Med | 只負責組裝；router 註冊清單與順序逐字保留；`backend.main:app` 被 `deploy/cloud_start.py`、`docker_runtime.py`、`check_observability_runtime.py` 以字串引用 |
| `errors.py` | 8 | `kernel/errors.py` | 搬 | Low | 加 `DomainError` 基底；`scripts/check_services.py` 引用，alias shim |
| `clock.py` | 25 | `kernel/clock.py` | 搬 | Low | 10 處引用；`inventory_rules.today_tw` 之後委派到這裡 |
| `cloud.py` | 13 | `kernel/settings.py` | 搬 | Low | `deploy/cloud_start.py` import `pages_origin`；永久 shim |
| `http_safety.py` | 77 | `kernel/http_safety.py` | 搬 | Med | 測試以字串 patch `backend.http_safety.MAX_REQUEST_BYTES`；必須 sys.modules alias |
| `observability.py` | 188 | `kernel/observability.py` | 搬 | Med | `deploy/logging.json:6` 字串引用；`check_repository` REQUIRED；同 commit 改兩處並留永久 shim |
| `db.py` | 29 | `kernel/db.py`（Base、MasterFields、session、transaction） | 搬 | Med | 50 處引用；`alembic/env.py` import；永久 shim |
| `security.py` | 82 | `kernel/security.py`（Claims、require、key、digest）+ `identity/service.py`（issue、authorized、ROLES） | 拆 | High | 全站最多 router 引用；`deploy/*.py` 引用 `key`；舊路徑 shim 合併 re-export 兩邊（不是單一 alias） |
| `api/__init__.py` | 1 | `api/__init__.py`（shim 套件） | 不動 | - | 保留到最後一步 |
| `api/deps.py` | 19 | `kernel/deps.py`（Member、Admin、Ident、QueryID）；`days_value`、`bool_query` 到 `inventory/interface/deps.py` | 搬+拆 | Low | `test_layering` 的 SHARED 名單同步 |
| `api/envelope.py` | 13 | `kernel/envelope.py` | 搬 | Low |  |
| `core/__init__.py` | 1 | `core/__init__.py`（shim 套件） | 不動 | - |  |
| `core/paths.py` | 4 | `kernel/paths.py` | 搬 | Low | `db`、`main`、`ops`、`avatar` 使用 |
| `core/ratelimit.py` | 31 | `kernel/ratelimit.py` | 搬 | Low | `Claims` 改從 `kernel.security` 取，消除 core -> security(DB) 依賴 |
| `core/audit.py` | 6 | `identity/service.py::audit`，facade `identity.api.audit` | 搬 | Low | 現在反向 import ORM；三個使用者：auth、masters、prices |
| `models.py` | 331 | `kernel/db.py`（Base、MasterFields）+ 各 context 的 `models.py` 或 `infrastructure/models.py`；`models.py` 變 re-export shim | 拆 | Med | 34 處引用；表集合與欄位逐一比對（見 9.2）；永久 shim；Alembic 無 target_metadata，不受影響 |
| `schemas.py` | 47 | `identity/schemas.py` | 搬 | Low | 只有 auth 用 |
| `auth.py` | 168 | `identity/router.py` + `identity/service.py` | 拆 | Med | avatar 反向 import `user_data`（同 context，內部化）；測試 patch `backend.auth.send_reset` 字串 |
| `avatar.py` | 94 | `identity/avatar.py` | 搬 | Med | `deploy/cloud_start.py:8`、`docker_runtime.py:23` 引用 `directory`、`image_url`；永久 shim |
| `mail_provider.py` | 52 | `integrations/mail/smtp.py` | 搬 | Med | 測試 patch；`ops` 狀態檢查引用；alias |
| `ai_provider.py` | 96 | `integrations/llm/openai_compat.py` + `integrations/http.py`（NoRedirect、strict_json） | 拆 | Med | 測試 patch `_generate`、`generate`；舊路徑 alias 到 openai_compat，`NoRedirect`、`strict_json` 在 openai_compat 內 re-export |
| `llm_client.py` | 194 | `integrations/llm/client.py` | 搬 | Med | 16 處引用；`get_llm_client` 被 `dependency_overrides`，函式物件必須同一個（alias 保證） |
| `synonyms.py` | 134 | `food_knowledge/domain/synonyms.py` | 搬 | Med | 8 處引用；`canonical`、`norm`、`group` 對外走 `food_knowledge.api` |
| `master_lists.py` | 58 | `food_knowledge/domain/reference_lists.py` | 搬 | Med | 10 處引用含 `scripts/seed.py`；`W1_ITEMS` 歷史資料之後移到 tests |
| `ingredient_master.py` | 20 | `food_knowledge/domain/food_names.py`（併入 `recipe_chat.food_names`） | 搬+併 | Med | 解 `diets <-> recipe_chat` 循環的關鍵 |
| `food_match.py` | 55 | `food_knowledge/domain/matching.py` | 搬 | Low |  |
| `allergen_tags.py` | 18 | `food_knowledge/domain/allergens.py` | 併 | Low | 與 `allergen_supplement` 併檔；`scripts/import_official_recipes.py` 引用 |
| `allergen_supplement.py` | 56 | `food_knowledge/domain/allergens.py` | 併 | Low |  |
| `diets.py` | 253 | `food_knowledge/domain/diets.py` | 搬 | Med | 目前 lazy import `recipe_chat.food_names`；步驟 4 先抽 `food_names` |
| `health_rules.py` | 76 | `food_knowledge/domain/health.py` | 搬 | Low |  |
| `masters.py` | 93 | `household/interface/router.py`（kitchenware 2 支 + admin tools 4 支）+ `food_knowledge/interface/admin_router.py`（admin categories 4 支） | 拆 | Med | path 與 operation_id 不變；兩個 router 在 main 註冊在原 `masters_router` 的位置（連續）；型別 `Admin` 與 ORM `Admin` 同名的問題順便消失 |
| `family.py` | 93 | `household/router.py` + `household/service.py` | 拆 | Low | 沒有外部引用；`replace_lists` 的 on_conflict 邏輯進 service |
| `household_schemas.py` | 54 | `household/schemas.py` + `notifications/schemas.py` | 拆 | Low | `StrictBody` 改 import kernel；`tests/test_household_schemas.py` 同步 |
| `notifications.py` | 63 | `notifications/router.py` + `notifications/service.py` | 拆 | Low | 測試 patch `backend.notifications.today_tw`；Ingredient ORM 改走 `inventory.api.expiring_batches` |
| `notification_rules.py` | 13 | `notifications/rules.py` | 搬 | Low |  |
| `nutrition.py` | 27 | `nutrition/router.py` | 搬 | Low | 測試 patch `backend.nutrition.SOURCE` |
| `nutrition_rules.py` | 85 | `nutrition/rules.py` | 搬 | Low | `scripts/import_nutrition.py` 引用 |
| `ingredients.py` | 282 | `inventory/interface/router.py`（dashboard、ingredients、expiring、categories、catalog、estimate-expiry、{id} 系列）+ `inventory/application/*.py`（add_batch、consume、patch、delete、queries）+ `inventory/infrastructure/repository.py`（SQL）+ `inventory/domain/stock_batch.py`（轉換規則）+ `intake/interface/router.py`（photo-intake） | 拆 | High | 試點；路由順序（`/expiring`、`/categories`、`/catalog`、`/estimate-expiry` 在 `/{id}` 前）不可變；`recipes`、`shopping_actions` 借用的 helper 變 `inventory.api` |
| `inventory_rules.py` | 145 | `inventory/domain/expiry.py`（expiry_status、estimate_expiry、parse_shelf_life）+ `food_knowledge/domain/storage_rules.py`（storage_rule 與 `backend/data/storage_rules.json` 載入） | 拆 | Med | 19 處引用，`today_tw` 被 53 處 patch / import；舊路徑 alias 到 `inventory.domain.expiry` 並 re-export `today_tw` |
| `inventory_schemas.py` | 139 | `inventory/interface/schemas.py` + `kernel/schemas.py`（StrictBody） | 拆 | Low | 8 條跨 context 邊只因為 StrictBody |
| `recognition.py` | 82 | `intake/interface/router.py` + `intake/application/recognize.py` | 拆 | Med | 測試 patch `recognition`；`/ingredients/recognize` 的註冊位置不變 |
| `recognition_rules.py` | 57 | `intake/domain/image_rules.py` | 搬 | Low | `validate_result`/`name_ok` 疑似死碼，另議 |
| `recognition_categories.py` | 87 | `food_knowledge/domain/reference_lists.py`（`OFFICIAL_CATEGORIES`）+ `intake/infrastructure/category_projection.py`（讀 `m2/data`、m2 投影 ACL） | 拆 | Low | `Path(__file__).with_name('m2')` 要改成 `kernel.paths`；inventory 不再 import intake |
| `recognition_quota.py` | 40 | `intake/domain/quota.py`（上限政策）+ `intake/infrastructure/quota_repository.py`（advisory lock、GeminiUsage upsert） | 拆 | Low | advisory lock key 與 env 名稱不變 |
| `m2_host.py` | 103 | `intake/infrastructure/m2_acl.py` | 搬 | Med | `build_service` 被 4 個測試 / e2e import；alias |
| `recipes.py` | 621 | `recipes/interface/router.py` + `recipes/application/{recommend,chat,rating,history,complete_cooking}.py` + `recipes/infrastructure/repository.py` | 拆 | High | 621 行；`/recipes/history` 在 `/{id}` 前；`restrictions_for` 搬到 `household.api` |
| `recipe_rules.py` | 443 | `recipes/domain/rules.py` | 搬 | Med | 22 處引用；與 `recipe_chat`、`preferences` 的循環先解 |
| `recipe_schemas.py` | 102 | `recipes/interface/schemas.py` | 搬 | Low |  |
| `recipe_chat.py` | 405 | `recipes/domain/chat_parse.py`（純）+ `recipes/application/chat.py`（編排 LLM） | 拆 | Med | `food_names` 已移到 food_knowledge |
| `chat_settings.py` | 41 | `recipes/domain/chat_settings.py` | 搬 | Low |  |
| `preferences.py` | 139 | `recipes/domain/taste.py` | 搬 | Med | `PreferenceProfile`、`features`、`catalog_key` 變 recipes 的 published language；meal_planning 透過 `recipes.api` 取得 |
| `rating_store.py` | 36 | `recipes/infrastructure/rating_repository.py` | 搬 | Low | 測試 `from backend import rating_store`；alias |
| `recipe_library.py` | 68 | `recipes/domain/admission.py`（收錄規則）+ `recipes/application/library.py` | 拆 | Low | `scripts/import_recipe_library.py` 引用 |
| `recipe_sources.py` | 243 | `recipes/infrastructure/mealdb_source.py` | 搬 | Med | 15 處引用；`get_recipe_source` 被 override |
| `web_recipes.py` | 343 | `recipes/infrastructure/web_recipe_source.py` | 搬 | Med | `get_web_recipe_source` 被 override |
| `recipe_translate.py` | 34 | `recipes/infrastructure/translator.py` | 搬 | Low |  |
| `llm_rerank.py` | 116 | `recipes/infrastructure/llm_reranker.py`（port `Reranker` 在 `recipes/domain/ports.py`） | 搬 | Low | 10 個測試引用 |
| `meal_plans.py` | 139 | `meal_planning/interface/router.py` + `meal_planning/application/{legacy_plan,preference_preview,rate_day,to_shopping}.py` | 拆 | Med | 引用 4 個 router，全部改走各 context 的 api |
| `weekly.py` | 272 | `meal_planning/interface/draft_router.py` + `meal_planning/application/{draft,swap,confirm,history}.py` + `meal_planning/domain/draft_signature.py` | 拆 | High | `draft` 一個函式 6 種責任；維持沒有 operation_id；`include_router` 結構不變 |
| `meal_plan_rules.py` | 319 | `meal_planning/domain/planner.py`（319 行，之後再拆 candidates / budget） | 搬 | Med | 改依賴 `TasteProfile` Protocol 與 `QuoteSelector` Protocol |
| `meal_plan_schemas.py` | 23 | `meal_planning/interface/schemas.py` | 搬 | Low |  |
| `weekly_catalog.py` | 143 | `meal_planning/domain/catalog_options.py`（canonical、measure、catalog_options）+ `meal_planning/infrastructure/catalog_reader.py`（load_catalog，經 `recipes.api`） | 拆 | Low |  |
| `weekly_stock.py` | 54 | `meal_planning/domain/allocation.py`（allocate、applied）+ `meal_planning/infrastructure/stock_reader.py`（經 `inventory.api`） | 拆 | Low |  |
| `weekly_search.py` | 112 | `meal_planning/domain/search.py` | 搬 | Low |  |
| `weekly_preferences.py` | 27 | `meal_planning/infrastructure/taste_reader.py`（經 `recipes.api`） | 搬 | Low | 目前直接讀 Recipe、RecipeRating ORM |
| `prices.py` | 64 | `pricing/interface/router.py` + `pricing/application/offers.py` | 拆 | Med | 測試 patch `prices` 與 `prices.shopping_live`；`get_offers` 變 `pricing.api.offers` |
| `price_schemas.py` | 35 | `pricing/interface/schemas.py` | 搬 | Low |  |
| `price_admin_rules.py` | 12 | `pricing/domain/admin_rules.py` | 搬 | Low |  |
| `verified_price_rules.py` | 83 | `pricing/domain/verified_import.py` | 搬 | Low | `scripts/import_verified_prices.py` 引用 |
| `shopping_live.py` | 430 | `pricing/infrastructure/markets/live.py`（第一步整檔；之後每家賣場一檔） | 搬 | Med | 4 個測試 patch `live`；剛加快取與限流（fb6d88b），不改邏輯 |
| `weekly_prices.py` | 187 | `pricing/infrastructure/price_cache.py` | 搬 | Med | `main.py` lazy import、`scripts/m6_local.py` 引用；快取檔格式不變 |
| `weekly_amis.py` | 65 | `pricing/infrastructure/amis.py` | 搬 | Low |  |
| `shopping.py` | 78 | `shopping/router.py` + `shopping/service.py` | 拆 | Low | `merge_pending`、`shopping_list` 成為 `shopping.api` |
| `shopping_actions.py` | 77 | `shopping/router.py`（repurchase、live-prices x2、restock 四支，path 不變）+ `shopping/service.py` | 併 | Med | `create_batch` 改 `inventory.api.add_batch`；live 查價改 `pricing.api` |
| `shopping_rules.py` | 38 | `pricing/domain/quotes.py`（select_quotes、filter_values、STORES、FIELDS）；`confirmed_quantities` 若確認為死碼則刪 | 拆 | Med | 消除 pricing -> shopping 反向依賴 |
| `shopping_schemas.py` | 85 | `shopping/schemas.py` + `pricing/domain/money.py`（decimal_number 與價格欄位型別） | 拆 | Low | `price_schemas`、`verified_price_rules` 目前反向依賴它 |
| `ops.py` | 130 | `ops/router.py` + `ops/service.py` | 拆 | Med | `check_repository` REQUIRED 含 `backend/ops.py`（同 commit 改）；6 處 patch `ops`；shim alias |

### 7.2 `models.py` 的拆法

32 個對應資料表的 ORM 類別依擁有者拆；`Base`、`MasterFields` 進 `kernel/db.py`。舊 `backend/models.py` **永久保留**為 re-export shim，讓 `alembic/env.py`（只 import `backend.db`）、34 處 `backend.models` 引用（tests、scripts、e2e）不用動，同時確保 import `backend.models` 就會註冊所有表。

| 新位置 | ORM 類別（表） |
|---|---|
| `identity/models.py` | `User`（users）、`Admin`（admins）、`SessionFields`、`UserSession`、`AdminSession`、`PasswordReset`、`AdminLog` |
| `household/models.py` | `FamilySettings`、`FamilyMember`、`MemberFoodRestriction`、`UserKitchenware`、`Kitchenware`（kitchenware_catalog） |
| `food_knowledge/infrastructure/models.py` | `FoodCategory`、`FoodCatalog`、`FoodCatalogCategory` |
| `inventory/infrastructure/models.py` | `Ingredient`、`IngredientCategory`、`IngredientUsageLog`（新 class，表已存在，**不產生 migration**） |
| `intake/infrastructure/models.py` | `OCRRecord`、`GeminiUsage` |
| `recipes/infrastructure/models.py` | `Recommendation`、`Recipe`、`RecipeRating`、`RecipeCatalog`、`RecipeIngredient`、`RecipeStep`、`RecipeKitchenware`、`CookingHistory` |
| `meal_planning/infrastructure/models.py` | `WeeklyMealPlan`、`WeeklyMealDay` |
| `shopping/models.py` | `ShoppingItem` |
| `pricing/infrastructure/models.py` | `PriceComparison` |
| `nutrition/models.py` | `FoodNutrition` |
| `notifications/models.py` | `Notification` |

驗證：搬前後 `sorted(Base.metadata.tables)` 與每張表的欄位、型別、約束、索引逐項相等的測試（見 §9.2）。

---

## 8. 遷移計畫

### 8.1 原則

- **strangler**：每一步是獨立 PR，結束時 `uv run pytest -q`、`uv run python scripts/check_structure.py`、`uv run python scripts/check_repository.py --require-locks --require-git` 全綠；PG 測試（`FRESHCHEF_PG_TEST=1`）也綠。
- **搬移步驟不改行為**。需要改行為的（鎖拆分、GET 寫入、normalize 單一化）一律另開步驟並標 High。
- 未遷完的耦合以 import-linter `ignore_imports` 登記，遷完即刪。
- 任一步都能單獨 revert。

### 8.2 順序與估時

```mermaid
flowchart LR
  s0["0 基線<br/>1h"] --> s1["1 kernel<br/>6h"]
  s1 --> s2["2 integrations<br/>4h"]
  s2 --> s3["3 ORM 拆檔<br/>5h"]
  s3 --> s4["4 food_knowledge<br/>7h"]
  s4 --> s5["5 identity<br/>6h"]
  s5 --> s6["6 household + nutrition<br/>5h"]
  s6 --> s7["7 inventory 試點<br/>28h"]
  s7 --> s8["8 notifications<br/>2h"]
  s8 --> s9["9 pricing<br/>8h"]
  s9 --> s10["10 intake<br/>6h"]
  s10 --> s11["11 shopping<br/>5h"]
  s11 --> s12["12 recipes<br/>14h"]
  s12 --> s13["13 meal_planning<br/>14h"]
  s13 --> s14["14 ops 與收尾<br/>5h"]
```

| 步 | 內容 | 風險 | 估時 | 備註 |
|---:|---|---|---:|---|
| 0 | 記錄基線：pytest / PG 通過數、`/openapi.json` 快照、route 清單（含順序）；import-linter 先 report-only | Low | 1h | 快照腳本進 `scripts/`（見 §9.4） |
| 1 | `kernel/`：`StrictBody`、errors、clock、paths、settings、deps、envelope、db（Base）、security 拆分（JWT 在 kernel、`issue/authorized` 先留原處）、ratelimit、http_safety、observability（**同 commit 改 `deploy/logging.json:6`**）；舊路徑 alias；`api/`、`core/` 變 shim 套件 | Med | 6h | `test_layering.SHARED` 同步 |
| 2 | `integrations/`：`http.py`（NoRedirect、strict_json）、`llm/`、`mail/`；`ai_provider`、`llm_client`、`mail_provider` alias | Med | 4h | 測試 patch 最多，單獨一個 PR |
| 3 | ORM 拆檔 + `models.py` re-export shim；加 schema 等價測試 | Med | 5h | 不改任何表 |
| 4 | `food_knowledge/`：domain 純函式搬入；`food_names` 抽出以解 `diets <-> recipe_chat`；`OFFICIAL_CATEGORIES` 搬入；`masters` 的 categories 部分拆出 | Med | 7h | 之後 `inventory -> intake`、`food_knowledge -> recipes` 兩個反向邊消失 |
| 5 | `identity/`：`auth`、`avatar`、`schemas`、`security` 的 DB 部分、`audit`；`identity/api.py` | Med-High | 6h | `security` shim 是合併式 re-export |
| 6 | `household/`（含 `masters` 的 kitchenware / tools）、`nutrition/` | Low | 5h | `restrictions_for` 搬到 `household/api.py` |
| 7 | **`inventory/` 試點**：7a 整個搬進四層資料夾、行為不變（6h）；7b 聚合 + port + mapper + SQL repository（12h）；7c 用例 + 事件 + 薄 router + `api.py`（7h）；7d 驗收與回顧（3h） | High | 28h | 完成後做一次回顧，決定第二波範圍 |
| 8 | `notifications/` | Low | 2h | 改走 `inventory.api` |
| 9 | `pricing/`：`prices`、schemas、rules、`shopping_live`、`weekly_prices`、`weekly_amis`；`pricing/api.py`；方向反轉（消除 `pricing -> shopping`） | Med | 8h | 快取檔格式與 fb6d88b 的限流不動 |
| 10 | `intake/`：`recognition*`、`m2_host` -> ACL；photo-intake 端點從 `ingredients` router 移來 | Med | 6h | 路由註冊位置驗證（§9.3） |
| 11 | `shopping/`：`shopping`、`shopping_actions` 併 | Low | 5h | 4 支 `m7_*` 路徑不變 |
| 12 | `recipes/`：先整體搬入四層（6h），再把 `recipes.py` 拆成用例（8h） | High | 14h | `/recipes/history` 在 `/{id}` 前 |
| 13 | `meal_planning/`：`meal_plans`、`weekly`、規則；`WeeklyPlan` 聚合（第二波） | High | 14h | 上游 `api.py` 都已就位才開始 |
| 14 | `ops/`；shim 收尾（保留永久 shim 7 個）；import-linter 轉 blocking；刪除 `test_layering.py` 舊測試；更新 `check_repository.REQUIRED` | Low | 5h | |
| | **合計** | | **約 116h** | 不含 code review 往返 |

行為變更（**不在上表，各自獨立 PR**）：D7 `FOR UPDATE` 鎖拆分、notifications GET 寫入、normalize 單一化。建議順序：試點（步驟 7）完成後再做鎖拆分，因為用例已經接受 `session`，改動集中在 `identity.api` 與 interface 的依賴。

### 8.3 sys.modules alias shim 清單

規則同 [codebase-map.md](codebase-map.md) §3.4：shim 一律是 alias，不是 `import *`，否則 `monkeypatch.setattr(module, ...)` 打到另一份物件，測試綠但沒測到。

```python
# backend/ai_provider.py  (compat alias; remove after one release cycle)
import sys
from backend.integrations.llm import openai_compat as _m
sys.modules[__name__] = _m
```

- 掃描 `tests/`、`e2e/`、`scripts/`、`deploy/`、`alembic/` 後，**幾乎每個舊模組都被引用**（約 68 個），其中被 monkeypatch 的有：`ops`（6）、`shopping_live`（`live` 6 + 4 + `prices.shopping_live` 1）、`recognition`（2）、`prices`（2）、`mail_provider`（2）、`inventory_rules`（2；`today_tw` 53 處 import / patch）、`weekly`（1）、`rating_store`（1）、`ai_provider`（1）、字串 patch：`backend.nutrition.SOURCE`、`backend.notifications.today_tw`、`backend.http_safety.MAX_REQUEST_BYTES`。`dependency_overrides` 的鍵（`get_clock`、`get_llm_client`、`get_recipe_source`、`get_web_recipe_source`）要求函式物件身分相同。
- **1:1 搬移的模組**用 alias。**拆成多檔的模組**（`ingredients`、`recipes`、`weekly`、`meal_plans`、`prices`、`shopping_actions`、`auth`、`security`、`recognition`、`ops`）沒有單一目的地，alias 做不到；這些模組的測試在**同一個 PR** 改成新路徑（這些是我們自己的測試，改 import 不是「改行為」），舊路徑留一個 re-export 模組只給 scripts / deploy 用。
- **永久 shim**（外部以字串或 deploy 引用）：`backend.main`、`backend.db`、`backend.models`、`backend.security`、`backend.avatar`、`backend.cloud`、`backend.observability`。其餘一個版本週期後移除。
- 每個 alias 檔第一行註明移除條件，`scripts/check_structure.py` 之後可以加「alias 檔不得含邏輯」檢查。

### 8.4 `tests/test_layering.py` 更新規則

1. 舊的 `SHARED` 以相對模組名為 key（`auth`、`ingredients`、`masters`），搬完就失效。每個 context 遷完時，把它對應的 key 換成 import-linter 契約，**不要兩邊都留**（避免兩套規則互相矛盾）。
2. `test_shared_layers_do_not_import_routers` 掃 `api/`、`core/`：改為掃 `kernel/`，且 kernel 不得 import 任何 context（契約 5 已涵蓋，測試可刪）。
3. 步驟 14 之後 `test_layering.py` 只留一個測試：呼叫 `lint-imports` 並要求回傳 0（讓 `pytest` 一次跑完，沒裝 import-linter 的環境跳過）。

---

## 9. 工具與驗證影響

### 9.1 現有 gate

| 項目 | 影響 | 動作 |
|---|---|---|
| `scripts/check_structure.py` | 已用 `rglob("backend")` 掃描，router 可以搬 | 搬完跑一次確認；之後可加「每個 context 必有 `api.py`」 |
| `scripts/check_repository.py` REQUIRED | 含 `backend/main.py`、`backend/observability.py`、`backend/ops.py`（第 16、27 行） | 搬 observability 與 ops 的同一個 PR 改成 `backend/kernel/observability.py`、`backend/ops/router.py` |
| `deploy/api.Dockerfile`、`cloud.Dockerfile` | `COPY backend/ backend/` 整包複製，新增子套件不用改 | 無；步驟 1 後各跑一次 `docker build` 確認 |
| `.dockerignore` | `!backend/` + `!backend/**` | 無 |
| `alembic/env.py` | 只 import `backend.db`，無 `target_metadata` | `backend/db.py` 永久 shim；0013 migration 不 import backend |
| `deploy/logging.json:6` | 字串 `backend.observability.SafeRuntimeFormatter` | 永久 shim 或同 commit 改成 `backend.kernel.observability...` |
| `pyproject.toml` | `testpaths = ["tests", "backend/m2/tests"]` | 新增 context 內的測試放 `tests/<context>/`；不需改 testpaths |
| CI（`.github/workflows/ci.yml`） | 沒有 import-linter | dev 依賴加 `import-linter`，在 `check_structure` 後加一個 step：`uv run --locked lint-imports`；`uv.lock` 要更新（CI 有 `git diff --exit-code -- uv.lock`） |

### 9.2 ORM 等價測試（步驟 3）

新增 `tests/test_models_equivalence.py`：以搬移前產生的快照（表名、欄位、型別、nullable、server_default、PK / FK / unique / index / check 約束）比對 `Base.metadata`；快照由 `scripts/` 內一支小腳本產生並進版控。這是「DB schema 不變」的證據，也順便擋住未來 import 順序造成漏註冊表。

### 9.3 OpenAPI 與路由順序

要求：**operation_id、path、method、參數、schema、回應完全不變；route 的註冊順序在「會互相遮蔽的路徑」之間不變**。

1. 步驟 0 存下 `app.openapi()`（FastAPI 原生，而非被 `main.py` 覆寫的 spec，因為後者只是子集合）的 JSON，與 `/openapi.yaml`、以及 `[(route.path, sorted(route.methods), route.name) for route in app.routes]` 的有序清單。
2. 每一步 diff：(a) 原生 openapi JSON 以 key 排序後必須逐位元相同；(b) 有序 route 清單中，**同一路徑前綴下 static 路徑必須在 `{id}` 動態路徑之前**（`/ingredients/expiring`、`/categories`、`/catalog`、`/estimate-expiry`、`/photo-intake`、`/recognize`；`/recipes/history`；`/meal-plans/draft|swap|confirm|week/...|preference-preview`）。這幾組是唯一有遮蔽風險的地方，寫成測試而不是人工比較。
3. `POST /ingredients/photo-intake` 與 `/ingredients/recognize` 會從 inventory 的 router 搬到 intake 的 router；`main.py` 的 `include_router` 順序目前是 `ops, auth, avatar, recognition, ingredients, masters, family, notifications, recipes, shopping, shopping_actions, prices, nutrition, meal_plans`。新順序在不違反 2(b) 的前提下允許重排；若要求「完全相同的 route 順序」，intake 的 router 放在原 `recognition` 之後、inventory 之前，photo-intake 會在 `/ingredients` 之前註冊，因為該路徑只有 POST 且沒有 `POST /ingredients/{id}`，不遮蔽任何東西。
4. `weekly` 的 router 沒有 `/api/v1` prefix，只在 `meal_plans` 掛入時才加；`meal_planning` 內維持相同結構。

### 9.4 新增工具

- `scripts/snapshot_api.py`：輸出上述 openapi JSON 與有序 route 清單；CI 與本機都能跑 diff。
- `scripts/gen_importlinter.py`：由 context 清單產生「只能碰對方 `api`」的 forbidden 契約，避免手寫 12 條。
- `tests/test_models_equivalence.py`（見 9.2）。

---

## 10. 風險與不做的事

**明確不做**

- 不改 API path、operation_id、請求 / 回應格式、錯誤碼與訊息。
- 不改環境變數名稱（`M2_DAILY_USER_LIMIT`、`JWT_SECRET_KEY` 等）。
- 不改 DB schema、不新增 alembic migration（`IngredientUsageLog` 只是替既有表補 ORM class）。
- 搬移步驟不改行為；行為變更（鎖拆分、GET 寫入、normalize 單一化、`today_tw` 與 `clock` 合併後的語意）各自獨立 PR。
- 不動 `backend/m2/`、`backend/data/`；不改 `backend.main:app`。
- 不做事件匯流排、不做 CQRS 基礎設施、不做 event sourcing、不拆微服務。
- 不把每個 context 都做成完整 DDD（見 4.11）。

**主要風險**

| 風險 | 嚴重度 | 緩解 |
|---|---|---|
| `security` 拆成 kernel + identity：每個 router 都 import | High | alias 做不到單一目的地；以合併式 shim 保留舊 `from backend.security import authorized, fail, key`；步驟 1 與 5 之間 `authorized` 仍在原處 |
| `recipes.py`（621 行）拆用例時改變行為 | High | 先整體搬進 `recipes/`（行為不變），再逐個用例搬出；每個用例搬出前先補 characterization test（現有 `test_pg_recipes`、`test_pg_recipe_chat` 是基線） |
| 試點的聚合 + mapper 增加程式量，卻沒有帶來好處 | Med | 試點有明確驗收（5.4）與回顧；結論不好就停在務實版，第二波改為務實 |
| route 順序造成路徑被遮蔽 | Med | 9.3 的順序測試 |
| monkeypatch 目標改變，測試「綠但沒測到」 | Med | 1:1 搬移用 alias；拆檔的在同 PR 改測試 import；每個 PR 檢查被 patch 的名稱仍能讓測試失敗（刻意打破一次） |
| `api.py` 變成新的上帝 facade | Med | 規則：`api.py` 只 re-export，每個函式要有至少一個外部呼叫者；超過 12 個函式就檢討是否該拆 context |
| import-linter 的 `allow_indirect_imports = true` 讓違規從 `api.py` 偷渡 | Low | `api.py` 禁止回傳 ORM 物件，型別只能是 dataclass / dict / 標準型別（code review 規則；`recipes.api` 的 `catalog_rows` 現在回傳 dict，符合） |
| Windows 路徑與中文檔名 `tests/test_pg_m7採買與比價.py` | Low | 不在本文範圍；與 [codebase-map.md](codebase-map.md) §4 一起處理 |

---

## 11. 待確認決策

| # | 決策 | 選項 | 建議 |
|---:|---|---|---|
| D1 | 戰術 DDD 的範圍 | (a) 全部完整 (b) 只有核心 context 完整 (c) 試點完整，回顧後再決定 | **(c)**：`inventory` 完整，其餘務實；回顧後才決定 `meal_planning` 是否照做 |
| D2 | `food_knowledge` 是 shared kernel 還是獨立 context | kernel / 獨立 | **獨立 context**，用 OHS + PL；理由見 §2.4 |
| D3 | `recipes` 是否拆成 `recipe_catalog`（食譜庫、評價）與 `recommendation`（推薦、對話） | 現在拆 / 之後拆 / 不拆 | **現在不拆**。證據：`recipe_ratings` 以複合 FK 指向 `recipes(user_id, id)`（推薦快照），評價與推薦共用同一組快照表；`meal_planning` 的 `TasteProfile` 同時用評價與食譜庫；拆了要新增跨 context 的快照契約卻沒有獨立的變更頻率。**切口先預留**：`recipes/domain/ports.py` 的 `CatalogRepository` 與 `RecommendationRepository` 分開，之後要拆只剩搬資料夾 |
| D4 | Repository 要寫成 Protocol 還是只放函式 | 全部 Protocol / 核心用 Protocol、其餘函式 | **核心 context（inventory、meal_planning）用 Protocol**（需要 fake 做單元測試）；其餘薄函式。同一個 context 內不混用 |
| D5 | domain 的 ORM 與 domain 物件是否分離（mapper） | 分離 / 共用 | **只有 inventory 分離**；其餘 SQLAlchemy model 兼 persistence model |
| D6 | domain event 要不要現在蓋 in-process bus | 蓋 / 只命名 / 聚合內累積 + application 同步處理 | **聚合內累積，application 同步處理**；出現第二個訂閱者再蓋 bus |
| D7 | `FOR UPDATE` 鎖拆分的時間點 | 搬移前 / 試點後 / 全部搬完 | **試點（步驟 7）完成後、步驟 8 之前**，獨立 PR；因為用例已經接受 `session`，影響面集中在 `identity.api` 與 interface 依賴。搬移期間 `authorized` 行為完全不變（見 review §3.5 的建議：`get_current_principal` 不鎖、`with_for_update` 在 service 內） |
| D8 | 語言詞彙是否在 domain 內改名（`Ingredient` -> `StockBatch`） | 改 / 不改 | **domain 與 application 改**，ORM class 名稱、表名、API path、operation_id 不改（避免 Alembic 與契約變動） |
| D9 | `identity` 要不要換成現成方案 | 自己維護 / 換 | 這是 Generic subdomain，長期該換；**本計畫不動**，只保證它只透過 `identity.api` 被使用，之後換掉的範圍就是一個資料夾 |
| D10 | `notifications` 的 GET 寫入 | 維持 / 改成事件或排程 | 搬移期維持；列為獨立行為變更，在 `StockBatchRegistered` 事件落地後處理 |
| D11 | 第二波範圍（`meal_planning` 完整 DDD） | 做 / 不做 | 看試點回顧；預設做，但上游 `api.py` 完成前不開始 |
| D12 | 與 [codebase-map.md](codebase-map.md) §4（檔名清理）的先後 | 先 / 同步 / 後 | **同步到對應步驟**：例如 `m6_local.py` 在步驟 9（pricing）改名時順便做，避免兩次大改 |
