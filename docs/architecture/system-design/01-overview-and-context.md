# 01 概述與系統脈絡

> 範圍：§1–§2

本篇說明 FreshChef 是什麼、範圍在哪裡，以及它與外部系統的關係（C4 Level 1）。功能需求與成功指標在 [PRD](../../product/PRD.md)，這裡只談系統怎麼做。

**證據慣例**：後端程式只附檔案路徑，不標行號（bounded context 重構後行號變動頻繁）；`deploy/`、`frontend/`、`compose*.yaml` 仍附 `path:line`，行號以 `d7d56db` 為準。後端結構以 [第 4 節](02-containers-and-components.md) 與 [ADR-0007](06-adr.md) 為準，已實作並由測試強制。

上一份：（無）　｜　[回索引](../system-design.md)　｜　下一份：[02 容器與元件](02-containers-and-components.md)

---

## 1. 概述與範圍

### 1.1 系統定位

FreshChef 是家庭冰箱與備餐系統。它記錄家裡有哪些食材、什麼時候到期，接著依庫存、廚具、家人的過敏與忌口、評價偏好推薦料理，排出一週晚餐，再產生採買清單並比對賣場價格。買回來的東西會回到庫存，形成一個循環。功能需求、persona 與成功指標見 [PRD](../../product/PRD.md)，本文件只談「系統怎麼做」。

**表：PRD 模組、系統能力與後端入口對照**

| PRD 模組 | 系統能力 | 主要後端入口 |
|---|---|---|
| M1 帳號、家庭、通知 | JWT 加 DB session、家庭成員與飲食限制、即期通知 | `backend/identity/router.py`、`backend/kernel/security.py`、`backend/household/router.py`、`backend/notifications/router.py` |
| M2 拍照辨識入庫 | Gemini 視覺候選，經會員確認後批次入庫 | `backend/intake/interface/router.py`、`backend/intake/infrastructure/m2_acl.py`、`backend/m2/` |
| M3 庫存與效期 | CRUD、效期估算、消耗、dashboard | `backend/inventory/interface/router.py`、`backend/inventory/domain/expiry.py` |
| M4 今日推薦與對話 | 規則篩候選，LLM 只排序；對話解析需求 | `backend/recipes/interface/router.py`、`backend/recipes/application/rerank.py`、`backend/recipes/application/chat.py` |
| M5 評價與偏好 | 星等、偏好特徵 | `backend/recipes/application/preferences.py`、`backend/recipes/infrastructure/rating_store.py` |
| M6 一週菜單 | HMAC 簽章草稿、換菜、確認、庫存扣抵、報價快取 | `backend/meal_planning/interface/draft_router.py`、`backend/meal_planning/domain/planner.py`、`backend/pricing/infrastructure/price_cache.py` |
| M7 採買與比價 | 清單、從食譜/菜單加入、買完入庫、5 家賣場即時比價 | `backend/shopping/router.py`、`backend/shopping/actions.py`、`backend/pricing/infrastructure/live_markets.py` |
| 營養、後台 | 營養查詢、主檔與報價維護、系統狀態 | `backend/nutrition/router.py`、`backend/food_knowledge/interface/admin_router.py`、`backend/pricing/interface/router.py`、`backend/ops/router.py` |

### 1.2 讀者

後端與前端開發者、維運、審查架構重整 PR 的 reviewer。

### 1.3 範圍

- 在範圍內：單一家庭（一個 `users` 列代表一個家庭帳號）的 Web 應用、FastAPI 後端、PostgreSQL、Docker Compose 部署、雲端單實例部署、GitHub Pages 前端。
- 不在範圍內：電商下單與金流、多家庭即時共享、原生 App、醫療營養建議、多區域部署。

### 1.4 名詞

**表：名詞表**

| 名詞 | 意義 |
|---|---|
| M1–M7 | 功能模組代號（見 1.1） |
| W1 / W2 | 衝刺代號，不是功能。W1：M3、M4 MVP；W2：M2、M4 食譜庫、M5、M6、M7 |
| Batch 02–16 | Flask 到 FastAPI 遷移的交付批次，歷史紀錄在 `docs/archive/` |
| 原 60 支 API | `docs/FreshChef_API_V1.3.5.yaml` 凍結契約中的操作 |
| 擴充 API | 不在原 YAML 中的端點，例如 `/meal-plans/draft`、`/shopping/live-prices`，索引在 `docs/api_extensions.md` |

---

## 2. C4 Level 1：System Context

這張圖回答：FreshChef 有哪些會員、依賴哪些外部系統，資料往哪個方向流。

```mermaid
flowchart LR
  member["會員<br/>家庭主要採買者"]
  admin["管理者<br/>主檔與報價維護"]
  subgraph boundary ["FreshChef"]
    sys["FreshChef 系統<br/>Web 前端 + FastAPI + PostgreSQL"]
  end
  gemini["Google Gemini API<br/>視覺辨識 / 文字 LLM / 網頁食譜整理"]
  ollama["Ollama 地端模型<br/>Qwen，LLM 備援"]
  tavily["Tavily Search API<br/>網路食譜搜尋"]
  mealdb["TheMealDB<br/>英文外部食譜"]
  markets["賣場網站 x5<br/>全聯 聖德科斯 萬家福 好市多 愛買"]
  amis["農業部 AMIS<br/>蔬菜批發行情"]
  smtp["SMTP 郵件服務<br/>密碼重設信"]
  compat["OpenAI-compatible 端點<br/>選配，僅設定檢查與探測"]

  member -->|"HTTPS 瀏覽器"| sys
  admin -->|"HTTPS 瀏覽器 admin.html"| sys
  sys -->|"影像候選、需求解析、排序、翻譯"| gemini
  sys -->|"Gemini 忙碌或未設定時"| ollama
  sys -->|"食譜庫不夠時搜尋"| tavily
  sys -->|"無飲食限制時查詢"| mealdb
  sys -->|"即時比價 HTML 與 Chromium"| markets
  sys -->|"週菜單報價補充"| amis
  sys -->|"TLS SMTP"| smtp
  sys -.->|"AI_ENABLED=1 才呼叫"| compat
```

**表：送往外部系統與不送出的資料**

| 外部系統 | 送出的資料 | 不送出的資料 | 證據 |
|---|---|---|---|
| Gemini 視覺 | 會員勾選同意後的單張影像（重新編碼） | 會員身分 | `backend/intake/infrastructure/m2_acl.py`、`backend/intake/interface/router.py` |
| Gemini / Ollama 文字 | 候選食譜、庫存名稱與剩餘天數、會員描述 | 評價歷史（週菜單只送排序後菜名） | `backend/recipes/application/rerank.py`、`backend/meal_planning/interface/draft_router.py` |
| Tavily、TheMealDB | 食材或菜名關鍵字 | 任何會員資料 | `backend/recipes/interface/router.py` |
| 賣場、AMIS | 食材名稱 | 任何會員資料 | `backend/pricing/infrastructure/live_markets.py` |

---

上一份：（無）　｜　[回索引](../system-design.md)　｜　下一份：[02 容器與元件](02-containers-and-components.md)
