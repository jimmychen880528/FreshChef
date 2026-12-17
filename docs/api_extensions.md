# API 擴充說明（V1.3.5 之後，可向下相容）

原始契約 `docs/FreshChef_API_V1.3.5.yaml` 保持不變（SHA256 由 `scripts/check_structure.py` 鎖定）。以下為新增的選填欄位；不帶這些欄位的舊用戶端行為不變。

## 擴充端點（不列入原 60 項）

與 Batch 14 的營運端點一樣，以下端點不在原 YAML 的 60 項中，由 `scripts/check_structure.py` 的 `EXTENSION_ROUTES` 登記；新增擴充端點時，請同時更新該清單與本文件。

### GET /api/v1/recipe-catalog

- 會員登入後讀取共用的匯入食譜（`recipe_catalog`，不綁定會員），供食譜資料庫頁與 AI 未設定時的推薦使用。
- 查詢參數：`cuisine`（選填，依料理分類篩選）、`limit`（選填，1～200，預設 100），依 `id` 排序。
- 回應：`data` 為陣列，每筆含 `id`、`title`、`cuisine_tag`、`tags`、`ingredients`、`steps`、`source_text`、`required_kitchenware`、`servings`、`minutes`、`difficulty`、`source`、`source_url`、`source_license`。

### GET /api/v1/ingredients/waste-summary

- 會員登入後，統計最近 `days` 天內「過期後才標示用完或刪除」的食材（畫面稱為「可能浪費」，因為過期後才標示用完不一定真的丟掉）。
- 查詢參數：`days`（選填，7～365，預設 30）；超出範圍回 400 `VALIDATION_ERROR`。
- 期間：含今天往前共 `days` 個台灣日期（`days=30` 為今天與前 29 天）。
- 判斷方式：已用完的食材以 `ingredient_usage_logs` 最後一筆變成 `depleted` 的台灣日期為結束日（之後才刪除紀錄也以用完日為準）；沒有用完紀錄而被刪除的食材，以 `deleted_at` 的台灣日期為結束日。結束日晚於 `expiry_date` 才算可能浪費；到期當天用完不算。沒有效期的食材不列入。
- 只讀取本人的資料，不寫入任何資料。
- 回應：

```json
{"success": true, "data": {"days": 30, "total_ended": 12, "wasted": 3, "waste_rate": 0.25,
  "still_expired": 1, "top_wasted": [{"name": "牛奶", "count": 2}, {"name": "豆腐", "count": 1}]}}
```

| 欄位 | 說明 |
|---|---|
| `total_ended` | 期間內用完或刪除的食材數 |
| `wasted` | 其中過期後才結束的數量 |
| `waste_rate` | `wasted / total_ended`，四捨五入到小數 3 位；沒有資料時為 0 |
| `still_expired` | 目前仍標示有剩餘、但已過期的數量（不限期間） |
| `top_wasted` | 可能浪費次數最多的品名，最多 5 筆 |

以下各節為原 60 項端點的**選填欄位**擴充（路由與 operationId 不變），登記於 `FIELD_EXTENSIONS`。

## POST /api/v1/ingredients/estimate-expiry（API-020）

### 請求：新增選填 `category_ids`

| 欄位 | 型別 | 必填 | 說明 |
|------|------|------|------|
| `category_ids` | integer[] | 否 | 食材已選的分類 ID。每個值 1 ≤ id < 2^63，最多 50 個，伺服器會去重並排序。不帶、`null`、`[]` 都可以 |

其餘欄位（`name`、`storage`、`purchase_date`、`opened_date`）與原契約相同。

### 查找順序

1. `name` 與規則品名完整比對（NFKC 正規化＋casefold，不做模糊比對）
2. `name` 對應到 `food_catalog` 品項時，用該品項的分類比對分類規則
3. 請求的 `category_ids` 比對分類規則
4. 都查不到：回傳 `estimated_date: null`

同一層有多條規則時取最短天數（days_min）。有 `opened_date` 時只使用「開封後」規則，並從開封日起算；沒有對應的開封規則就往下一層找，不會用未開封規則代替。不使用 AI 估算。

### 回應：新增選填 `tip`

查到規則時：

```json
{
  "success": true,
  "data": {
    "estimated_date": "2026-12-05",
    "basis": "來源：<來源名稱>",
    "tip": "<保存建議（自行改寫，非來源原文）>",
    "warning": "僅供參考，不代表食用安全"
  }
}
```

查不到規則時，與原契約完全相同，**不含 `tip`**：

```json
{
  "success": true,
  "data": {
    "estimated_date": null,
    "basis": "尚無可核驗的保存期限規則，請依產品標示或人工確認",
    "warning": "僅供參考，不代表食用安全"
  }
}
```

用戶端應把 `tip` 視為可能不存在的欄位。規則資料與來源說明見 `docs/shelf_life/SOURCES.md`。

## 到期提醒附保鮮建議：新增選填回應欄位 `tip`

適用端點（只有回應多一個欄位，請求與其他欄位不變；通知的 `message` 文字不變）：

| 端點 | 加在哪裡 |
|------|---------|
| GET /api/v1/notifications | 每一筆通知 |
| PATCH /api/v1/notifications/{id} | 回應的那一筆通知（與 GET 同一個序列化，形狀相同） |
| GET /api/v1/ingredients/expiring | 每一筆食材 |
| GET /api/v1/dashboard | `expiring_items` 的每一筆食材 |

| 欄位 | 型別 | 說明 |
|------|------|------|
| `tip` | string \| null | 該食材的保鮮建議（自行改寫的文字）；查不到規則時為 `null`。上述端點的每一筆**一定有**這個欄位 |

查找方式與 estimate-expiry 相同，差別如下：
- 品名 → 食材的目錄品項（`catalog_id`）所屬分類 → 食材本身的 `category_ids`。
- 依食材的 `storage` 比對；`storage` 為 null 時 `tip` 為 null。
- `opened_date` 有值即視為已開封，優先用開封規則；沒有開封規則時，退回未開封規則的 tip（tip 只是建議，不是日期）。

範例（GET /ingredients/expiring 的一筆）：

```json
{"id": 12, "name": "盒裝豆腐", "storage": "refrigerated", "status": "expiring", "...": "其他欄位不變", "tip": "只適用盒裝豆腐，請以包裝標示為優先；散裝豆腐不適用。"}
```

範例（GET /notifications 的一筆）：

```json
{"id": 5, "ingredient_id": 12, "type": "expiring", "message": "盒裝豆腐 即將到期（效期 2026-12-15）", "read": false, "created_at": "2026-12-14T02:00:00Z", "tip": "只適用盒裝豆腐，請以包裝標示為優先；散裝豆腐不適用。"}
```

查不到規則時為 `"tip": null`。

注意：GET /ingredients、GET /ingredients/{id} 等其他端點**沒有** `tip`。

## POST /api/v1/recipes/recommendations：AI 未設定時改由食譜資料庫推薦

- AI 停用（`AI_ENABLED` 不是 `1`）或缺少設定時，不再回 503，而是從 `recipe_catalog` 產生推薦。回應格式與 AI 推薦完全相同（與 GET /recipes/{id} 一致），仍可接著完成料理、寫入日記。
- 今日推薦已不使用 `AI_*`（那組設定只給食材辨識）；改為「程式先挑候選、地端 LLM 再排」，見下方「LLM 重排」。LLM 沒設定或失敗時一律用程式排序，不回 503。
- 規則沿用 AI 路徑：過敏／忌口、`allow_missing`、`difficulty`、`prioritize_expiring`、`count`，以及下一節的排序與廚具規則。另外，catalog 標記的「過敏原:X」也會比對過敏，且至少一項食材要和庫存（NFKC＋casefold）相符才會列入。`low_oil_low_salt` 在資料庫推薦中不影響結果。
- 資料庫推薦的 `warnings` 會多一句「此食譜來自食譜資料庫（非 AI 生成），份量與時間請依實際情況調整。」；catalog 沒有烹調時間時，回應不含 `minutes`（與原本 minutes 為 null 時相同）。

## 推薦排序、缺料與缺廚具（POST /recipes/recommendations、GET /recipes/{id}、GET /recipes/history）

### 常備調味料

後端只有一份清單（`backend/recipe_rules.py` 的 `STAPLES`）：水、冷開水、清水、鹽、食鹽、醬油、生抽、老抽、食用油、油、沙拉油、橄欖油、香油、麻油、白醋、醋、米酒、料酒、砂糖、白糖、糖、胡椒粉、黑胡椒、白胡椒、黑胡椒粉、白胡椒粉（NFKC＋casefold 比對）。常備調味料視為家中都有：`available` 一律為 true，不算缺料，也不計入已有食材比例。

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

「食材齊全」＝除常備調味料外的食材都有庫存。組內依序比較：非調味料的已有食材比例（高→低）→ 勾選 `prioritize_expiring` 時的即期食材數（3 天內到期）→ 非調味料的已有食材數 → 難度（easy→hard）；同分時維持原順序。最後取前 `count` 筆。有 LLM 重排時，LLM 只影響**組內**順序（以及最後一個放不滿的組要挑哪幾道），不能把較好組別的菜剔除（見「LLM 重排」）。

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

流程：程式先從 `recipe_catalog`（加上啟用時的 TheMealDB）篩出候選 → 依上一節四組排序，取前 12 道 → 交給地端 LLM（Ollama，例如 Qwen）依偏好排出最多 `count` 道的順序 → 等待結束後重新讀取庫存、限制與廚具，再檢查一次才存檔。

- **設定（`.env`）**：`OLLAMA_BASE_URL`（例：`http://127.0.0.1:11434`，只接受 http/https、不可含帳密）、`OLLAMA_MODEL`（例：`qwen2.5:7b`）、`OLLAMA_TIMEOUT_SECONDS`（1～120，預設 20）。前兩項任一留空＝不用 LLM。
- **第一次較慢（冷啟動）**：第一次呼叫要先把模型載入，可能超過 1 分鐘，超過逾時就會退回規則推薦。可以先執行 `ollama run qwen2.5:7b` 預熱；後端每次呼叫都帶 `keep_alive: "30m"`，30 分鐘內模型會保持載入。
- **安全**：過敏、忌口、難度、廚具都由程式在產生候選時檢查，LLM 看不到被排除的菜。送給 LLM 的只有候選菜名、食材名、剩餘天數與偏好，不含人名或帳號。LLM 只能回候選編號：不存在或重複的編號會被略過、挑太多只取前 `count` 道，保留其餘有效的；一個有效的都不剩、或多出欄位，整份回答才作廢，並在後端 log 記一行 `LLM 退回規則推薦：<錯誤類別> <訊息>`（不含候選或使用者資料）。LLM 挑的少於 `count` 道也接受。
- **退回行為**：沒設定 LLM、連不上、逾時或回答不合格時，直接用程式的四組排序取前 `count` 道，理由同下方「推薦理由」。此時 `recipe_recommendations.model` 記 `recipe-catalog`、`prompt_version` 記 `catalog-v1`；有用 LLM 時記 `ollama:<模型>`、`rerank-v2`（v2 起不請 LLM 寫理由）。
- **排序與入選**：LLM 只提供偏好順序，不決定誰入選。全部候選依（四組組別, LLM 名次（沒挑到＝排在挑到的後面）, 規則名次）排序後取前 `count` 道，所以較好組別的菜一定在前面（例：唯一食材齊全的菜即使 LLM 沒挑，也排第 1）。等待期間庫存變動導致組別改變，存檔前會再依四組排一次。
- **推薦理由**：一律由程式用真實資料產生，LLM 只排序；LLM 回答裡若帶理由（可能寫錯日期或用簡體字）會被忽略，不會給使用者看。格式以「；」分段：3 天內到期的庫存（最早的 2 樣，「今天／明天／N 天後到期」）、缺料數量與前 3 樣（或「食材齊全」）、缺廚具提醒。例：「用掉今天到期的板豆腐；還缺 1 樣：青蔥」「用掉 2 天後到期的雞蛋；食材齊全；需要：炒鍋（你目前沒有）」。理由在存檔前依最新庫存重新產生。
- **翻譯**：外部（英文）食譜被挑中時，請同一個 LLM 翻譯菜名與步驟；步驟數不同或失敗就保留英文，並在 `warnings` 加「翻譯暫時無法使用，以下為英文原文。」食材名稱不交給 LLM 翻譯。

### 回應：新增選填欄位（只在 POST /recipes/recommendations 的回應中）

| 欄位 | 型別 | 說明 |
|------|------|------|
| `reason` | string | 推薦理由（程式依庫存效期、缺料與廚具產生，見上方） |
| `source` | string | 食譜來源：`recipe-catalog`（食譜資料庫）或 `themealdb` |
| `source_url` | string \| null | 外部食譜的原始網址；資料庫食譜為 null |
| `ranked_by` | string | `ai`：本機 LLM（Qwen）排序；`rule`：沒設定 LLM、或 LLM 失敗而改用規則排序。同一次回應每筆都相同，前端據此顯示橫幅 |

這四個欄位**不存進資料庫**，所以 GET /recipes/{id} 與 GET /recipes/history 不會有；其餘欄位兩者相同。

## TheMealDB 來源（POST /api/v1/recipes/recommendations）

- **設定（`.env`）**：`MEALDB_ENABLED=1` 才啟用（預設 0）；`MEALDB_API_KEY`（預設 `1`，只限開發與學習用途，正式上線請換付費金鑰）；`MEALDB_TIMEOUT_SECONDS`（1～15，預設 4）。
- 只送出庫存食材的英文名稱（依效期排序，最多 3 個），不送任何使用者資料。連線不走環境代理、不跟隨轉址，單次回應上限 2 MiB。
- 外部食譜轉成與 `recipe_catalog` 相同的格式，再走同一套檢查：過敏（英文食材另以關鍵字標成 11 類過敏原，類別也會擋到該類的品種）、忌口、難度、少油少鹽（英文 deep/shallow fry 視為油炸）、廚具（由步驟文字推測，只會是固定 8 項）。常見食材（肉類、培根、牛腩、海鮮、蔥蒜、香菜、乳製品、油脂、醬料等）以 `EN_TO_ZH` 對照成中文；對不到中文的英文食材保留英文，會算成缺料。英文名稱即使對不到中文，少油少鹽也會計入：油脂（oil、lard、ghee、dripping、suet、goose/duck/bacon/beef fat，比例 1；butter、margarine 比例 0.8，butter beans 不算）、鹽（salt，不含 salted；stock cube、bouillon 沒有可用份量時以 3 克估算）、醬料（soy/oyster/fish sauce，含鹽比例 0.15）。
- **有任何飲食限制時不查外部**：本次推薦適用的成員（`member_ids`；沒指定＝全部成員）只要有任何過敏（`allergens`）、忌口（`avoid_foods`）或不喜歡（`dislikes`），就完全不查 TheMealDB，只用 `recipe_catalog`（不論 `exclude_dislikes`）。原因：限制是自由輸入，中文詞比不到英文食材名稱（例：過敏「豬肉」擋不到 Bacon），英文關鍵字也只涵蓋 11 類過敏原。
- **退回行為**：逾時、連不上或格式不對時，外部結果視為空清單，只用資料庫推薦；不會因此失敗。
- 外部食譜的 `warnings` 會多一句「此食譜來自 TheMealDB（英文食譜，經翻譯），份量與步驟請自行確認。」，沒有烹調時間（`minutes` 為 null），難度依步驟數粗估。

## 對話推薦：POST /api/v1/recipes/chat（新增端點，operationId `post_recipes_chat`）

使用者用一句話描述想煮什麼（例：「想喝清淡的湯，15 分鐘內」），先找食譜庫，不夠再找 TheMealDB。回覆一律是食譜清單：Qwen 只把描述解析成關鍵字，不回自由文字。

**請求**：`POST /recipes/recommendations` 的全部欄位與規則，另加：

| 欄位 | 型別 | 說明 |
|------|------|------|
| `message` | string，必填 | 這次的描述，去頭尾空白後 1～200 字 |
| `history` | string[]，選填 | 先前的描述（只有使用者說的話），由舊到新，最多 5 則，每則 1～200 字 |

超過長度、空字串或多出欄位回 400 `VALIDATION_ERROR`（與其他端點相同，不是 422）。

**回應** `data`：

| 欄位 | 型別 | 說明 |
|------|------|------|
| `recipes` | array | 每筆與今日推薦相同（含已存檔的 `id`、`reason`、`source`、`source_url`、`ranked_by`），可直接走既有詳細與完成流程。食譜庫命中的菜，`reason` 後面會加「；符合：湯、蛋」 |
| `understood` | string | 程式用 Qwen 解析出的關鍵字組成，例：「湯、清淡、15 分鐘內、不要辣」；解析失敗時為空字串 |
| `note` | string | 下列其中之一（見流程） |
| `ranked_by` | `ai` \| `rule` | 同今日推薦 |

**流程**：
1. 本機 Qwen 把 `message`＋`history` 解析成 `{"keywords_zh":[≤5],"styles":[≤3],"keywords_en":[≤3],"max_minutes":整數或null,"avoid":[≤5]}`（`keywords_zh` 是菜名或食材，`styles` 是清淡、辣、快速這類口味或做法偏好）。合併 `history` 時以最新的 `message` 為準：換了新的菜或主要食材就丟掉舊的，條件衝突照最新的。以 Pydantic（`extra=forbid`）驗證；英文詞只能有字母、空白、連字號。提示詞版本 `chat-v1`。沒設定 LLM 或解析失敗 → 一般推薦（不再呼叫 LLM，依規則排序），note「AI 暫時無法使用，以下是一般推薦」。
2. 食譜庫比對：關鍵字（只展開 `synonyms` 同義詞，不用過敏用的衍生品別名，否則豆腐會展開成大豆）出現在菜名、標籤（不含「過敏原:X」）、食材或步驟就算命中；單字關鍵字（例「湯」）不比對步驟，避免「一湯匙」誤中。關鍵字之間是「任一命中」；完全找不到食譜的關鍵字當軟條件，不擋其他關鍵字。`styles` 不決定是否命中，只讓同組內命中較多關鍵字與口味的菜排前面。指名的菜**不要求有庫存食材**（例：豆腐過期了，想吃豆腐仍會列出豆腐料理並標「還缺」）。`max_minutes`：超過上限的排除；沒標時間的算符合（食譜庫只有約 1/3 標了時間），同組內排在有標時間的後面，note 後面加「；部分食譜未標示時間」。`avoid` 只看菜名、標籤、食材，只會縮小範圍；過敏、忌口照常由程式檢查，不會放寬。命中的菜照四組排序與 Qwen 排序（同今日推薦），note「從你的食譜庫找到 N 道」。
3. 命中少於 `count` 且有 `keywords_en` 時，依英文菜名查 TheMealDB（`search.php?s=`，網址編碼），補上的菜照樣翻譯，note「食譜庫不夠，另從外部食譜補 N 道」。
4. **有任何飲食限制時不查外部**（主管決定 1A）：適用成員只要有任何過敏、忌口或不喜歡就不查，note「家中有過敏／忌口設定，為了安全沒有搜尋外部食譜」。原因同「TheMealDB 來源」：限制是自由輸入，中文詞比不到英文食材名稱。
5. 食譜庫和外部都沒有 → 一般推薦（今日推薦的流程），note「找不到符合「…」的食譜，以下是一般推薦」；若同時被第 4 點擋下，兩句以「；」相接。

**安全與隱私**：描述只送本機 Qwen（不含使用者 ID、姓名），不寫進 log，也不存進 `recipe_recommendations.request_json`。比對在 Python 中進行，沒有組字串的 SQL。理由仍由程式產生（見「LLM 重排」）。有 LLM 時 `prompt_version` 記 `chat-v1`，依規則時記 `catalog-v1`。

## 食材同義詞（不改任何欄位，只改比對方式）

唯一一份表：`backend/synonyms.py` 的 `SYNONYMS`（標準名 ← 別名）。名稱先做 NFKC＋casefold，再以「整個名稱」對照，不做部分字串比對。

| 用途 | 行為 |
|------|------|
| 推薦（AI 與資料庫） | 庫存和食譜食材的標準名相同就算有，**雙向**：庫存「絞肉」可以滿足食譜「豬肉」，庫存「豬肉」也可以滿足食譜「絞肉」。同一組有多筆庫存時，取最早到期的一筆。`ingredients[].name` 顯示庫存的名稱 |
| 完成料理 | 庫存食材的標準名和食譜食材相同即可扣（例如用「鮮奶」完成「牛奶」的食譜） |
| 效期估算／保鮮 tip | 先用原名找規則，找不到再用標準名。規則名稱本身不展開，所以「盒裝豆腐」的規則不會套到「板豆腐」或「豆腐」 |
| 過敏／忌口 | 限制詞與食材／標題／步驟都先展開同義詞整組和衍生品別名，再做包含比對（從嚴）。catalog 的「過敏原:X」標籤也一樣 |

## 少油少鹽（`low_oil_low_salt`）在食譜資料庫模式生效

- 勾選 `low_oil_low_salt: true` 時（資料庫與 TheMealDB 食譜都適用）只保留判定為少油少鹽的食譜；篩完沒有符合的就回空陣列（200）。回應欄位不變。
- 判定在讀取時計算，不改資料庫：`backend/health_rules.py` 的 `assess()`。這是經驗規則，不是醫學或營養標準。
  - 每人份油 ≤ 10 毫升、鹽（含醬料換算）≤ 2 克，而且沒有油炸或大量用油的步驟（catalog 標籤「料理方式:炸」，或步驟提到「炸」，「炸醬」除外）。
  - 份量寫「適量」時，估整道菜的油 1 大匙、鹽半茶匙（約 3 克；家常菜通常少於 1 茶匙）、醬料 1 大匙。
  - 醬油類以約 15% 鹽換算，甜辣醬類約 5%；奶油、鮮奶油、奶油乳酪依約略脂肪比例換算成油。

## 花生／芝麻過敏與食用油（推薦的 `warnings`）

- 芝麻過敏：香油、麻油、黑麻油、芝麻油都直接排除（它們本身就是芝麻製品）。
- 花生或芝麻過敏，但食譜只寫一般食用油（食用油、油、沙拉油、植物油、調和油、蔬菜油）時，不排除食譜，`warnings` 加一句：`家庭成員有花生過敏：請確認食用油不是花生油。`（芝麻、或兩者都有時依此類推：`家庭成員有花生、芝麻過敏：請確認食用油不是花生油／芝麻油。`）。AI 與資料庫推薦都會加。

## 到期分級：GET /api/v1/ingredients、GET /api/v1/ingredients/{id} 等食材回應新增選填欄位

所有回傳食材物件的端點（包含 `GET /ingredients`、`GET /ingredients/{id}`、`GET /ingredients/expiring`、`GET /dashboard` 的 `expiring_items`、新增與修改食材）都多了三個欄位，原本的 `status` 不變：

| 欄位 | 型別 | 說明 |
|---|---|---|
| `expiry_level` | string | `expired`（已過期）、`today`（今天到期）、`soon`（1～3 天）、`week`（4～7 天）、`fresh`（8 天以上）、`unknown`（未填效期）、`depleted`（已用完） |
| `expiry_level_label` | string | 上面分級的中文文字，可直接顯示 |
| `days_left` | integer 或 null | 到期日減今天（台灣日期），已過期為負數；未填效期或已用完為 `null` |

分級固定以 3 天、7 天為界，與查詢參數 `days`（決定 `status` 是否為 `expiring`）無關。

## 食材數量與單位：新增選填欄位 `quantity`、`unit`（migration 0005）

| 端點 | 位置 |
|------|------|
| POST /api/v1/ingredients | 請求（選填）與回應 |
| PATCH /api/v1/ingredients/{id} | 請求（選填）與回應 |
| GET /api/v1/ingredients | 每一筆食材 |
| GET /api/v1/ingredients/{id} | 回應 |

- `quantity`：數字（JSON number，不是字串），大於 0、最多 100000、最多兩位小數；`unit`：1～16 字（前後空白會去掉）。未記錄時兩者皆為 `null`。
- 兩者必須同時給值或同時為 `null`（例：PATCH 只送 `quantity` 或 `{"quantity": 2, "unit": null}`）→ 400 `VALIDATION_ERROR`。PATCH 送 `{"quantity": null, "unit": null}` 會清除；不送則不變。
- 只記錄，不自動扣庫存；推薦也不比較數量。共用同一個序列化，所以 GET /ingredients/expiring、GET /dashboard 的食材與完成料理回應的 `updated_ingredients` 也會帶這兩個欄位。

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
