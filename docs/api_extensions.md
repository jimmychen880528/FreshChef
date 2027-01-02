# API 擴充說明（V1.3.5 之後，可向下相容）

原始契約 `docs/FreshChef_API_V1.3.5.yaml` 保持不變（SHA256 由 `scripts/check_structure.py` 鎖定）。以下為新增的選填欄位；不帶這些欄位的舊用戶端行為不變。

## 擴充端點（不列入原 60 項）

與 Batch 14 的營運端點一樣，以下端點不在原 YAML 的 60 項中，由 `scripts/check_structure.py` 的 `EXTENSION_ROUTES` 登記；新增擴充端點時，請同時更新該清單與本文件。

### GET /api/v1/recipe-catalog

- 會員登入後讀取共用的匯入食譜（`recipe_catalog`，不綁定會員），供食譜資料庫頁與 AI 未設定時的推薦使用。
- 查詢參數：`cuisine`（選填，依料理分類篩選）、`limit`（選填，1～1000，預設 100；W2 起食譜庫超過 800 道，上限由 200 調高）、`offset`（選填，預設 0，分批讀取用），依 `id` 排序。
- 回應：`data` 為陣列，每筆含 `id`、`title`、`cuisine_tag`、`tags`、`ingredients`、`steps`、`source_text`、`required_kitchenware`、`servings`、`minutes`、`difficulty`、`source`、`source_url`、`source_license`。

### M7 採買與比價（operationId `m7_*`）

| 方法與路徑 | operationId | 說明 |
| --- | --- | --- |
| POST /api/v1/shopping/repurchase | `m7_repurchase` | 以 `ShoppingInput`（`checked` 必須為 false）把品項併回待買清單，回傳合併後的採買清單 |
| GET /api/v1/shopping/live-prices | `m7_price_search` | 查詢參數 `keyword`；即時查詢五家賣場，回應帶 `Cache-Control: no-store`（指瀏覽器端；伺服器端對同關鍵字快取 15 分鐘）。每位會員每分鐘最多 20 次真正抓取，超過回 429 `RATE_LIMITED`；快取命中不計次 |
| GET /api/v1/shopping/items/{id}/live-prices | `m7_live_prices` | 以本人採買項目名稱即時查價，回傳 `rows`、`selected`、`basis`、`observed_at`、`keyword` |
| POST /api/v1/shopping/restock | `m7_restock` | `RestockInput`；把已買項目寫入庫存並移出採買清單，成功回 201 與 `created`、`ingredient_ids`，任一項失敗整批回滾 |

細節見 `docs/features/archive/shopping-pricing/store-integration.md`。這四支在 2026-12-24 前已上線，但舊版 `check_structure.py` 只掃描固定的 12 個 router 檔，漏掉了 `backend/shopping/actions.py`，因此直到本次才補登記。

### POST /api/v1/assistant/ask（全站助手，operationId `post_assistant_ask`）

會員在右下角聊天框問網站的事。只查詢和帶路，不新增、修改、刪除任何資料；查資料的交易設為唯讀（`SET TRANSACTION READ ONLY`）。

- **請求**：`message`（必填，去頭尾空白後 1～300 字）、`history`（選填，先前使用者說的話，由舊到新，最多 5 則，每則 1～300 字）、`allow_ai`（選填，布林，預設 `false`：使用者是否同意把 `message` 與 `history` 送給 AI 判斷）。多出欄位（例如 `user_id`）或超過長度回 400；會員只由登入憑證決定。
- **回應** `data`：

| 欄位 | 說明 |
| --- | --- |
| `tool` | `inventory`、`expiring`、`shopping`、`meal_plan`、`nutrition`、`prices`、`notifications`、`household`、`kitchenware`、`recipe_history`、`help`、`recipes`、`unknown` 之一 |
| `text` | 程式寫的回答，純文字，可含換行 |
| `items` | `title`、`detail`，有對應頁面時加 `page`；最多 20 筆，超過時在 `text` 說總數 |
| `links` | `label`、`page`；`page` 是前端網址 `#` 後面的字串 |
| `handoff` | 平常為 `null`；想吃什麼、要推薦菜時為 `"recipes"`，由前端把原句送 `POST /recipes/chat` |
| `answered_by` | `rule`（程式規則）或 `ai`（規則認不出來，由 LLM 選工具） |
| `needs_consent` | 平常為 `false`；規則認不出來、有設定 LLM、而 `allow_ai` 不是 `true` 時為 `true`，此時 `tool` 為 `unknown`、沒有呼叫 LLM，前端可徵求同意後帶 `allow_ai: true` 重送 |

- **判斷**：先用程式規則（`backend/assistant/domain/routing.py`）；認不出來、而且 `allow_ai` 為 `true` 才請 LLM（先 Gemini、再本機 Qwen）從上面的清單選工具。LLM 沒設定、逾時、格式錯誤或選了清單外的工具，一律回 `unknown` 並列出可以問什麼。
- **隱私**：沒有同意（`allow_ai`）就不呼叫 LLM；同意後也只送 `message` 與 `history`，庫存、家人、過敏等查到的資料不送。不記錄原句。
- **內容**：報價標示「示範價」或「有來源」，兩種不混在一起比；過期食材一律提醒不要食用；營養只列資料，不提供醫療建議；要求新增、修改、刪除時，說明不能代為操作並附頁面連結。
- **接著聊**：由 `history` 推得最近明確提到的食材（不存狀態）；下一句沒有主詞、而且是問單一食材的說法（「什麼時候到期」「熱量多少」）才沿用，問整體的說法不沿用。招呼（你好、謝謝、好）用規則回答，`tool` 為 `help`。
- **一句問兩件事**：有標點或「還有／另外／順便」分開、兩段都各自認得出來，而且不含找食譜或要求修改時，兩段都答；`tool` 用第一段的，`items` 合計最多 20 筆。
- **家人能不能吃**：使用者說的稱呼只在查資料時和登記的名字比對；只回答登記了什麼，不回答可不可以吃。
- **營養**：第一句回答問的那種營養素；同一食材有多筆時說明筆數、範圍和舉例；沒有數值就說沒有，不當成 0；肉類不同部位不混用。
- **說明內容**：`backend/assistant/data/help.json`，每次問到時才讀；檔案不存在或格式錯誤不影響網站。

## POST /api/v1/recipes/recommendations：AI 未設定時改由食譜資料庫推薦

- AI 停用（`AI_ENABLED` 不是 `1`）或缺少設定時，不再回 503，而是從 `recipe_catalog` 產生推薦。回應格式與 AI 推薦完全相同（與 GET /recipes/{id} 一致），仍可接著完成料理、寫入日記。
- 今日推薦已不使用 `AI_*`（那組設定只給食材辨識）；改為「程式先挑候選、地端 LLM 再排」，見下方「LLM 重排」。LLM 沒設定或失敗時一律用程式排序，不回 503。
- 規則沿用 AI 路徑：過敏／忌口、`allow_missing`、`difficulty`、`prioritize_expiring`、`count`，以及下一節的排序與廚具規則。另外，catalog 標記的「過敏原:X」也會比對過敏，且至少一項食材要和庫存（NFKC＋casefold）相符才會列入。`low_oil_low_salt` 在資料庫推薦中不影響結果。
- 資料庫推薦的 `warnings` 會多一句「此食譜來自食譜資料庫（非 AI 生成），份量與時間請依實際情況調整。」；catalog 沒有烹調時間時，回應不含 `minutes`（與原本 minutes 為 null 時相同）。

## 推薦排序、缺料與缺廚具（POST /recipes/recommendations、GET /recipes/{id}、GET /recipes/history）

### 常備調味料

後端只有一份清單（`backend/recipes/domain/rules.py` 的 `STAPLES`）：水、冷開水、清水、鹽、食鹽、醬油、生抽、老抽、食用油、油、沙拉油、橄欖油、香油、麻油、白醋、醋、米酒、料酒、砂糖、白糖、糖、胡椒粉、黑胡椒、白胡椒、黑胡椒粉、白胡椒粉（NFKC＋casefold 比對）。W2 起再加入食譜庫用到的醬料、香料、麵粉、枸杞等（完整清單以程式為準），蛋類（`EGGS`）也比照：不算齊全、不列缺料。常備調味料視為家中都有：`available` 一律為 true，不算缺料，也不計入已有食材比例。

### 不再有「主要食材」

`primary_ingredient_id` 仍可傳（舊用戶端不會出錯），但後端完全忽略：不過濾、不排序、不傳給 AI，也不記錄。

### 缺廚具不排除

- 可用廚具＝使用者擁有，且在這次請求的 `kitchenware_ids` 中勾選；沒勾選任何廚具（不帶或 `[]`）時＝擁有的全部廚具。
- 需要的廚具不在可用廚具內時，食譜照常列出，但排在後面，並在 `warnings` 末尾加一句：`需要：烤箱（未勾選）`（擁有但沒勾選）或 `需要：烤箱（你目前沒有）`；多個廚具以「、」連接。這句話是推薦當下的狀態，之後不會更新。
- `kitchenware_ids` 含不存在的廚具 ID 仍回 400。

### 排序（AI 與資料庫推薦相同）

1. 食材齊全且廚具齊全
2. 食材齊全但缺廚具
3. 部分食材且廚具齊全
4. 部分食材且缺廚具

「食材齊全」＝除常備調味料與提味的辛香料（`AROMATICS`：青蔥、珠蔥、大蒜、蒜苗、老薑、嫩薑、辣椒、香菜、九層塔、紅蔥頭）外的食材都有庫存。只缺辛香料的菜不會被排到「缺食材」那組，但 `missing_ingredients` 與理由照樣列出；菜名就寫著的（蔥爆牛肉的蔥）算主要食材。同一組裡完全不缺的一定在只缺辛香料的前面。組內再依序比較：主要食材的已有比例（高→低）→ 勾選 `prioritize_expiring` 時的即期食材數（3 天內到期）→ 非調味料的已有食材數 → 難度（easy→hard）；同分時維持原順序。最後取前 `count` 筆。有 LLM 重排時，LLM 只影響**組內**順序（以及最後一個放不滿的組要挑哪幾道），不能把較好組別的菜剔除（見「LLM 重排」）。

### 回應欄位（每道菜）

| 欄位 | 型別 | 說明 |
|------|------|------|
| `missing_ingredients` | string[] | **新增**。缺少的食材名稱（不含常備調味料），依食譜食材順序。空陣列＝食材齊全 |
| `missing_kitchenware` | string[] | 既有欄位，判定改為：需要但不在可用廚具中的廚具名稱。推薦、詳細與日記都依「推薦當時的勾選」加上「目前擁有的廚具」計算，空陣列＝廚具齊全 |
| `ingredients[].available` | boolean | 既有欄位；常備調味料一律為 true |

範例：

```json
{"id": 31, "title": "炒蛋", "servings": 2, "base_servings": 2, "difficulty": "easy",
 "missing_ingredients": [], "missing_kitchenware": ["炒鍋"],
 "ingredients": [{"ingredient_id": 12, "name": "雞蛋", "quantity": 2.0, "unit": "顆", "available": true},
                 {"ingredient_id": null, "name": "鹽", "quantity": null, "unit": "適量", "available": true}],
 "steps": ["..."], "required_kitchenware": ["炒鍋"],
 "warnings": ["食材存在不代表份量足夠...", "需要：炒鍋（未勾選）"]}
```

## LLM 重排（POST /api/v1/recipes/recommendations）

流程：程式先從 `recipe_catalog`（加上啟用時的 TheMealDB）篩出候選 → 依上一節四組排序，取前 max(12, `count`＋5) 道 → 交給 LLM（開了 `GEMINI_LLM_ENABLED` 時先用 Gemini，失敗再用地端 Ollama 的 Qwen）依偏好排出最多 `count` 道的順序 → 等待結束後重新讀取庫存、限制與廚具，再檢查一次才存檔。

- **設定（`.env`）**：`OLLAMA_BASE_URL`（例：`http://127.0.0.1:11434`，只接受 http/https、不可含帳密）、`OLLAMA_MODEL`（例：`qwen2.5:7b`）、`OLLAMA_TIMEOUT_SECONDS`（1～120，預設 20）。前兩項任一留空＝不用 Qwen。
- **先用 Gemini（`.env`）**：`GEMINI_LLM_ENABLED=1` 且有 `GEMINI_API_KEY` 時，解析需求、排序、翻譯都先呼叫 Gemini；`GEMINI_LLM_MODEL`（預設 `gemini-3.5-flash-lite`，可用逗號列最多 3 個依序嘗試）、`GEMINI_LLM_TIMEOUT_SECONDS`（1～120，預設 15）。回 429、503 或逾時 → 改用 Qwen，Gemini 冷卻 5 分鐘（跨請求共用）；回答格式不對 → 這次改用 Qwen，不冷卻。都失敗 → 規則排序。`recipe_recommendations.model` 記實際回答的模型。開啟後對話內容、食材名稱、廚具與飲食限制會送到 Google（不送姓名、帳密、使用者 ID）。
- **第一次較慢（冷啟動）**：第一次呼叫要先把模型載入，可能超過 1 分鐘，超過逾時就會退回規則推薦。可以先執行 `ollama run qwen2.5:7b` 預熱；後端每次呼叫都帶 `keep_alive: "30m"`，30 分鐘內模型會保持載入。
- **安全**：過敏、忌口、難度、廚具都由程式在產生候選時檢查，LLM 看不到被排除的菜。送給 LLM 的只有候選菜名、食材名、剩餘天數與偏好，不含人名或帳號。LLM 只能回候選編號：不存在或重複的編號會被略過、挑太多只取前 `count` 道，保留其餘有效的；一個有效的都不剩、或多出欄位，整份回答才作廢，並在後端 log 記一行 `LLM 退回規則推薦：<錯誤類別> <訊息>`（不含候選或使用者資料）。LLM 挑的少於 `count` 道也接受。
- **退回行為**：沒設定 LLM、連不上、逾時或回答不合格時，直接用程式的四組排序取前 `count` 道，理由同下方「推薦理由」。此時 `recipe_recommendations.model` 記 `recipe-catalog`、`prompt_version` 記 `catalog-v1`；有用 LLM 時記 `ollama:<模型>`、`rerank-v3`（v2 起不請 LLM 寫理由；v3 改為最多 10 道）。
- **排序與入選**：LLM 只提供偏好順序，不決定誰入選。全部候選依（四組組別, LLM 名次（沒挑到＝排在挑到的後面）, 規則名次）排序後取前 `count` 道，所以較好組別的菜一定在前面（例：唯一食材齊全的菜即使 LLM 沒挑，也排第 1）。等待期間庫存變動導致組別改變，存檔前會再依四組排一次。
- **推薦理由**：一律由程式用真實資料產生，LLM 只排序；LLM 回答裡若帶理由（可能寫錯日期或用簡體字）會被忽略，不會給使用者看。格式以「；」分段：3 天內到期的庫存（最早的 2 樣，「今天／明天／N 天後到期」）、缺料數量與前 3 樣（或「食材齊全」）、缺廚具提醒。例：「用掉今天到期的板豆腐；還缺 1 樣：青蔥」「用掉 2 天後到期的雞蛋；食材齊全；需要：炒鍋（你目前沒有）」。理由在存檔前依最新庫存重新產生。
- **翻譯**：外部（英文）食譜被挑中時，請同一個 LLM 翻譯菜名與步驟；步驟數不同或失敗就保留英文，並在 `warnings` 加「翻譯暫時無法使用，以下為英文原文。」食材名稱不交給 LLM 翻譯。

### 回應：新增選填欄位（只在 POST /recipes/recommendations 的回應中）

| 欄位 | 型別 | 說明 |
|------|------|------|
| `reason` | string | 推薦理由（程式依庫存效期、缺料與廚具產生，見上方） |
| `source` | string | 食譜來源：`recipe-catalog`（食譜資料庫）、`themealdb`、`web_search`（這次上網找到）或 `web_library`（之前上網找到、已收進食譜庫） |
| `source_url` | string \| null | 外部與網路食譜的原始網址；其他為 null |
| `ranked_by` | string | `ai`：LLM（Gemini 或 Qwen）排序；`rule`：沒設定 LLM、或 LLM 失敗而改用規則排序。同一次回應每筆都相同，前端據此顯示橫幅 |

這四個欄位**不存進資料庫**，所以 GET /recipes/{id} 與 GET /recipes/history 不會有；其餘欄位兩者相同。

## TheMealDB 來源（POST /api/v1/recipes/recommendations）

- **設定（`.env`）**：`MEALDB_ENABLED=1` 才啟用（預設 0）；`MEALDB_API_KEY`（預設 `1`，只限開發與學習用途，正式上線請換付費金鑰）；`MEALDB_TIMEOUT_SECONDS`（1～15，預設 4）。
- 只送出庫存食材的英文名稱（依效期排序，最多 3 個），不送任何使用者資料。連線不走環境代理、不跟隨轉址，單次回應上限 2 MiB。
- 外部食譜轉成與 `recipe_catalog` 相同的格式，再走同一套檢查：過敏（英文食材另以關鍵字標成 11 類過敏原，類別也會擋到該類的品種）、忌口、難度、少油少鹽（英文 deep/shallow fry 視為油炸）、廚具（由步驟文字推測，只會是固定 8 項）。常見食材（肉類、培根、牛腩、海鮮、蔥蒜、香菜、乳製品、油脂、醬料等）以 `EN_TO_ZH` 對照成中文；對不到中文的英文食材保留英文，會算成缺料。英文名稱即使對不到中文，少油少鹽也會計入：油脂（oil、lard、ghee、dripping、suet、goose/duck/bacon/beef fat，比例 1；butter、margarine 比例 0.8，butter beans 不算）、鹽（salt，不含 salted；stock cube、bouillon 沒有可用份量時以 3 克估算）、醬料（soy/oyster/fish sauce，含鹽比例 0.15）。
- **有任何飲食限制時不查外部**：本次推薦適用的成員（`member_ids`；沒指定＝全部成員）只要有任何過敏（`allergens`）、忌口（`avoid_foods`）或不喜歡（`dislikes`），就完全不查 TheMealDB，只用 `recipe_catalog`（不論 `exclude_dislikes`）。原因：限制是自由輸入，中文詞比不到英文食材名稱（例：過敏「豬肉」擋不到 Bacon），英文關鍵字也只涵蓋 11 類過敏原。
- **退回行為**：逾時、連不上或格式不對時，外部結果視為空清單，只用資料庫推薦；不會因此失敗。
- 外部食譜的 `warnings` 會多一句「此食譜來自 TheMealDB（英文食譜，經翻譯），份量與步驟請自行確認。」，沒有烹調時間（`minutes` 為 null），難度依步驟數粗估。

## 對話推薦：POST /api/v1/recipes/chat（新增端點，operationId `post_recipes_chat`）

使用者用一句話描述想煮什麼（例：「想喝清淡的湯，15 分鐘內」），先找食譜庫，不夠再找 TheMealDB，還是不夠或沒有一道符合全部條件就上網找。回覆一律是食譜清單：LLM 只把描述解析成關鍵字，不回自由文字。

**請求**：`POST /recipes/recommendations` 的全部欄位與規則，另加：

| 欄位 | 型別 | 說明 |
|------|------|------|
| `message` | string，必填 | 這次的描述，去頭尾空白後 1～200 字 |
| `history` | string[]，選填 | 先前的描述（只有使用者說的話），由舊到新，最多 5 則，每則 1～200 字 |
| `diets` | string[]，選填 | 這段對話說過的飲食限制：把上一次回應的 `diets` 原樣帶回（`history` 只有 5 則，不帶會忘記）。最多 20 個；不認得的代號回 400。代號與規則見 `docs/features/archive/recommendation/diets.md` |

超過長度、空字串或多出欄位回 400 `VALIDATION_ERROR`（與其他端點相同，不是 422）。

**回應** `data`：

| 欄位 | 型別 | 說明 |
|------|------|------|
| `recipes` | array | 每筆與今日推薦相同（含已存檔的 `id`、`reason`、`source`、`source_url`、`ranked_by`），可直接走既有詳細與完成流程。食譜庫命中的菜，`reason` 後面會加「；符合：湯、蛋」 |
| `understood` | string | 程式用 LLM 解析出的關鍵字組成，例：「湯、清淡、15 分鐘內、不要辣」；解析失敗時為空字串 |
| `note` | string | 下列其中之一（見流程） |
| `ranked_by` | `ai` \| `rule` | 同今日推薦 |
| `diets` | string[] | 目前生效的飲食限制，例：`["halal","allergy:蝦"]`。不存進資料庫 |

**流程**：
1. LLM（先 Gemini，失敗再本機 Qwen）把 `message`＋`history` 解析成 `{"keywords_zh":[≤5],"styles":[≤3],"keywords_en":[≤3],"max_minutes":整數或null,"avoid":[≤5]}`（`keywords_zh` 是菜名或食材，`styles` 是清淡、辣、快速這類口味或做法偏好）。合併 `history` 時以最新的 `message` 為準：換了新的菜或主要食材就丟掉舊的，條件衝突照最新的。以 Pydantic（`extra=forbid`）驗證；英文詞只能有字母、空白、連字號。提示詞版本 `chat-v3`（見下方「W2 M4」）。沒設定 LLM 或解析失敗 → 用程式關鍵字比對，note「AI 暫時無法使用，改用關鍵字比對；…」；連關鍵字都認不出來才是一般推薦，note「AI 暫時無法使用，以下是一般推薦」。
2. 食譜庫比對：關鍵字（只展開 `synonyms` 同義詞，不用過敏用的衍生品別名，否則豆腐會展開成大豆）出現在菜名、標籤（不含「過敏原:X」）、食材或步驟就算命中；單字關鍵字（例「湯」）不比對步驟，避免「一湯匙」誤中。關鍵字之間是「任一命中」；完全找不到食譜的關鍵字當軟條件，不擋其他關鍵字。`styles` 不決定是否命中，只讓同組內命中較多關鍵字與口味的菜排前面。指名的菜**不要求有庫存食材**（例：豆腐過期了，想吃豆腐仍會列出豆腐料理並標「還缺」）。`max_minutes`：超過上限的排除；沒標時間的算符合（食譜庫只有約 1/3 標了時間），同組內排在有標時間的後面，note 後面加「；部分食譜未標示時間」。`avoid` 只看菜名、標籤、食材，只會縮小範圍；過敏、忌口照常由程式檢查，不會放寬。命中的菜照四組排序與 Qwen 排序（同今日推薦），note「從你的食譜庫找到 N 道」。
3. 命中少於 `count` 且有 `keywords_en` 時，依英文菜名查 TheMealDB（`search.php?s=`，網址編碼），補上的菜照樣翻譯，note「食譜庫不夠，另從外部食譜補 N 道」。
4. **有任何飲食限制時不查外部**（主管決定 1A）：適用成員只要有任何過敏、忌口或不喜歡就不查，note「家中有過敏／忌口設定，為了安全沒有搜尋外部食譜」。原因同「TheMealDB 來源」：限制是自由輸入，中文詞比不到英文食材名稱。
5. 開了 `WEB_RECIPES_ENABLED`，且道數仍不夠或沒有一道符合全部關鍵字與口味時，上網找（見 `docs/features/archive/recommendation/today-recommendation.md`），照樣檢查忌口、廚具與菜系；比食譜庫更符合描述的排最前面。note「食譜庫不夠，另由 AI 上網找到 N 道（已檢查忌口、廚具與菜系）」，有新收錄時加「；已把上網找到的 N 道存進食譜庫」。
6. 食譜庫和外部都沒有 → 一般推薦（今日推薦的流程），note「找不到符合「…」的食譜，以下是一般推薦」；若同時被第 4 點擋下，兩句以「；」相接。

**安全與隱私**：描述只送設定的 LLM（先 Gemini、失敗再本機 Qwen；上網搜尋只送關鍵字、口味與食材名稱；不含使用者 ID、姓名），不寫進 log，也不存進 `recipe_recommendations.request_json`。比對在 Python 中進行，沒有組字串的 SQL。理由仍由程式產生（見「LLM 重排」）。有 LLM 時 `prompt_version` 記 `chat-v3`，依規則時記 `catalog-v1`。

## 食材同義詞（不改任何欄位，只改比對方式）

唯一一份表：`backend/food_knowledge/domain/synonyms.py` 的 `SYNONYMS`（標準名 ← 別名）。名稱先做 NFKC＋casefold，再以「整個名稱」對照，不做部分字串比對。

| 用途 | 行為 |
|------|------|
| 推薦（AI 與資料庫） | 庫存和食譜食材的標準名相同就算有，**雙向**：庫存「絞肉」可以滿足食譜「豬肉」，庫存「豬肉」也可以滿足食譜「絞肉」。同一組有多筆庫存時，取最早到期的一筆。`ingredients[].name` 顯示庫存的名稱 |
| 完成料理 | 庫存食材的標準名和食譜食材相同即可扣（例如用「鮮奶」完成「牛奶」的食譜） |
| 過敏 | 限制詞與食材／標題／步驟都先展開同義詞整組和衍生品別名，再做包含比對（從嚴，整類都擋）。catalog 的「過敏原:X」標籤也一樣。不同的肉不互擋（見「不喜歡與忌口的範圍」最後一段） |
| 忌口／不喜歡 | 只擋那樣食材本身、同義詞與它自己的品種（見下方「不喜歡與忌口的範圍」） |

### 可以代替的食材（不是同一種，主管 2026-12 核可）

`backend/food_knowledge/domain/synonyms.py` 的 `SUBSTITUTES`：**鮪魚罐頭 ↔ 鮪魚**、**甜椒 ↔ 青椒**（以同義詞組比對，所以紅甜椒也算甜椒）。珠蔥則是青蔥的一般同義詞。芹菜／西洋芹、檸檬／檸檬汁維持不同。

- **推薦（AI、資料庫、對話）**：食譜要的食材庫存裡沒有同一種、但有可以代替的，就算有：`available: true`、`ingredient_id` 是庫存那一批（完成料理扣得到），分組與排序同一般命中。`ingredients[].name` **保留食譜寫的名稱**（鮪魚），步驟才讀得通。同一種的有庫存時優先用同一種。
- **告訴使用者**（不改任何欄位）：`warnings` 加「可用鮪魚罐頭代替鮪魚，份量與味道請自行調整。」（存資料庫，詳細頁也看得到）；`reason` 加「鮪魚用鮪魚罐頭代替」。
- **完成料理**：庫存的鮪魚罐頭可以完成「鮪魚」的食譜，反之亦然。
- **對話**：「我想煮鮪魚」、庫存只有鮪魚罐頭時，鮪魚罐頭是這次的主食材，`note` 為「以你說的鮪魚罐頭（代替鮪魚）為主」。「不要鮪魚」時也不會拿鮪魚罐頭代替。
- **只看直接配對，不連鎖**（A↔B、B↔C 不代表 A 可以代替 C）。
- **過敏／忌口兩邊都擋**：對鮪魚（或鮪魚罐頭）的限制，兩種名稱的菜都擋；對青椒的限制也擋甜椒，所以不會拿被擋的食材去代替。不喜歡／忌口也一樣（鮪魚罐頭吃起來就是鮪魚）。

## 少油少鹽（`low_oil_low_salt`）在食譜資料庫模式生效

- 勾選 `low_oil_low_salt: true` 時（資料庫與 TheMealDB 食譜都適用）只保留判定為少油少鹽的食譜；篩完沒有符合的就回空陣列（200）。回應欄位不變。
- 判定在讀取時計算，不改資料庫：`backend/food_knowledge/domain/health.py` 的 `assess()`。這是經驗規則，不是醫學或營養標準。
  - 每人份油 ≤ 10 毫升、鹽（含醬料換算）≤ 2 克，而且沒有油炸或大量用油的步驟（catalog 標籤「料理方式:炸」，或步驟提到「炸」，「炸醬」除外）。
  - 份量寫「適量」時，估整道菜的油 1 大匙、鹽半茶匙（約 3 克；家常菜通常少於 1 茶匙）、醬料 1 大匙。
  - 醬油類以約 15% 鹽換算，甜辣醬類約 5%；奶油、鮮奶油、奶油乳酪依約略脂肪比例換算成油。

## 花生／芝麻過敏與食用油（推薦的 `warnings`）

- 芝麻過敏：香油、麻油、黑麻油、芝麻油都直接排除（它們本身就是芝麻製品）。
- 花生或芝麻過敏，但食譜只寫一般食用油（食用油、油、沙拉油、植物油、調和油、蔬菜油）時，不排除食譜，`warnings` 加一句：`家庭成員有花生過敏：請確認食用油不是花生油。`（芝麻、或兩者都有時依此類推：`家庭成員有花生、芝麻過敏：請確認食用油不是花生油／芝麻油。`）。AI 與資料庫推薦都會加。

## 依人數換算食譜份量（POST /recipes/recommendations、POST /recipes/chat、GET /recipes/{id}、GET /recipes/history）

- `servings`：本次請求的人數（原本就是）；新增 `base_servings`：食譜資料庫那筆的原始份量。外部（TheMealDB）食譜沒有可信份量，`base_servings` 為 `null`、數量不換算。
- 食材 `quantity` = 原始數量 × `servings` / `base_servings`，再依單位取整：
  - 克、公克、毫升、g、ml：≥10 取到 5 的倍數，否則取整數（至少 1）。
  - 顆、個、根、條、片、塊、瓣、朵、粒、隻、支、盒、包、碗、杯、份，以及大匙、小匙、湯匙、茶匙、匙：取到 0.5（至少 0.5）。
  - 其他單位：取到小數 1 位。
  - 例：原 2 人份、請求 4 人份：3 顆蛋 → 6 顆、150 克 → 300 克、1 塊豆腐 → 2 塊；請求 3 人份：3 顆 → 4.5 顆、1 塊 → 1.5 塊。
- 單位為「適量」時不換算，且回應的 `quantity` 為 `null`（資料庫仍保存原始數字）。畫面只顯示「適量」。
- 換算在存檔前完成，所以推薦結果、GET /recipes/{id} 與料理日記的數量一致。
- 加入採買清單（POST /shopping/from-recipe）時 `quantity` 仍必須是大於 0 的數字（不可送 null）；遇到「適量」請由使用者輸入，預設 1。

## W2 M4：今日推薦第二週（細節與決定見 `docs/features/archive/recommendation/today-recommendation.md`）

`POST /recipes/recommendations` 與 `POST /recipes/chat` 的請求：

| 欄位 | 變更 |
|------|------|
| `count` | 1～10（原 1～8）；超過回 400 `VALIDATION_ERROR` |
| `apply_preferences` | **新增**，boolean，預設 false。true 時喜歡的菜系與 4～5 星的菜排前面，1～2 星的菜不出現；忌口與過敏永遠優先 |

回應每道菜（只在 POST 回應，不存進資料庫）：

| 欄位 | 說明 |
|------|------|
| `cuisine` | 菜系（固定 6 項之一）；TheMealDB 食譜可能為 null |
| `preferences` | `off` 沒開、`applied` 已套用、`no_data` 有開但還沒有評分或喜歡的菜系 |
| `source` | 多一種值 `web_search`：AI 上網找到的食譜，`source_url` 是原網頁 |

- **換一批**：選填 `exclude_titles`（string[]，最多 200 個菜名，超過回 400），帶上這幾輪看過的菜。先給沒看過的；沒看過的不夠時才用看過的補，排最後並在 `reason` 註明「沒看過的不夠了，這道剛才推薦過」。只用來挑菜，不存進 `request_json`。外部英文食譜每次翻譯的菜名可能不同，不保證不重複。
- **對話說明忌口**：符合描述的菜全被忌口或過敏擋下時，`note` 為「符合「蝦」的 N 道都含有家人的忌口或過敏（甲殼類），為了安全沒有列出；以下是一般推薦」；只有其中一個關鍵字被擋、或因此不夠道數時，在 `note` 後面說明。只說道數與忌口名稱，不列出被擋的菜。
- **AI 不能用時的對話**：認得單字食材（雞、魚、蝦、蛋…）與菜的形式（湯、粥、麵、飯、羹）；形式和食材一起說時（番茄湯）兩個都要符合。食譜庫完全沒有的說法（麵、清淡）會在 `note` 說明沒有套用。「湯」不再把「鍋具:湯鍋」標籤和高湯算進去（AI 開著時也一樣）。
- **湊滿道數**：允許缺料時，用得到庫存的菜不到 `count` 道，就補「沒有庫存食材」的菜，排在最後並在 `reason` 註明。
- **同組內做法分散**：同一組裡菜名開頭或結尾相同的菜，每 2 道後往後排，避免一次出現一整排「照燒○○」。
- **問設定**：對話問「我現在勾了什麼」時回 `recipes: []`，`note` 由程式列出目前的開關、道數、人數、食材與廚具（不靠模型記憶，所以不會答錯）。

## M5：會員星等與偏好記憶（2026-12-22）

- `PUT /api/v1/recipes/{id}/rating`：評價會員自己的推薦/日記快照。
- `PUT /api/v1/recipe-catalog/{id}/rating`：從共用食譜資料庫直接評價；首次建立會員料理快照。
- `PUT /api/v1/meal-plans/{id}/days/{day}/rating`：評價會員已保存的一週預算計畫第 1～7 天。
- 上述三端點 body 為 `{"stars":5}`（嚴格整數 1～5，不接受 0、字串或小數）；回傳 `data: {"preference_key":"…","rating":5,"recipe_id":123}`。同會員同來源食譜 upsert，不建立重複評價、不扣庫存；會員間隔離。
- `GET /api/v1/recipe-catalog` 新增 `offset`（0 起）、`q`（菜名搜尋）選填參數，回應增加 `preference_key` 與 `rating`（尚未評價為 null）。
- `POST /api/v1/recipes/recommendations`、`GET /api/v1/recipes/{id}`、`GET /api/v1/recipes/history` 回應新增 `preference_key`、`rating`；history 追加已評價料理，並以 `cooked` 區分是否曾完成。
- `POST /api/v1/meal-plans`、`GET /api/v1/meal-plans/{id}` 回應 days 新增目前會員的 `preference_key`、`rating`；原預算與報價快照不受評價修改影響。新計畫會使用最新偏好。
- `POST /api/v1/meal-plans/preference-preview`：body 為 `{"people":2}`（1～12），回應 data 為七天目錄食譜陣列（day,title,tool,catalog_id,ingredients,steps,preference_key,rating）。採用全部家庭限制、已擁有廚具、評價偏好；不估價、不保存週計畫、不修改庫存。直接以 catalog_id 評價日菜色。
- 原始 60 項契約檔及 baseline SQL 不做覆寫；擴充由 Alembic 0008 與後端實作管理。

M4 的 apply_preferences 已接上 M5 評價資料：關閉時不影響推薦排序或排除，但仍顯示會員星等；開啟時將已評價 1–2 星的食譜排除，4–5 星優先，並參考相關食材與菜系。一週食譜保留原 M5 偏好規則。
## W2 照片入庫確認與人工核對
- POST /api/v1/ingredients/photo-intake：會員確認後最多 6 筆一次入庫、同一交易，資料初始 `review_pending=true`。保存方式可未知；未標示的效期不捏造。傳入包裝保存期限時沿用 M3 明確數值日數規則。
- GET /api/v1/ingredients、GET /api/v1/ingredients/{id}：新增 `review_pending`（布林）和 `shelf_life`（包裝保存期限原文，可空），既有欄位不變。
- PATCH /api/v1/ingredients/{id}：允許 `shelf_life`（可空）及 `review_pending:false`（人工核對完成）；原本的會員隔離與部分更新規則不變。
- POST /api/v1/ingredients：原本可提供 `shelf_life`，現在持久保存原文；手動新增仍不會標記未修改。

## 可用庫存全部算有；勾選或對話說的食材是這次的主食材（POST /recipes/recommendations、POST /recipes/chat）

### 可用庫存全部算有

- 可用庫存＝有剩、沒過期、有到期日的批次。有沒有勾都算有：食譜裡冰箱有的食材 `available` 一律是 `true`，只有真的沒有的才是 `false`、才列在 `missing_ingredients` 與 `reason` 的「還缺」。
- 先前的 `in_stock_unselected` 欄位與「冰箱有但這次沒勾」的說法已拿掉（POST 回應、`GET /recipes/{id}`、料理日記都沒有）。

### `ingredient_ids`＝這次的主食材

- 有勾（或對話裡說到，見下）時：勾選的食材是這次的主食材（同一種食材的其他批次與同義詞也算）。
- **排序**（`finish()` 的組別鍵，LLM 不能改變）：
  1. 用到任一種主食材的菜，全部排在沒用到的前面。齊全的菜也不能超過用到主食材的菜：只勾豆腐時，皮蛋豆腐（皮蛋沒勾也算有）第一，缺花椒的麻婆豆腐其次，沒有豆腐的菜都在後面。
  2. 用到主食材的菜之間，照原本的四組（食材齊全→缺廚具→缺主要食材…）與組內排序（蔥薑蒜、即期食材等）。
  3. 同一組裡，用到越多種主食材的越前面：勾豆腐＋雞蛋時，豆腐蒸蛋排在皮蛋豆腐前面；但齊全只用一種的，仍排在缺料但用兩種的前面。
- **補足**：用到主食材的菜不到 `count` 道時，其他菜補在最後，`reason` 說明「用到豆腐的只有 2 道，其餘為其他推薦」（一道都沒有時說「沒有用到豆腐的菜，這是其他推薦」）；夠的話不補。
- 沒勾也沒說（不帶或 `[]`）＝全部庫存，照原本的四組排序，不加說明。

### POST /api/v1/recipes/chat：說到的庫存是這次的主食材

- 對話**不改表單**：`data.applied` 只有 `servings`、`count`（說了「5個人」「7道」才有），不回 `ingredient_ids`。
- **最新一則** `message` 說到的可用庫存（規則見下）就是這次的主食材，取代表單的勾選；`note` 後面加「；以你說的鮭魚為主」（由程式組成；代替的寫「鮪魚罐頭（代替鮪魚）」）。
- 這則訊息沒說到任何庫存時，沿用表單的 `ingredient_ids` 當主食材（不加這句）；表單也沒勾＝全部庫存。
- 主食材的菜被家人的忌口／過敏擋掉（只在對話；推薦不變）。`note` 只說「家人」，不說是哪位成員：
  - 全部被擋：`note` 一開頭就說「用到板豆腐的菜都因為家人不喜歡豆腐（忌口／過敏設定）沒有列出，以下是其他推薦」，不再說「以你說的…為主」。過敏寫「對豆腐過敏」，忌口寫「忌口豆腐」。
  - 部分被擋，而且用到主食材的菜不到 `count` 道：原本「另有 N 道因為家人的忌口或過敏（…）沒有列出」改成「用到板豆腐的另有 N 道因為家人不喜歡香菇（忌口／過敏設定）沒有列出」。
  - 沒勾「排除忌口」時，不喜歡與忌口不會擋菜，也就不會說明。
  - 只列出擋掉這些菜**需要**的限制（最少幾項就能說明每一道，照設定的先後）：家人對花生過敏、忌口牛肉、不喜歡豆腐，有的豆腐菜也含花生或牛肉，但「不喜歡豆腐」已經擋掉全部，就只說它。較早的「另有 N 道因為家人的忌口或過敏（…）」也照這個規則。
- 規則（`backend/recipes/application/chat.py` 的 `asked_stock`）：
  - 只看最新一則 `message`，不看 `history`（話題會換）；AI 解析出的 `keywords_zh` 只有在這則訊息裡說到時才用。AI 停用（關鍵字比對）時一樣有效。
  - 否定的（「不要豬肉」「不想吃鮭魚」「不要鮭魚跟蝦仁」）、說過去的子句（「昨天吃了鮭魚」）、AI 解析的 `avoid` 都不算。
  - 同義詞雙向（`synonyms`）：想煮豬肉 → 豬絞肉、蔥 → 青蔥、蛋 → 雞蛋、三文魚 → 鮭魚；兩個字以上的食材名稱也算它的品種（番茄 → 牛番茄、小番茄；白菜 → 大白菜）。只有使用者自己說出大類名稱時才展開：說「牛番茄」只算牛番茄（即使 AI 把它解析成「番茄」），說「小番茄」只算小番茄。長的名稱先認：「雞肉絲」不會被認成豬肉的「肉絲」，「番茄醬」不算番茄，「洋蔥」不算青蔥，「蝦米」不算蝦仁。
  - 單獨的「肉」「菜」「魚」「雞」與「海鮮」「蔬菜」這類大類不算，免得半個冰箱都變成主食材。
  - 常備調味料要說出完整名稱、而且兩個字以上才算（「想用醬油」算；「糖醋排骨」「鹽酥雞」的糖、鹽不算，所以單字的「鹽」「糖」永遠不算）。蛋不算調味料。


## 不喜歡與忌口的範圍（`dislikes`、`avoid_foods`；過敏不變）

主管 2026-12-24 決定：過敏照舊整類擋（寧可多擋：過敏雞蛋擋皮蛋、鹹蛋；過敏皮蛋也擋食材寫雞蛋或蛋的菜）。不喜歡與忌口只擋：

- 寫的那樣食材、它的同義詞（`synonyms`）、可以代替的（不喜歡鮪魚也擋鮪魚罐頭），以及名稱含它的品種：不喜歡豆腐擋板豆腐、嫩豆腐、凍豆腐；不喜歡番茄擋牛番茄、小番茄、番茄醬。
- 它的品種與用它做的東西（補充品項）：豬肉擋排骨、培根、香腸；牛奶擋起司；蝦（蝦仁）擋蝦米；牛肉擋牛絞肉。
- **不擋**同一大類的其他食材：不喜歡皮蛋不擋雞蛋，不喜歡雞蛋不擋皮蛋、鹹蛋、鴨蛋、鵪鶉蛋；不喜歡牛番茄不擋小番茄、番茄醬；不喜歡板豆腐以外的品種（嫩豆腐）不擋板豆腐。寫「蛋」＝所有蛋。
- **不擋**原料與同原料的別的東西：不喜歡豆腐不擋豆漿、黃豆、豆干；不喜歡起司不擋牛奶；不喜歡辣椒醬不擋辣椒。
- 以前的包含比對是雙向的，「肉絲」「絞肉」這類詞讓不同的肉互擋（不喜歡牛肉會擋掉豬絞肉、豬肉絲的菜）；新範圍不會。
- 說明（`note` 的「因為家人不喜歡…」、`needed_restrictions`）用同一套比對，所以也照新範圍。花生／芝麻油的提醒只看過敏，不變。
- 實作：`backend/recipes/domain/rules.py` 的 `disliked()`（要擋的詞與要先遮掉的別種食材）與 `conflict()`；週菜單、採買推薦也用 `conflict()`，一樣適用。
- **過敏的肉（2026-12-24 核可）**：過敏某一種肉（豬肉、雞肉、牛肉、羊肉、鴨肉、鵝肉）時，照舊擋整組、品種與加工品（過敏豬肉擋排骨、培根、香腸、豬油；過敏牛肉擋牛絞肉、牛肉片、牛腱），但不再因為豬肉同義詞裡的「肉絲」「里肌肉」這類詞擋到別種肉：過敏牛肉不擋豬絞肉、豬肉片；過敏豬肉不擋雞腿、牛肉片、雞里肌肉。明確是別種肉的食材不比對，句子裡別種肉的名稱先遮掉。看不出是哪種肉的（「絞肉」「肉絲」「瘦肉片」）照舊擋；過敏只寫「絞肉」時全部照擋。蛋、蝦、大豆、乳品等其他過敏原不變，花生／芝麻油的提醒也不變。實作：`backend/recipes/domain/rules.py` 的 `animal()`、`_allergen_texts()`。

## 一週菜單草稿端點（補登記）

這 5 支端點早已存在，原先沒有 `operationId`，也沒有登記在這裡；現在補上，行為不變。草稿不寫入資料庫，回傳 `snapshot`（30 分鐘有效）與 HMAC 簽章 `signature`，只有確認才會保存。

- `POST /api/v1/meal-plans/draft`（`post_meal_plans_draft`）：依預算、人數、廚具、忌口與庫存排出一週草稿。
- `POST /api/v1/meal-plans/swap`（`post_meal_plans_swap`）：換掉草稿中的某一天，回傳新的 snapshot 與簽章。
- `POST /api/v1/meal-plans/confirm`（`post_meal_plans_confirm`）：驗證簽章並保存；相同草稿重送回原結果（冪等）。
- `GET /api/v1/meal-plans/week/{start}`（`get_meal_plans_week_start`）：取得指定週一開始的已保存計畫。
- `GET /api/v1/meal-plans`（`get_meal_plans`）：列出會員已保存的計畫。
