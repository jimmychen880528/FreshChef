# 03 資料流與時序

> 範圍：§5–§6

本篇說明資料怎麼在系統裡流動：食材的生命週期，以及四條主要使用情境的時序。端點本身的清單見 [api-map.md](../api-map.md)，跨模組資料流的補充見 [data-flow.md](../data-flow.md)。

上一份：[02 容器與元件](02-containers-and-components.md)　｜　[回索引](../system-design.md)　｜　下一份：[04 部署與資料模型](04-deployment-and-data-model.md)

---

## 5. 資料流：食材生命週期

這張圖回答：食材從拍照或手動輸入開始，會經過哪些步驟進出庫存、推薦與採買。

```mermaid
flowchart LR
  photo["拍照或收據"] -->|"POST /ingredients/recognize"| cand["候選清單<br/>不入庫, 只寫 ocr_records"]
  cand -->|"會員修正並確認<br/>POST /ingredients/photo-intake 最多 6 筆"| pending["ingredients<br/>remaining, review_pending=true"]
  manual["手動新增<br/>POST /ingredients"] --> stock["ingredients<br/>remaining"]
  pending -->|"會員複核 PATCH review_pending=false"| stock
  stock -->|"效期計算 today_tw"| status["衍生狀態<br/>fresh expiring expired unknown"]
  status -->|"GET /notifications 補寫"| notif["notifications"]
  status --> rec["今日推薦 / 對話<br/>優先即期食材"]
  status --> week["一週菜單<br/>label 效期批次扣抵"]
  rec -->|"POST /recipes/ID/complete"| used["depleted 或 remaining<br/>寫 ingredient_usage_logs"]
  stock -->|"POST /ingredients/ID/consume"| used
  rec -->|"缺料 POST /shopping/from-recipe"| list["shopping_items"]
  week -->|"POST /meal-plans/ID/shopping"| list
  used -->|"POST /shopping/repurchase"| list
  list -->|"live-prices 比價"| priced["選定賣場"]
  list -->|"勾選後 POST /shopping/restock"| restock["create_batch<br/>batch_source=shopping_restock"]
  restock --> stock
```

這張圖回答：一筆庫存批次允許哪些狀態轉換。

```mermaid
stateDiagram-v2
  [*] --> Candidate: recognize 回傳
  Candidate --> [*]: 會員放棄
  Candidate --> ReviewPending: photo-intake 確認
  [*] --> Remaining: 手動新增或 restock
  ReviewPending --> Remaining: PATCH review_pending false
  Remaining --> Depleted: consume 或 complete
  Depleted --> Remaining: 禁止，回 409 或 400
  Remaining --> SoftDeleted: DELETE 設 deleted_at
  ReviewPending --> SoftDeleted: DELETE 設 deleted_at
  Depleted --> SoftDeleted: DELETE 設 deleted_at
```

**表：食材生命週期的業務規則**

| 規則 | 實作 | 證據 |
|---|---|---|
| 辨識結果絕不自動入庫 | recognize 只寫 `OCRRecord`；入庫要另外呼叫 photo-intake | `backend/intake/interface/router.py`、`backend/inventory/interface/router.py` |
| photo-intake 每頁一個交易，任一筆失敗整頁回滾；每批 1 到 6 筆 | `with authorized(...)` 包住整個迴圈；`Field(min_length=1,max_length=6)` | `backend/inventory/interface/router.py`、`backend/inventory/interface/schemas.py` |
| 別名去重：同義詞指向已存在的 remaining 批次，而且沒有明確效期時，不建立第二筆 | `canonical()` 比對既有批次 | `backend/inventory/interface/router.py` |
| 效期來源：會員給 → `label`；系統估算 → `estimated`；都沒有 → `unknown` | `create_batch` 的分支 | `backend/inventory/interface/router.py` |
| 衍生狀態：depleted 優先，沒有效期為 unknown，過期為 expired，`<= days` 為 expiring（days 只接受 1、3、5） | `expiry_status`、`days_value` | `backend/inventory/domain/expiry.py`、`backend/kernel/deps.py` |
| 已用完不能改回有剩餘 | `transition()` | `backend/inventory/interface/router.py` |
| 狀態變更寫稽核表 `ingredient_usage_logs`（raw SQL，ORM 未映射） | `change_stock_status` | `backend/inventory/interface/router.py` |
| 完成料理冪等：同 `request_id` 不同內容回 409，相同回原結果；含過敏食材拒絕 | `complete()` | `backend/recipes/interface/router.py` |
| 一週菜單只扣抵 `expiry_source='label'` 的批次 | `fridge()` | `backend/meal_planning/application/stock.py` |
| 買完入庫：鎖定採買列、驗證已勾選且名稱未改，經 `create_batch` 入庫後刪除採買列 | `restock()` | `backend/shopping/actions.py` |

---

## 6. 時序圖

### 6.1 拍照辨識到確認入庫

這張圖回答：一張照片從上傳到入庫，每一層做了什麼、哪一步會呼叫外部服務。

```mermaid
sequenceDiagram
  autonumber
  actor U as 會員
  participant FE as 前端 recognition.ts 與 photo-intake.ts
  participant NG as nginx
  participant MW as ResponseSafety 與 Observability middleware
  participant RT as intake router recognize
  participant SEC as identity.authorized
  participant M2 as m2.team_recognition 與 m2_acl
  participant GM as Gemini generateContent
  participant PG as PostgreSQL

  U->>FE: 選圖並勾選同意外送
  FE->>NG: POST /api/v1/ingredients/recognize multipart file consent=1
  NG->>MW: body 上限 8 MiB
  MW->>RT: 已緩衝的請求
  RT->>RT: 檢查 multipart, 串流讀取上限 5 MiB 加 64 KiB, 單一 file
  RT->>SEC: run_in_threadpool process
  SEC->>PG: SELECT users FOR UPDATE 與 session 有效性
  SEC-->>RT: 通過後立即釋放交易
  RT->>M2: process_food 驗證影像
  RT->>SEC: within_quota，僅在有金鑰且已同意時才扣
  SEC->>PG: advisory lock, 累計 gemini_usage, 超過每會員 20 或全站 500 回 429 M2_QUOTA_EXCEEDED 且不送 Gemini
  M2->>M2: 未設定金鑰回 503, 未同意回 400, 比對位元組 SHA-256
  M2->>GM: infer 統一 prompt, ledger=None, timeout 90s, NoRedirect
  GM-->>M2: JSON 候選
  alt 429 或 401 或逾時
    M2-->>FE: 429 M2_QUOTA_EXCEEDED 或 503 M2_PROVIDER_AUTH 或 504 M2_TIMEOUT
  else 成功
    loop 每個候選
      M2->>PG: lookup_catalog 獨立交易查 food_catalog
    end
    M2->>RT: project_recognition 投影成 5 類並加上 purchase_date
    RT->>SEC: save_food_evidence
    SEC->>PG: FOR UPDATE 後 INSERT ocr_records
    RT-->>FE: 200 items 與 category_suggestions
  end
  U->>FE: 修正名稱 分類 效期 保存方式
  FE->>NG: POST /api/v1/ingredients/photo-intake items 1 到 6 筆
  NG->>RT: 代理
  RT->>SEC: authorized 單一交易
  SEC->>PG: FOR UPDATE users
  loop 每筆
    RT->>PG: create_batch 別名去重, 效期估算, INSERT ingredients review_pending=true, ingredient_categories
  end
  PG-->>RT: COMMIT, 任一筆失敗整批 ROLLBACK
  RT-->>FE: 201 建立的庫存列
```

證據：`backend/intake/interface/router.py`、`backend/intake/infrastructure/quota.py`、`backend/intake/infrastructure/m2_acl.py`、`backend/m2/gemini_e_core.py`、`backend/m2/team_recognition.py`、`backend/inventory/interface/router.py`。一次 recognize 最多對 `users` 下 3 次 `FOR UPDATE`（驗證、額度預留、存證；未設金鑰或未同意時沒有額度預留），加上每個候選 1 次主檔查詢交易。

### 6.2 一週菜單：草稿、換菜、確認

這張圖回答：週菜單的草稿、換菜與確認各自碰了哪些資料，為什麼草稿不寫 DB。

```mermaid
sequenceDiagram
  autonumber
  actor U as 會員
  participant FE as 前端 meal_plans.ts
  participant WK as weekly router
  participant SEC as identity.authorized
  participant PG as PostgreSQL
  participant PR as price_cache.live_prices
  participant VOL as m6_markets volume
  participant BG as 背景刷新執行緒
  participant PL as planner.build_plan
  participant LLM as FallbackLLMClient

  U->>FE: 選週一, 預算, 人數, 排除不喜歡, 套用偏好
  FE->>WK: POST /api/v1/meal-plans/draft
  WK->>SEC: authorized
  SEC->>PG: FOR UPDATE users
  WK->>PG: 廚具, 家庭限制, 評價偏好, 本週即期食材, label 效期庫存
  WK->>PR: price_inputs, M6_MARKET_CACHE 已設定
  PR->>VOL: 讀 153 個食材 JSON 與 amis.json, 24 小時內有效
  opt 有超過 1 小時的檔案且距上次刷新超過 600 秒
    PR->>BG: 啟動 daemon thread
    BG->>BG: live_markets.compare 逐項, 原子寫入 tmp 後 replace
  end
  PR-->>WK: offers, 空清單時回 503 PRICE_PENDING
  WK-->>SEC: 結束交易, 釋放鎖
  WK->>PL: build_plan 預算 人數 廚具 限制 報價 庫存 偏好
  alt BudgetShortfall
    PL-->>FE: 422 LOW_BUDGET 並告知可排天數
  else NoFeasiblePlan
    PL-->>FE: 422 NO_FEASIBLE_PLAN
  end
  PL-->>WK: total, 7 道, purchases
  WK->>LLM: chat_json 只送菜名, 即期食材, 偏好排序後菜名
  LLM-->>WK: order 為 0 到 6 的排列, 不合格或 LLMError 改用規則排程
  WK->>WK: 若重排改變庫存扣抵則 reprice, 超出預算則還原原順序
  WK->>WK: snapshot JSON expires=now+1800s, signature=HMAC-SHA256 JWT 金鑰 m6-draft 前綴
  WK-->>FE: 200 plan, mode, snapshot, signature, 不寫 DB
  U->>FE: 換掉第 N 天
  FE->>WK: POST /api/v1/meal-plans/swap snapshot signature day
  WK->>WK: compare_digest 簽章, 檢查 user_id 與 expires
  WK->>PG: 重新讀偏好 庫存 廚具 限制 報價
  WK->>PL: build_plan swap_day fixed skip previous
  WK-->>FE: 新 snapshot 與 signature
  U->>FE: 確認
  FE->>WK: POST /api/v1/meal-plans/confirm
  WK->>SEC: authorized, 鎖持有到 COMMIT
  WK->>PG: 依 draft_signature 查既有 plan
  alt 已存在
    WK-->>FE: 200 既有 id, 冪等
  else 新確認
    WK->>PG: 重新檢查低星與家庭限制, 有變更回 422 PLAN_CHANGED
    WK->>PG: INSERT weekly_meal_plans 與 7 筆 weekly_meal_plan_days
    WK->>PG: trim_plan_history 只保留 30 筆
    WK-->>FE: 201 id
  end
```

證據：`backend/meal_planning/interface/draft_router.py`、`backend/pricing/infrastructure/price_cache.py`、`alembic/versions/0012_draft_confirmation.py:13`。

### 6.3 今日推薦與食譜對話（含 LLM 退回）

這張圖回答：今日推薦與對話怎麼用規則與 LLM 組出結果，LLM 失敗時怎麼退回。

```mermaid
sequenceDiagram
  autonumber
  actor U as 會員
  participant FE as 前端 recipes.ts
  participant RC as recipes router
  participant SEC as identity.authorized
  participant PG as PostgreSQL
  participant CH as chat.parse
  participant SRC as TheMealDB 與 WebRecipeSource
  participant RR as rerank.choose
  participant FB as FallbackLLMClient
  participant GM as Gemini 文字
  participant OL as Ollama Qwen

  U->>FE: 今日推薦 或 輸入想吃什麼
  FE->>RC: POST /api/v1/recipes/recommendations 或 /recipes/chat
  RC->>RC: Depends get_llm_client 每次請求讀 env 組裝 client
  opt 對話
    RC->>RC: diets.resolve 程式先解析飲食限制
    RC->>CH: parse message history settings
    CH->>FB: chat_json 需求解析 schema
    FB-->>CH: Wish 或 LLMError
    CH-->>RC: Wish, 失敗回 None 改用 rule_wish 關鍵字或一般推薦
    RC->>RC: diets.from_model 只加嚴不放寬
  end
  RC->>SEC: authorized 取庫存 廚具 限制, 立即結束交易
  opt 食譜庫候選不足
    RC->>SRC: 家中有過敏忌口時不查 TheMealDB, 只查中文網路食譜
    SRC-->>RC: 外部列, 失敗回空清單
  end
  RC->>SEC: authorized candidates_for 程式先篩忌口 過敏 廚具
  RC->>RR: choose candidates foods count
  RR->>FB: chat_json rerank-v3 只要 index
  FB->>GM: 若未冷卻, timeout 預設 15s, 最多 3 個型號
  alt Gemini 429 或 503 或逾時
    FB->>FB: cool 300 秒
    FB->>OL: /api/chat format=json, timeout 預設 20s
  end
  FB-->>RR: picks 或 LLMError
  RR-->>RC: 依 組別, 偏好, LLM 名次, 規則名次 排序, reason 由 rule_reason 產生
  Note over RR,RC: 任何 LLMError ValidationError 都退回規則分數排序, ranked_by 標記規則
  RC->>FB: translate 英文食譜, 失敗保留原文加警告
  RC->>SEC: authorized 重新計算候選, refresh 只保留仍合格的菜
  RC->>PG: INSERT recipe_recommendations recipes recipe_ingredients recipe_steps
  RC->>PG: save_web_recipes 寫入 recipe_catalog
  RC-->>FE: recipes, note, ranked_by, preferences
```

證據：`backend/recipes/interface/router.py`、`backend/recipes/application/rerank.py`、`backend/integrations/llm/client.py`、`backend/recipes/application/chat.py`、`backend/food_knowledge/domain/diets.py`、`backend/recipes/application/translate.py`。一次對話請求最多開 6 次以上 `authorized()` 交易，每次都對 `users` 下 `FOR UPDATE`。

### 6.4 即時比價

這張圖回答：一次即時比價如何同時查 5 家賣場，以及各處逾時與快取。

```mermaid
sequenceDiagram
  autonumber
  actor U as 會員
  participant FE as 前端 market.ts 或 shopping.ts
  participant SA as shopping.actions.live_prices
  participant SEC as identity.authorized
  participant PG as PostgreSQL
  participant SL as live_markets.compare
  participant POOL as ThreadPoolExecutor 10 執行緒
  participant HTML as 賣場 HTTPS
  participant PW as Playwright Chromium

  U->>FE: 對採買項目按查價
  FE->>SA: GET /api/v1/shopping/items/{id}/live-prices
  SA->>SEC: authorized
  SEC->>PG: FOR UPDATE users, 取項目名稱
  SEC-->>SA: 結束交易, 外部 I/O 前釋放鎖
  SA->>SL: compare_cached name，15 分鐘程序內快取，命中就直接回
  SL->>SA: 未命中才呼叫 rate live_prices，每會員每分鐘 20 次真實查價，超過回 429
  SA->>SL: compare name
  par 5 家賣場
    SL->>POOL: fetch 全聯
    POOL->>HTML: HTTPSConnection timeout 10s, 最多 3 次同主機 https 轉址, 回應上限 4 MB
  and
    SL->>POOL: fetch 好市多
    POOL->>PW: BoundedSemaphore 2, launch 6s, goto 9.5s, 等卡片 9.5s
    PW->>HTML: 渲染列表
  and
    SL->>POOL: fetch 聖德科斯 萬家福 愛買
  end
  SL->>SL: wait timeout 20s, 未完成的 cancel, 例外的賣場視為空
  SL->>SL: 正規化標題, 過濾調味與加工品, 換算每 100g, 選最低
  SL-->>SA: rows, selected, basis, observed_at
  SA-->>FE: 200 Cache-Control no-store
```

證據：`backend/shopping/actions.py`、`backend/pricing/infrastructure/live_markets.py`（`d7d56db` 之後新增快取與限流；其餘賣場抓取的行號以 `d7d56db` 為準：`218-265,282-319,342-385`）。`cancel()` 只能取消尚未開始的 future，已在執行的 Chromium 會跑到自己的逾時為止；請求執行緒最多阻塞約 20 秒。

---

上一份：[02 容器與元件](02-containers-and-components.md)　｜　[回索引](../system-design.md)　｜　下一份：[04 部署與資料模型](04-deployment-and-data-model.md)
