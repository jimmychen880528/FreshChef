# FreshChef AI 產品需求文件（PRD）

## 文件資訊

| 項目 | 內容 |
|---|---|
| 文件 | `docs/product/PRD.md` |
| 版本 | 1.0 draft |
| 日期 | 2026-12-24 |
| 負責人（Owner） | TBD |
| 審閱人 | TBD（建議：組長、M1–M7 各模組負責人、驗收負責人） |
| 狀態 | Draft |
| 基準 | 分支 `refactor/architecture-restructure`，main 最新合併 `f8ee6dc`，其後 `c9f569b` |
| 事實來源 | repo 程式碼優先於文件。各需求的「證據」欄指向可核對的檔案；後端只標檔案路徑（bounded context 重構後行號變動頻繁），前端與部署檔的行號以撰寫當日為準 |

變更紀錄

| 版本 | 日期 | 作者 | 說明 |
|---|---|---|---|
| 1.0 draft | 2026-12-24 | TBD | 首版。依 repo 現況回填 V1.3.5 原 60 項契約、W1/W2 擴充與已知缺口；成功指標數值與 owner 待定 |

閱讀約定

- 「假設」：repo 內找不到依據、由本文件提出的推論或建議，需由 owner 確認。
- 「完成」：程式與自動化測試存在。不等於實機或正式環境驗收。正式驗收門檻見 `docs/operations/release-gates.md`（G01–G12），多數仍是「待實機／CI」。
- 「部分」：功能可用，但有已記錄的缺口（可靠性、成本控制、資料未匯入等）。
- 「未做」：沒有程式，或只有入口文字。
- 優先級：原 60 項契約端點沿用原始需求清單的 P0/P1/P2（`docs/product/original-spec-v1.3.5/FreshChef_API_V1.3.5_開發需求清單.docx` §3）。W1/W2 擴充的優先級原文件沒有定義，本文件的標示屬**假設**。

---

## 1. 背景

FreshChef AI 是資策會專題的「AI 冰箱」網頁應用。會員在系統裡記錄冰箱食材與效期，系統依庫存、家庭飲食限制和擁有的廚具推薦料理，再延伸到一週晚餐規劃、採買清單和賣場比價。

演進脈絡（依 repo 可查證的紀錄）：

1. **V1.3.5 原始規格**：`docs/product/original-spec-v1.3.5/` 的 API 與 DB 需求清單定義 60 項有效 API（API-001～063，API-023～025 依原契約取消、編號保留不重編）與 29 張業務表。原規格當時的展示版是 Flask＋SQLite，採買、庫存、家庭狀態存在瀏覽器 LocalStorage；正式版目標是後端持久化、角色分離、統一回應格式。
2. **Modern 遷移 Batch 02–16**：Flask 遷到 FastAPI＋PostgreSQL 16＋Vite TypeScript。2026-12-12 交接時為 Batch 09 基線（`docs/archive/handover-2026-12-12/01_專案交接總覽.md`），Batch 15 為 RC1（`docs/operations/release-gates.md`），Batch 16 是雲端部署。`backend/main.py` 標示 60 支原契約 API 全數有實作。
3. **團隊衝刺 W1／W2（2026-12-18～24）**：在不改原契約的前提下，以擴充端點與選填欄位加入 M2 拍照入庫、M3 效期規則、M4 食譜庫推薦與對話、M5 評價偏好、M6 一週菜單、M7 即時比價（`docs/api_extensions.md`、`scripts/check_structure.py:13-26`）。

原始規格只寫了「做什麼」（端點、欄位、驗收規則），沒有寫產品動機與目標使用者，repo 內也沒有既有 PRD（`docs/architecture/review-2026-12-24.md` §7）。本文件第 2～4 章的動機與 persona 描述屬**假設**，依據是已實作功能的行為推得。

## 2. 問題陳述

以下問題由功能設計反推，屬**假設**，需 owner 以使用者訪談或專題提案書確認：

| # | 問題 | 對應功能 |
|---|---|---|
| P1 | 不清楚冰箱裡有什麼、什麼快到期，食材放到過期才丟 | M3 庫存與效期、M1 到期通知、M2 拍照入庫降低登記成本 |
| P2 | 手上有食材，但不知道能煮什麼；缺料、缺廚具時更難決定 | M4 今日推薦（四組排序、缺料／缺廚具標示）、對話找食譜 |
| P3 | 家人有過敏、宗教或健康上的忌口，人工比對食譜容易漏 | M1 家庭成員限制、M4 過敏從嚴展開與 20 種對話飲食限制 |
| P4 | 一週要煮什麼、要花多少錢，事前難以估算 | M6 一週菜單（預算、人數、庫存扣抵、整包估價） |
| P5 | 採買時不知道哪家便宜，買完還要再手動登記入庫 | M7 採買清單、五家賣場即時查價、買完入庫 |
| P6 | 推薦結果不反映個人口味 | M5 五星評價與偏好記憶 |

## 3. 目標與非目標

### 3.1 目標

| ID | 目標 | 衡量方式 |
|---|---|---|
| G1 | 降低食材因過期而浪費 | §8 M-01、M-02 |
| G2 | 讓會員在不依賴 AI 的情況下也能拿到可用推薦；AI 只做排序與理解，不決定安全規則 | §8 M-03、M-04；需求 FR-M4-01、FR-M4-04 |
| G3 | 飲食限制「只會更嚴、不會放寬」 | §8 M-05；需求 FR-M4-03、FR-M4-06 |
| G4 | 一週晚餐在使用者預算內可行，並可一鍵轉採買 | §8 M-06 |
| G5 | 拍照入庫比手動登記省事，且使用者確認前不寫入庫存 | §8 M-07 |
| G6 | 原 V1.3.5 的 60 項 API 契約不破壞 | §7 NFR-COMP-01；`scripts/check_structure.py` 在 CI 驗證 |

### 3.2 非目標（V1.x 範圍外）

| 項目 | 依據 |
|---|---|
| 電商下單、線上付款、配送 | repo 沒有任何下單或金流端點；M7 只提供來源連結與報價 |
| 醫療、營養處方、減重或過敏安全保證 | `docs/guides/user-guide.md`「健康專區是食材資訊，不是醫療…保證」；`docs/features/archive/recommendation/diets.md` 各項「這不是醫療建議」 |
| 多人共享同一家庭的登入與即時同步 | DB 設計規格書：「帳號即隔離範圍…不建立多人共享登入」；家庭成員是帳號內設定 |
| 推播通知（App push、Email 提醒） | `docs/operations/known-issues.md` K13：通知只在查詢時生成，無背景推播 |
| 三餐規劃 | 原規格「七天晚餐七餐（不含其他餐）」；M6 每天一道晚餐 |
| UI-022 AI 料理 Q 版生成 | 無 API 契約，暫緩至 V1.3.6（K12、`frontend/src/member.ts` 無 #22 路由） |
| 管理者停權、刪除或修改任意會員 | 原契約只提供會員查詢（`frontend/src/admin.ts:36` 文案） |
| 保證報價即時、正確或有庫存 | M7 文件：「暫無報價」不代表門市缺貨，賣場限定型錄不代表即時庫存 |

## 4. 目標使用者與 Persona

角色模型是 repo 事實：會員與管理者分屬獨立帳號與 session（`backend/identity/router.py`、`docs/guides/user-guide.md`），家庭成員是會員帳號內的設定（無登入）。各 persona 的生活情境描述屬**假設**。

| Persona | 角色 | 情境（假設） | 主要需求 | 主要模組 |
|---|---|---|---|---|
| A. 家庭主要採買者 | 會員 | 替 2～4 人家庭備餐，每週採買一到兩次 | 快速登記食材、看到即期項目、決定今晚煮什麼、控制每週菜錢 | M2、M3、M4、M6、M7 |
| B. 有飲食限制的家人 | 家庭成員（由會員代設） | 有過敏（如蝦、花生）、宗教（清真、素食）或健康（痛風、孕期）限制 | 推薦與菜單絕不出現禁忌食材，並清楚提示仍需自行看成分 | M1 家庭、M4 限制、M6 |
| C. 重視口味的單身會員 | 會員 | 一人份為主，常用對話找食譜 | 用自然語言描述想吃的，記住喜好 | M4 對話、M5 |
| D. 系統管理者 | 管理者 | 維護主檔與展示報價，處理維運 | 分類／廚具主檔、展示報價、稽核、系統狀態 | 後台 |
| E. 維運／開發者 | 非產品角色 | 部署、匯入資料、設定外部服務 | 可在沒有 AI 與外部服務時啟動；外部服務可逐項開關 | 全部（NFR） |

## 5. 使用者旅程與 User Stories

### 5.1 主旅程（食材生命週期）

```
註冊/登入 → 設定家庭與廚具 → 入庫（拍照辨識或手動）→ 效期追蹤與到期通知
   → 今日推薦／對話找食譜 → 完成料理（更新庫存）→ 評價（偏好）
   → 一週菜單（預算、庫存扣抵）→ 加入採買 → 比價 → 買完入庫 → 回到效期追蹤
```

### 5.2 User Stories（依模組）

每條 story 的驗收條件以 Given/When/Then 表達，對應的功能需求 ID 在括號內。

**M1 帳號／家庭／通知**

- US-M1-01 身為新使用者，我要用 Email 註冊並登入，以保存我的冰箱資料。（FR-M1-01、02）
  - Given 未註冊的 Email；When 送出註冊與登入；Then 取得 Bearer token，`GET /users/me` 回傳本人資料。
  - Given 已註冊的 Email；When 再次註冊；Then 回 409。
- US-M1-02 身為會員，我要修改密碼後讓舊登入失效。（FR-M1-07）
  - Given 已登入的兩個 session；When 修改密碼；Then 兩個舊 token 之後的請求都回 401。
- US-M1-03 身為會員，我要設定家人的過敏、忌口與不喜歡的食材。（FR-M1-08）
  - Given 家庭成員 A 設過敏「蝦」；When 產生今日推薦；Then 結果不含任何含蝦或其衍生詞的食譜。
- US-M1-04 身為會員，我要看到快到期的食材通知並標記已讀。（FR-M1-11、12）
  - Given 一筆 2 天內到期且有剩餘的食材；When 開啟效期通知中心（UI-018）；Then 看到該筆提醒；When 全部標記已讀；Then 未讀數為 0。

**M2 拍照辨識入庫**

- US-M2-01 身為會員，我要拍一張食材或收據照片，讓系統列出候選食材，我確認後才入庫。（FR-M2-01、04、06）
  - Given 已同意外送圖片（`consent=1`）且 Gemini 已設定；When 上傳 ≤5 MiB 的照片；Then 回傳候選，每筆含 name、alternatives、category、expiry_date、storage_method、shelf_life，且庫存筆數不變。
  - Given 確認彈窗中有 6 筆候選；When 按儲存；Then 6 筆在同一交易寫入庫存；任一筆失敗則整批不寫入。
  - Given 第 7 筆候選；When 送出；Then 回 400（每批上限 6 筆）。
- US-M2-02 身為會員，未勾選同意時，系統不得把照片送給外部 AI。（FR-M2-02）
  - Given `consent` 缺少或不為 1；When 上傳；Then 回 400 `M2_CONSENT_REQUIRED`，外部呼叫次數為 0。

**M3 庫存與效期**

- US-M3-01 身為會員，我要新增食材並在沒有包裝日期時拿到建議效期。（FR-M3-01、07）
  - Given 名稱「雞蛋」、保存方式冷藏、購買日 2026-12-10；When 呼叫效期估算；Then `estimated_date` 為購買日起算第 14 天，`basis` 註明來源；包裝日期存在時以包裝為準。
  - Given 規則表沒有的食材；When 估算；Then `estimated_date` 為 null 並提示手動輸入。
- US-M3-02 身為會員，我要把食材標為已用完，且已用完的食材不再出現在推薦與提醒。（FR-M3-02）
  - Given 一筆 remaining 食材；When `consume` 標為 depleted；Then 推薦、到期提醒與首頁統計都不再計入；該筆不可恢復，重新購買需新增一筆。

**M4 今日推薦／對話找食譜／飲食限制**

- US-M4-01 身為會員，沒有設定任何 AI 時，我仍能拿到推薦。（FR-M4-01）
  - Given AI 與 LLM 都未設定；When `POST /recipes/recommendations`；Then 回 200，結果來自 `recipe_catalog`，`warnings` 含「此食譜來自食譜資料庫（非 AI 生成）」，不回 503。
- US-M4-02 身為會員，我要推薦依「食材齊全、廚具齊全」排序並標出缺什麼。（FR-M4-02）
  - Given 兩道菜，一道食材廚具齊全、一道缺烤箱；When 推薦；Then 齊全者在前，缺廚具者 `warnings` 末尾有「需要：烤箱（你目前沒有）」。
- US-M4-03 身為有芝麻過敏家人的會員，任何含香油、麻油的菜都不能出現。（FR-M4-03）
  - Given 家庭成員過敏「芝麻」；When 推薦或對話；Then 結果不含香油、麻油類食材的食譜。
- US-M4-04 身為會員，我要用一句話找食譜，並能接著修正條件。（FR-M4-05、06）
  - Given 對話輸入「想吃豆腐，清淡一點」；When 送出；Then 回應顯示解析結果並列出含豆腐的食譜；When 接著輸入「我吃全素」；Then 結果排除肉、海鮮、蛋、奶與蔥蒜韭。
- US-M4-05 身為會員，我要依人數換算份量。（FR-M4-07）
  - Given 原食譜 2 人份、蛋 3 顆；When 以 4 人份查看；Then 顯示蛋 6 顆，並標「已依 4 人份換算（原食譜 2 人份）」；「適量」不換算。
- US-M4-06 身為會員，完成料理時要更新用到的食材狀態，且重送不會重複扣。（FR-M4-11）
  - Given 同一 `request_id` 送兩次完成料理；When 第二次送出；Then 不重複寫入料理紀錄與庫存變更。

**M5 評價與偏好**

- US-M5-01 身為會員，我要替吃過的菜打 1～5 星，並讓之後的推薦參考我的評價。（FR-M5-01、03）
  - Given 某菜評 1 星且「套用偏好」打開；When 重新推薦；Then 該菜不出現；When 關閉開關；Then 該菜照常出現。
  - Given 另一位會員登入；When 查看同一道菜；Then 看不到前一位會員的星等。

**M6 一週菜單**

- US-M6-01 身為會員，我要輸入預算與人數產生七天晚餐草稿，確認後才保存。（FR-M6-01、06）
  - Given 週起日、預算 1500、4 人；When 產生草稿；Then 回傳七天各一道晚餐與整包估價，DB 無新增計畫；When 30 分鐘內按確認；Then 保存一筆計畫；When 超過 30 分鐘才確認；Then 回 400 `INVALID_DRAFT`。
  - Given 預算不可行；When 產生草稿；Then 回 422，並提示本次找到的最低估價與可安排天數，不以縮減份量湊預算。
- US-M6-02 身為會員，我要只換某一天的菜。（FR-M6-05）
  - Given 草稿；When 換週三；Then 其他六天不變，週三換成不在原七道中的菜，整週估價重算。
- US-M6-03 身為會員，我要把計畫中扣掉庫存後的待買食材加入採買清單。（FR-M6-03、08）
  - Given 冰箱備註「庫存：6顆」的有效雞蛋；When 計畫需 10 顆並加入採買；Then 待買量為 4 顆，冰箱庫存不被扣減。

**M7 採買與比價**

- US-M7-01 身為會員，我要從食譜把缺的食材加入採買清單，同名同單位自動合併。（FR-M7-01、02）
  - Given 清單已有「雞蛋 6 顆」未買；When 再加入「雞蛋 10 顆」；Then 合併為一筆，數量取較大值 10，重送不倍增。
- US-M7-02 身為會員，我要對清單上的品項即時查五家賣場價格。（FR-M7-04）
  - Given 待買「雞蛋」；When 查價；Then 每家賣場一列，有可解析商品時列出品名、價格、來源連結與觀測時間；無商品時顯示「暫無報價」並保留賣場連結。
- US-M7-03 身為會員，我要把買好的品項一次入庫。（FR-M7-05）
  - Given 勾選 3 筆已買；When 買完入庫；Then 3 筆寫入庫存（`batch_source=shopping_restock`）並移出清單；任一筆失敗則整批回滾。

**營養**

- US-NU-01 身為會員，我要查詢食材每 100 公克的營養成分。（FR-NU-01）
  - Given 已匯入食藥署資料；When 查「雞蛋」；Then 完全相符優先、最多 50 筆，缺值顯示為 null 而非 0；Given 尚未匯入；Then 回 503。

**後台**

- US-AD-01 身為管理者，我要維護食材分類與廚具主檔，停用不刪歷史。（FR-AD-04、05）
  - Given 一個已被會員勾選的廚具；When 管理者停用；Then 會員的歷史關聯保留，推薦不再把它當可用廚具；操作寫入稽核紀錄。
- US-AD-02 會員不得存取管理端點。（FR-AD-01）
  - Given 會員 token；When 呼叫 `GET /admin/members`；Then 回 403；未登入回 401。

## 6. 功能需求

本章是需求總表。每項需求的詳細規格與驗收準則在[軟體需求規格書（SRS）](../features/README.md)，需求 ID 相同；兩處的優先級與狀態由 `tests/test_srs_consistency.py` 檢查一致。

欄位說明：**API** 為原契約 x-api-id（`docs/FreshChef_API_V1.3.5.yaml`）；「擴充」表示不在原 60 項、登記於 `scripts/check_structure.py` `EXTENSION_ROUTES` 或屬營運／週菜單路由。路徑皆省略 `/api/v1` 前綴。**UI** 為前端 hash 頁碼（`frontend/src/member.ts` `titles`）。

### 6.1 M1 帳號／家庭／通知

| ID | P | 需求 | API／端點 | UI | 狀態 | 證據 |
|---|---|---|---|---|---|---|
| FR-M1-01 | P0 | Email＋密碼註冊，重複 Email 回 409 | API-001 `POST /auth/register` | 2 | 完成 | `backend/identity/router.py` |
| FR-M1-02 | P0 | 登入發 JWT，伺服器端保存 session 可撤銷；登出撤銷 | API-002 `POST /auth/login`、API-003 `POST /auth/logout` | 1 | 完成 | `backend/identity/router.py`、`backend/kernel/security.py` |
| FR-M1-03 | P0 | 登入、忘記密碼依 IP 與帳號雙重限流 | （內部） | — | 部分：Limiter 存在 process 記憶體，多 worker／多副本失效 | `backend/identity/router.py`；K05 |
| FR-M1-04 | P1 | 忘記密碼寄送 15 分鐘一次性 token；重設成功撤銷所有 session；回應不透露帳號是否存在 | API-004 `POST /auth/forgot-password`、API-005 `POST /auth/reset-password` | forgot、reset | 部分：信件只含 token 無重設連結；SMTP 未設定時一律回 500；未實寄驗收（G08） | `backend/identity/router.py`、`backend/integrations/mail/smtp.py` |
| FR-M1-05 | P0 | 讀取與更新個人資料 | API-006 `GET /users/me`、API-007 `PATCH /users/me` | 20 | 完成 | `backend/identity/router.py` |
| FR-M1-06 | P2 | 上傳頭像（隨機檔名、重新編碼、大小上限） | API-008 `POST /users/me/avatar` | 20 | 完成；頭像 URL 公開、舊檔不清理（K06） | `backend/identity/avatar.py` |
| FR-M1-07 | P0 | 修改密碼並撤銷原登入憑證 | API-009 `PATCH /users/me/password` | 20 | 完成 | `backend/identity/router.py` |
| FR-M1-08 | P0 | 家庭成員 CRUD，含過敏（allergens）、忌口（avoid_foods）、不喜歡（dislikes）、備註 | API-026～029 `/family/members[/{id}]` | 19 | 完成 | `backend/household/router.py` |
| FR-M1-09 | P0 | 家庭預設用餐人數 1～12 | API-034 `GET`、API-035 `PUT /family/settings` | 19 | 完成 | `backend/household/router.py` |
| FR-M1-10 | P0 | 前台查看廚具清單並勾選擁有；不可建立主檔；重送同值結果相同；停用或不存在回 404 | API-022 `GET /kitchenware`、API-054 `PUT /kitchenware/{id}/ownership` | 7 | 完成 | `backend/food_knowledge/interface/admin_router.py` |
| FR-M1-11 | P0 | 到期提醒清單 | API-042 `GET /notifications` | 18 | 部分：通知在 GET 時才寫入生成，無背景排程或推播 | `backend/notifications/router.py`；K13 |
| FR-M1-12 | P2 | 單筆已讀、全部已讀 | API-043 `PATCH /notifications/{id}`、API-044 `POST /notifications/read-all` | 18 | 完成 | `backend/notifications/router.py` |

### 6.2 M2 拍照辨識入庫

| ID | P | 需求 | API／端點 | UI | 狀態 | 證據 |
|---|---|---|---|---|---|---|
| FR-M2-01 | P1 | 單張照片辨識，mode=`food` 或 `receipt`；回傳六欄候選（name、alternatives、category、expiry_date、storage_method、shelf_life）；影像 ≤5 MiB | API-021 `POST /ingredients/recognize`（契約由 `docs/W2_M2_API.yaml` 覆蓋合併） | 5/recognize | 完成；真實 Gemini 僅少量手動試跑，Flash-Lite 待獨立驗收 | `backend/intake/interface/router.py`、`backend/intake/infrastructure/image_rules.py`、`backend/intake/infrastructure/m2_acl.py` |
| FR-M2-02 | P0 | 外送同意閘門：`consent=1` 才呼叫外部模型 | API-021 | 5/recognize | 完成 | `backend/intake/infrastructure/m2_acl.py` |
| FR-M2-03 | P1 | 公開分類只投影蛋、豆、海鮮、肉、蔬菜五類；詞表 645 標準名＋55 別名，具來源 | API-021、API-018 `?scope=recognition` | 5/recognize | 完成 | `backend/intake/infrastructure/category_projection.py`、`backend/m2/data/w2_recognition_categories.json`、`docs/features/archive/photo-intake/category-lexicon.md` |
| FR-M2-04 | P0 | 批次確認入庫，每批 1～6 筆，單一交易；可帶 `estimate_expiry` 由後端重算估算日 | 擴充 `POST /ingredients/photo-intake`（`docs/W2_PHOTO_INTAKE_API.yaml`） | 5/recognize | 完成 | `backend/inventory/interface/router.py`、`backend/inventory/interface/schemas.py` |
| FR-M2-05 | P1 | 入庫後標「未修改」（`review_pending`），並保存包裝保存期限文字 `shelf_life` | API-011～014 選填欄位 | 4、6 | 完成 | alembic `0010`；`backend/main.py` |
| FR-M2-06 | P0 | 辨識結果不自動入庫；取消或失敗保留未存候選 | API-021 | 5/recognize | 完成 | `docs/features/archive/photo-intake/overview.md`「辨識完成時庫存維持原樣」 |
| FR-M2-07 | P1 | 供應商錯誤映射：未設定 503、額度 429 `M2_QUOTA_EXCEEDED`、逾時 504、憑證 503；不自動重送 | API-021 | 5/recognize | 完成 | `backend/intake/infrastructure/m2_acl.py` |
| FR-M2-08 | P0 | 每會員與全站每日外部辨識次數上限 | API-021 | — | 完成：呼叫 Gemini 前扣次數，每會員每日 20、全站 500（`M2_DAILY_USER_LIMIT`／`M2_DAILY_GLOBAL_LIMIT`），超過回 429 `M2_QUOTA_EXCEEDED` | `backend/intake/infrastructure/quota.py`、`backend/intake/interface/router.py`、`tests/test_recognition_quota.py`、`tests/test_pg_recognition_quota.py` |
| FR-M2-09 | P2 | 食材插圖：304 張 256×256 透明 WebP、724 個顯示名稱對照，缺圖依分類替代 | （前端） | 4、5 | 完成 | `frontend/src/ingredient-art.ts`、`frontend/src/ingredient-art-map.ts` |
| FR-M2-10 | P2 | 辨識原圖、失敗與人工修正的歷史表 | — | — | 未做，列 V1.3.6（K12） | `docs/operations/known-issues.md` K12 |

### 6.3 M3 庫存與效期

| ID | P | 需求 | API／端點 | UI | 狀態 | 證據 |
|---|---|---|---|---|---|---|
| FR-M3-01 | P0 | 食材 CRUD，依會員隔離；刪除為軟刪除；保存方式三選一（常溫／冷藏／冷凍）或未設定 | API-011～015 `/ingredients[/{id}]` | 4、5、6 | 完成 | `backend/inventory/interface/router.py`、`backend/inventory/interface/schemas.py` |
| FR-M3-02 | P0 | 狀態只有 remaining／depleted；已用完不可恢復，不列入推薦、提醒與統計 | API-016 `POST /ingredients/{id}/consume` | 6 | 完成 | `backend/inventory/interface/router.py` |
| FR-M3-03 | P0 | 即將到期清單（台北日期計算） | API-017 `GET /ingredients/expiring` | 4、18 | 完成 | `backend/inventory/interface/router.py` |
| FR-M3-04 | P0 | 首頁食材與效期統計 | API-010 `GET /dashboard` | 3 | 完成 | `backend/inventory/interface/router.py` |
| FR-M3-05 | P0 | 食材分類清單；`scope=recognition` 只回五類 | API-018 `GET /ingredients/categories` | 4、5 | 完成 | `backend/inventory/interface/router.py`、`backend/main.py` |
| FR-M3-06 | P2 | 食材品種字典搜尋 | API-019 `GET /ingredients/catalog` | 5 | 完成 | `backend/inventory/interface/router.py` |
| FR-M3-07 | P1 | 效期估算：依 `storage_rules.json` 規則與購買日起算；包裝日期優先；明確的「N 天」`shelf_life` 次之；無規則回 null；支援未知保存方式 | API-020 `POST /ingredients/estimate-expiry` | 5 | 完成 | `backend/inventory/domain/expiry.py`、`backend/data/storage_rules.json`、`docs/features/archive/inventory/api-draft.md` |
| FR-M3-08 | P1 | 批次來源追蹤：`confirmed_intake`、`shopping_restock`；與 `expiry_source`（label／estimated／unknown）分開 | API-012、M7 restock | — | 完成；目前無法區分 M2 確認入庫與手動新增 | alembic `0002_m3_batch_source.py` |
| FR-M3-09 | P2（假設） | 食材數量：原契約不存數量；M6 以備註單行「庫存：300克」解析做扣抵 | API-012 notes | 4 | 部分：以備註文字代替數量欄位 | `docs/features/archive/weekly-menu/weekly-menu.md`「庫存扣抵」 |

### 6.4 M4 今日推薦／對話找食譜／飲食限制

| ID | P | 需求 | API／端點 | UI | 狀態 | 證據 |
|---|---|---|---|---|---|---|
| FR-M4-01 | P0 | 今日推薦；AI 未設定或失敗時改由食譜庫規則推薦，不回 503；道數 1～10，不足時補滿 | API-036 `POST /recipes/recommendations` | 8、9 | 完成 | `backend/recipes/interface/router.py`、`docs/api_extensions.md`「AI 未設定時改由食譜資料庫推薦」 |
| FR-M4-02 | P0 | 排序：食材齊全且有廚具 → 只缺提味食材且有廚具 → 食材（幾乎）齊全但缺廚具 → 缺主要食材；缺廚具不排除，`warnings` 標示；常備調味料與蛋不算缺料；`primary_ingredient_id` 接受但忽略 | API-036、API-037 | 9、10 | 完成 | `docs/api_extensions.md`「排序」；`docs/features/archive/recommendation/today-recommendation.md`「已決定」第 4 點；`backend/recipes/domain/rules.py` |
| FR-M4-03 | P0 | 過敏從嚴：過敏詞展開同義詞與衍生品；芝麻過敏排除香油／麻油；花生或芝麻過敏用到一般食用油時加註；補充詞只會更嚴 | API-036、`POST /recipes/chat` | 8、9 | 完成；只做文字比對，看不出隱藏成分與交叉接觸 | `backend/food_knowledge/domain/allergens.py`、`backend/food_knowledge/domain/allergens.py`、`backend/food_knowledge/domain/synonyms.py` |
| FR-M4-04 | P1 | LLM 重排：程式先挑候選，LLM 只能在候選內排序、不得打亂分組；推薦理由由程式產生；Pydantic 驗證，格式錯或逾時回退規則；記錄 `prompt_version` | API-036 選填欄位 `ranked_by` 等 | 9 | 完成 | `backend/recipes/application/rerank.py`、`backend/integrations/llm/client.py`、`docs/api_extensions.md`「LLM 重排」 |
| FR-M4-05 | P1 | 對話找食譜：解析條件、先查自有食譜庫、記住最近 5 句、換話題自動放下前一主食材、可重新開始 | 擴充 `POST /recipes/chat` | 8 | 完成 | `backend/recipes/interface/router.py`、`backend/recipes/application/chat.py`、`backend/food_knowledge/domain/matching.py`、`backend/recipes/domain/chat_settings.py` |
| FR-M4-06 | P1 | 對話飲食限制 20 種（素食五類、清真、潔食、孕期、痛風、無麩質等）；可疊加；「不能吃／過敏」記住、「不要」只管這次；不寫 DB 與 log | `POST /recipes/chat` | 8 | 完成；清真、潔食不等於認證 | `backend/food_knowledge/domain/diets.py`、`docs/features/archive/recommendation/diets.md` |
| FR-M4-07 | P1 | 依人數換算份量；克、毫升取 5 的倍數，顆、匙取 0.5；「適量」不換算 | API-036、API-037、API-039、`POST /recipes/chat` | 10 | 完成 | `docs/api_extensions.md`「依人數換算食譜份量」；alembic `0007` |
| FR-M4-08 | P0 | 共用食譜庫查詢與分批載入（limit 1～1000） | 擴充 `GET /recipe-catalog` | 8/catalog | 完成；W2 食譜庫 1,585 道＋官方來源 1,011 道（需執行匯入腳本），食譜未經人工試做 | `backend/recipes/interface/router.py`、`scripts/import_recipe_library.py`、`scripts/import_official_recipes.py` |
| FR-M4-09 | P2 | 食譜庫不足時上網找：Tavily 搜尋 → Gemini（失敗改本機 Qwen）整理 → 程式檢查忌口、廚具、菜系；符合規則者收錄為 `source=web_search` | API-036 | 9 | 部分：預設關閉；`compose.full.yaml` 已傳入 `WEB_RECIPES_ENABLED`、`TAVILY_API_KEY`、`OLLAMA_*`（預設仍關閉，在 `.env` 開啟才生效）；僅單機少量實測 | `backend/recipes/infrastructure/web_recipes.py`、`compose.full.yaml`、`tests/test_docker_deployment.py` |
| FR-M4-10 | P2 | TheMealDB 外部食譜＋AI 翻譯；家中任何人有過敏、忌口或不喜歡時不搜尋外部食譜 | API-036 | 9 | 完成；預設關閉（`MEALDB_ENABLED=0`） | `backend/recipes/infrastructure/mealdb_source.py`、`backend/recipes/application/translate.py` |
| FR-M4-11 | P0 | 食譜詳細、完成料理（逐筆確認食材狀態，交易＋`request_id` 防重送，過敏衝突禁止完成）、料理日記 | API-037 `GET /recipes/{id}`、API-038 `POST /recipes/{id}/complete`、API-039 `GET /recipes/history` | 10、11、21 | 完成 | `backend/recipes/interface/router.py` |
| FR-M4-12 | P2 | 少油少鹽：每人份油 ≤10 mL、鹽 ≤2 g、非油炸（參考值，非醫學標準） | API-036 `low_oil_low_salt` | 8 | 完成 | `backend/food_knowledge/domain/health.py` |
| FR-M4-13 | P1（假設） | 推薦比對份量是否足夠（例：需 10 顆洋菇、冰箱只有 1 盒） | API-036 | 9 | 未做 | `docs/features/archive/recommendation/ai-recipes-chat.md`「已知限制」第 1 點 |

### 6.5 M5 評價與偏好

| ID | P | 需求 | API／端點 | UI | 狀態 | 證據 |
|---|---|---|---|---|---|---|
| FR-M5-01 | P1 | 對推薦快照或食譜庫食譜打 1～5 星；同一道菜不同快照共享星等；以 (source, external_id) 穩定識別 | 擴充 `PUT /recipes/{id}/rating`、`PUT /recipe-catalog/{id}/rating` | 8、10、21 | 完成 | `backend/recipes/interface/router.py`、alembic `0008`、`backend/recipes/infrastructure/rating_store.py` |
| FR-M5-02 | P1 | 已保存週計畫內的料理評價 | 擴充 `PUT /meal-plans/{id}/days/{day}/rating` | 16 | 完成 | `backend/meal_planning/interface/router.py` |
| FR-M5-03 | P1 | 「套用偏好」開關：開＝4～5 星優先、1～2 星隱藏、相關食材與菜系加權；關＝不套用但仍顯示星等；過敏與忌口永遠優先 | API-036 選填欄位 | 8 | 完成 | `backend/recipes/application/preferences.py`；權重表見 `docs/features/archive/preference/preference-memory.md` |
| FR-M5-04 | P2 | 料理日記顯示已評價料理（即使未按完成料理） | API-039 | 21 | 完成 | `docs/features/archive/preference/preference-memory.md`「使用與驗收」第 3 點 |
| FR-M5-05 | P2 | 不估價的偏好一週食譜（不存週快照） | 擴充 `POST /meal-plans/preference-preview` | 16 | 完成 | `backend/meal_planning/interface/router.py` |

### 6.6 M6 一週菜單

| ID | P | 需求 | API／端點 | UI | 狀態 | 證據 |
|---|---|---|---|---|---|---|
| FR-M6-01 | P0 | 依週起日、七餐總預算（TWD）、人數 1～12 產生七天晚餐草稿；同週不重複、避免連續同主食材；即期食材排前幾天；無可行方案回 422 | 擴充 `POST /meal-plans/draft` | 16 | 完成 | `backend/meal_planning/interface/draft_router.py`、`backend/meal_planning/interface/schemas.py` |
| FR-M6-02 | P0 | 排除家庭過敏、忌口、未擁有廚具與會員 1～2 星料理（不受「套用偏好」開關影響）；可另排除不喜歡的食材 | `POST /meal-plans/draft` | 16 | 完成 | `docs/features/archive/weekly-menu/weekly-menu.md`「飲食限制與個人偏好」 |
| FR-M6-03 | P1 | 庫存扣抵：依用餐日分配仍有效的庫存，先用早到期批次；缺數量、只有估計效期或單位不能換算時不扣抵 | `POST /meal-plans/draft` | 16、17 | 完成（依賴 FR-M3-09 的備註數量） | `backend/meal_planning/application/stock.py`；M6 README「庫存扣抵與預算估算」 |
| FR-M6-04 | P1 | 估價：賣場報價按整包計 → 缺零售價時用農糧署批發行情（AMIS）或固定參考價；行情快取放 Docker volume，超過 1 小時可觸發更新、兩次觸發間隔 ≥10 分鐘、超過 24 小時不採用 | `POST /meal-plans/draft` | 16 | 完成；快取為磁碟 JSON、節流狀態在 process 內 | `backend/pricing/infrastructure/price_cache.py`、`backend/pricing/infrastructure/amis.py`、`compose.full.yaml` `m6_markets`、`CHANGELOG.md`「M6 一週菜單與報價快取」 |
| FR-M6-05 | P1 | 單日換菜：保留其他六天、排除原七道、重算整週；找不到替代時保留原草稿 | 擴充 `POST /meal-plans/swap` | 16 | 完成 | `backend/meal_planning/interface/draft_router.py` |
| FR-M6-06 | P0 | 草稿為簽章快照，有效 30 分鐘，按確認才保存；失效回 400 `INVALID_DRAFT` | 擴充 `POST /meal-plans/confirm` | 16 | 完成；草稿簽章與 JWT 共用金鑰 | `backend/meal_planning/interface/draft_router.py` |
| FR-M6-07 | P1 | 每會員最多保留 30 筆計畫（第 31 筆移除最早一筆）；依週取回、依時間列表 | 擴充 `GET /meal-plans`、`GET /meal-plans/week/{start}`；API-060 `GET /meal-plans/{id}` | 16 | 完成 | `backend/meal_planning/interface/draft_router.py`、`backend/meal_planning/interface/router.py` |
| FR-M6-08 | P0 | 已保存計畫轉採買：核對扣庫存後待買量、勾選與調整後加入 M7；不扣冰箱庫存 | API-061 `POST /meal-plans/{id}/shopping` | 17 | 完成 | `backend/meal_planning/interface/router.py` |
| FR-M6-09 | P2 | AI 調整候選順序；未啟用、逾時或輸出不可用時提示改用規則排程 | `POST /meal-plans/draft` | 16 | 完成（Docker 模式的 LLM 環境變數已傳入，預設關閉） | `backend/meal_planning/interface/draft_router.py` |
| FR-M6-10 | P0 | 原契約一週預算晚餐（固定候選）保留可用 | API-059 `POST /meal-plans` | — | 完成；前端已改走 draft/confirm，不再呼叫此端點 | `backend/meal_planning/interface/router.py`；`frontend/src/meal_plans.ts` 無 POST `/meal-plans` |

### 6.7 M7 採買與比價

| ID | P | 需求 | API／端點 | UI | 狀態 | 證據 |
|---|---|---|---|---|---|---|
| FR-M7-01 | P0 | 採買項目 CRUD；未買同名同單位合併取較大值，重送不倍增；勾選不改庫存 | API-030～033 `/shopping/items[/{id}]` | 12 | 完成 | `backend/shopping/router.py`、`backend/shopping/rules.py` |
| FR-M7-02 | P0 | 從食譜缺料加入採買，使用者確認建議量；已有庫存的預設不選 | API-040 `POST /shopping/from-recipe` | 10、12 | 完成 | `backend/shopping/router.py` |
| FR-M7-03 | P0 | 展示／verified 報價比價：只比同單位；整包數＝ceil(需求量／包裝量)，費用＝整包數×包價；demo 報價來源與觀測時間為 NULL，verified 必填 | API-041 `GET /shopping/prices` | 13、14 | 完成；seed 為合成報價 | `backend/pricing/interface/router.py` |
| FR-M7-04 | P1 | 五家賣場即時查價（全聯、聖德科斯、萬家福、好市多、愛買）；可解析時列品名、價格、標示價、來源連結、觀測時間；無商品顯示「暫無報價」；回應 `no-store`（伺服器端對同關鍵字快取 15 分鐘） | 擴充 `GET /shopping/live-prices`、`GET /shopping/items/{id}/live-prices` | 13 | 部分：爬取仍在請求路徑同步執行，好市多啟動 Chromium、共用 10 執行緒池；已有 15 分鐘結果快取、每會員每分鐘 20 次真抓取上限、瀏覽器名額 8 秒逾時；只解析首頁不翻頁 | `backend/pricing/infrastructure/live_markets.py`（`compare_cached`、`costco_cards`）、`backend/shopping/actions.py`（`limited_compare`）、`tests/test_live_price_guard.py` |
| FR-M7-05 | P0 | 買完入庫：已選項目寫入庫存並移出清單，任一失敗整批回滾，回 201 | 擴充 `POST /shopping/restock` | 12 | 完成 | `backend/shopping/actions.py`；`batch_source=shopping_restock` |
| FR-M7-06 | P2 | 再次採買（從已入庫項目加回清單） | 擴充 `POST /shopping/repurchase` | 12 | 完成 | `backend/shopping/actions.py` |
| FR-M7-07 | P2 | verified 報價匯入（來源與觀測時間必填，預檢後匯入） | CLI `scripts/import_verified_prices.py` | — | 部分：只有 CLI，無真實授權資料（K08） | `backend/pricing/domain/verified_import.py` |

### 6.8 營養

| ID | P | 需求 | API／端點 | UI | 狀態 | 證據 |
|---|---|---|---|---|---|---|
| FR-NU-01 | P1 | 依樣品名或俗名查詢，完全相符優先、最多 50 筆；每 100 g（kcal、蛋白質、碳水、脂肪、糖、纖維、鈉）；缺值 null 不當 0；未匯入或讀取失敗回 503 | API-053 `GET /nutrition` | 15 | 部分：程式完成；正式資料不會由 migration 或 seed 自動匯入，2026-12-15 紀錄為「尚未匯入」，正式 DB 現況待確認 | `backend/nutrition/router.py`、`backend/nutrition/rules.py`、`docs/database/nutrition-sources.md` |
| FR-NU-02 | P1 | 食藥署 CSV 匯入：`--inspect` 只驗證不寫入；不得以 LLM 或 seed 補值 | CLI `scripts/import_nutrition.py` | — | 完成；2,213 筆樣品試跑通過 inspect | `docs/database/nutrition-sources.md`「結論」 |
| FR-NU-03 | P1 | 顯名：回應含 `source_url`，頁面附政府資料開放授權顯名 | API-053 | 15 | 完成；正式發布前授權條文待確認 | `docs/features/archive/recommendation/expiry-estimation.md`「其他」 |

### 6.9 後台

| ID | P | 需求 | API／端點 | UI | 狀態 | 證據 |
|---|---|---|---|---|---|---|
| FR-AD-01 | P0 | 管理者獨立帳號與 session；會員 token 存取管理端點回 403 | API-045 `POST /admin/login`、API-046 `POST /admin/logout` | 23/login | 完成；管理者帳號由 `scripts/create_admin.py` 建立 | `backend/identity/router.py` |
| FR-AD-02 | P0 | 查詢註冊會員，不回傳密碼雜湊；無停權、刪除 | API-047 `GET /admin/members` | 23/members | 完成 | `backend/identity/router.py`、`frontend/src/admin.ts:33-36` |
| FR-AD-03 | P0 | 管理者操作稽核（最近 500 筆；查詢本身也記錄） | API-048 `GET /admin/logs` | 23/logs | 完成 | `backend/identity/router.py` |
| FR-AD-04 | P0 | 食材分類主檔：新增、更名（保持 ID）、停用（保留歷史） | API-049～052 `/admin/categories[/{id}]` | 23/categories | 完成 | `backend/food_knowledge/interface/admin_router.py` |
| FR-AD-05 | P0 | 廚具主檔：名稱去空白不得重複、停用後不列入推薦、記錄操作 | API-055～058 `/admin/tools[/{id}]` | 23/tools | 完成 | `backend/food_knowledge/interface/admin_router.py` |
| FR-AD-06 | P0 | 讀取與整批更新展示報價（交易＋稽核） | API-062 `GET`、API-063 `PUT /admin/price-offers` | 23/prices | 完成；原 YAML 標 BearerAuth、runtime 為管理者權限，Swagger 語意不一致（K03）；多管理員同時替換時最後提交生效（K09） | `backend/pricing/interface/router.py` |
| FR-AD-07 | P1 | 系統運行狀態：請求統計與外部 provider 嘗試結果 | 營運 `GET /admin/system-status` | 23/status | 部分：統計在 process 內，重啟歸零，多副本不彙總 | `backend/ops/router.py`、`backend/kernel/observability.py` |
| FR-AD-08 | P0 | 健康檢查（live／ready，讀 Alembic head） | 營運 `GET /health`、`/health/live`、`/health/ready` | — | 完成 | `backend/ops/router.py` |

## 7. 非功能需求

| ID | 類別 | 需求 | 現況與證據 |
|---|---|---|---|
| NFR-SEC-01 | 安全 | 會員與管理者憑證分離；JWT 搭配 DB session，可撤銷 | 完成；`backend/kernel/security.py`、`backend/identity/router.py` |
| NFR-SEC-02 | 安全 | 所有會員資料以 token 中的 user_id 隔離，不信任前端傳入；跨會員複合外鍵 | 完成；DB 設計規格書；`tests/test_pg_*` 跨會員案例 |
| NFR-SEC-03 | 安全 | 請求上限 8 MiB、影像 5 MiB；回應安全標頭 | 完成；`backend/kernel/http_safety.py`、`backend/intake/infrastructure/image_rules.py` |
| NFR-SEC-04 | 安全 | 外部 HTTP 呼叫不走系統 proxy、不跟隨轉址、限制回應大小、URL 編碼；來源連結只允許 http(s) | 完成；`backend/integrations/llm/openai_compat.py`、`docs/features/archive/recommendation/ai-recipes-chat.md`「安全與正確性」 |
| NFR-SEC-05 | 安全 | 前端動態 HTML 一律 escape | 部分：依賴各處手動呼叫 `escape`，約 90 處 innerHTML（`docs/architecture/review-2026-12-24.md` §3.8）；CSP 待評估（K05） |
| NFR-SEC-06 | 安全 | 限流在多 worker 下仍有效 | 未做：Limiter 為 process 內記憶體（K05） |
| NFR-PRI-01 | 隱私 | 送給 LLM 的資料不含使用者 ID 或姓名；對話原文不存 DB、不寫 log | 完成；`docs/features/archive/recommendation/ai-recipes-chat.md`「資料不外流」、`backend/food_knowledge/domain/diets.py` |
| NFR-PRI-02 | 隱私 | 照片外送前需逐張同意；不保存辨識原圖 | 完成；FR-M2-02、`docs/guides/user-guide.md` |
| NFR-PRI-03 | 隱私 | 秘密只放伺服器環境變數；repo 不含 .env、真實帳密、DB dump | 完成；`docs/operations/known-issues.md`「交付安全核查」 |
| NFR-PERF-01 | 效能 | 今日推薦 P95 回應時間 ≤ TBD 秒（規則模式）；LLM 模式另計 | 無基準。本機 Qwen 首次載入約 10～60 秒、之後每次約 2～3 秒，逾時預設 20 秒（`docs/features/archive/recommendation/ai-recipes-chat.md`） |
| NFR-PERF-02 | 效能 | 即時比價不佔用 API 請求執行緒；結果快取 TTL TBD | 部分：已有 15 分鐘快取與限流，但抓取仍佔用請求執行緒；完整做法是背景工作（`docs/architecture/review-2026-12-24.md` §3.4，假設） |
| NFR-PERF-03 | 效能 | 同一會員的唯讀請求不互相序列化 | 未做：`authorized()` 每個請求對 users 下 `FOR UPDATE`（`backend/kernel/security.py`） |
| NFR-AVL-01 | 可用性 | 任何外部服務（Gemini、Ollama、Tavily、TheMealDB、賣場、AMIS、SMTP）不可用時，核心流程（登入、庫存、規則推薦、採買）仍可用 | 完成；各 provider 預設關閉並有回退（`docs/features/archive/recommendation/ai-recipes-chat.md`「沒有安裝 AI 也能完整使用」） |
| NFR-AVL-02 | 可用性 | 容器化部署：read_only、non-root、健康檢查、資料卷持久化；備份與還原可驗證 | 完成程式與 CI job；真實環境驗收待 G04、G07 |
| NFR-AVL-03 | 可用性 | 正式環境可用率目標 TBD | 無基準；本專案目前不含公開上線（G12 另計畫） |
| NFR-COST-01 | 成本 | 付費外部 API（Gemini 視覺、Gemini 文字、Tavily）有每會員與全站每日上限，超過回 429 | 部分：Gemini 視覺已有每日上限（FR-M2-08，每會員 20、全站 500）；Gemini 文字與 Tavily 仍未設上限 |
| NFR-COST-02 | 成本 | 每月外部 API 成本上限 TBD；成本可觀測（每次呼叫記錄 provider 與模型） | 部分：呼叫有記錄模型（commit `b8d924a`），無計費彙總 |
| NFR-COMP-01 | 相容性 | **不破壞 API V1.3.5 契約**：60 項的 path、method、operationId、必填欄位、錯誤格式 `{"success":false,"error":{code,message}}`、驗證錯誤回 400 不變；新增只能是擴充端點或選填欄位，且須登記於 `docs/api_extensions.md` | 完成；`docs/FreshChef_API_V1.3.5.yaml` SHA256 由 `scripts/check_structure.py` 鎖定，CI 比對 60/60 operationId 與擴充登記；`backend/main.py` |
| NFR-COMP-02 | 相容性 | 環境變數名稱只新增別名、不改名；DB 欄位值（`RecipeCatalog.source`、`prompt_version`）不改 | 現行約束（`docs/architecture/review-2026-12-24.md` §5.4 C13） |
| NFR-COMP-03 | 相容性 | 前端支援桌面與手機直向、橫向、極窄視窗；Node 22 | 部分：M2 頁面以 Chromium 模擬驗收；原生手機相機未測（`docs/features/archive/photo-intake/overview.md`） |
| NFR-OBS-01 | 可觀測性 | 每個回應帶 `X-Request-ID`；log 不記 request body、密碼、token、prompt | 完成；`backend/kernel/observability.py`、`backend/main.py` |
| NFR-DATA-01 | 資料授權 | 第三方資料（食藥署、農業部、FoodKeeper、TheMealDB、政府食譜教材、Wikimedia 圖）在公開上線前確認授權並顯名 | 部分：來源已記錄，多項標「上線前待確認」 |

## 8. 成功指標

repo 沒有使用者行為資料或分析埋點，下列數值目標全部 **TBD**。「資料來源」欄註明現有資料表能否直接計算；不能者需新增埋點（假設）。

| ID | 指標 | 定義 | 資料來源 | 目標 |
|---|---|---|---|---|
| M-01 | 即期食材消耗率 | 期間內到期的食材中，於 `expiry_date` 當天或之前被標為 depleted 的比例 | `ingredients`、`ingredient_usage_logs`（需確認 depleted 時間可取得） | TBD |
| M-02 | 過期未處理率 | 期間內過了 `expiry_date` 仍為 remaining 的食材比例（越低越好） | `ingredients` | TBD |
| M-03 | 推薦採用率 | 產生推薦後 7 天內完成料理（`cooking_history`）的推薦次數／推薦次數 | `recipe_recommendations`、`cooking_history` | TBD |
| M-04 | LLM 回退率 | 推薦結果中 `ranked_by` 為規則的比例（AI 已啟用時） | 需確認 `ranked_by` 是否持久化；否則需埋點 | TBD |
| M-05 | 飲食限制違規數 | 推薦或週菜單結果含家庭過敏原的件數（以測試與人工抽查衡量） | 自動化測試＋抽查紀錄 | 0（安全底線，非 TBD） |
| M-06 | 週菜單確認率 | confirm 次數／draft 次數；以及確認後加入採買的比例 | draft 不落 DB，需埋點；confirm 與採買可由 `meal_plans`、`shopping_items` 計算 | TBD |
| M-07 | 辨識修正率 | photo-intake 入庫的候選中，使用者在入庫前改名或改分類的比例 | 需埋點（現無修正歷史表，K12） | TBD |
| M-08 | 比價命中率 | 即時查價中，至少一家賣場回傳有價商品的品項比例 | 需埋點（結果不保存） | TBD |
| M-09 | 外部 API 成本／MAU | 每月 Gemini、Tavily 計費金額／月活躍會員數 | 需用量帳本（NFR-COST-01） | TBD |
| M-10 | 原契約相容性 | CI `check_structure.py` 60/60 通過率 | CI | 100%（底線） |

## 9. Release Plan

### 9.1 已交付

| 階段 | 時間 | 內容 | 驗收程度 |
|---|---|---|---|
| Batch 02–09 | 至 2026-12-12 | Flask→FastAPI 遷移，60/60 路由，PG16 29 表，前後台，交接包 | 靜態與離線測試；交接非上線（`docs/archive/handover-2026-12-12/12_後續任務與驗收門檻.md`） |
| Batch 10–15 | 2026-12 | lockfile、Docker、E2E、安全備份、可觀測性、RC1 發布門檻 | G01/G02 有本地證據；G03–G11 待實機／CI |
| Batch 16 | 2026-12 | 雲端部署 | 未驗證；`cloud.Dockerfile` 建置問題已於 `c9f569b` 修正，實機待驗 |
| W1 | 2026-12-18 | M3 庫存效期規則與 `batch_source`；M4 MVP（食譜庫推薦、四組排序、LLM 重排、對話、份量換算、少油少鹽） | 後端 434 通過（含 PG，2026-12-18） |
| W2 | 2026-12-21～24 | M2 照片入庫（PR #12）、M4 食譜庫 ≥800 與網路食譜與飲食限制（PR #11）、M5 評價偏好、M6 一週菜單與報價快取（PR #13、#14、#17）、M7 即時比價（PR #16） | 各模組文件的自動化測試；外部服務只做少量實測 |

### 9.2 下一步（建議，時程 TBD）

| 版本 | 範圍 | 退出條件 |
|---|---|---|
| V1.4-R1 成本與安全修正 | FR-M2-08 辨識用量上限（已完成）；FR-M7-04 比價快取＋限流（已完成）、改背景工作（未做）；FR-M1-04 重設信附連結並改背景寄送（未做）；`compose.full.yaml` 傳入 LLM／網路食譜環境變數（已完成，FR-M4-09、FR-M6-09） | 新增測試通過；正式環境可安全開啟 `GEMINI_API_KEY` |
| V1.4-R2 結構重整 | `docs/architecture/review-2026-12-24.md` §5.5 S0–S9：gate 解耦、shared kernel、設定集中、模組切片；行為不變。後端 bounded context 切分已在 `refactor/architecture-restructure` 完成（`docs/architecture/system-design/02-containers-and-components.md` 第 4 節），由 `tests/test_layering.py`、`tests/test_api_snapshot.py`、`tests/test_models_equivalence.py` 守住 | 每步 pytest、check_structure、PG 測試、OpenAPI diff 全綠 |
| V1.4-R3 正式驗收 | G03–G11：隔離 PG 全套、Docker full＋demo、15 個 Chromium E2E、60 API 正負向與權限逐支核對、備份還原、外部服務真實驗證或明確停用 | 組長與驗收負責人簽核（handover/12 簽核模板） |
| V1.3.6 | UI-022 Q 版生成、辨識歷史與修正表（FR-M2-10）、食材數量欄位（取代 FR-M3-09 備註解析）、FR-M4-13 份量比對 | 另版規格批准；不直接改 V1.3.5 契約 |
| 公開上線 | G12：TLS、最小權限、secret 管理、監控告警、備份加密、合規、資料授權 | 另立計畫 |

## 10. 風險與緩解

| ID | 風險 | 影響 | 可能性 | 緩解 | 證據 |
|---|---|---|---|---|---|
| R-01 | Gemini 視覺呼叫無用量上限，任何登入會員可反覆觸發 | 成本失控 | 高（開啟金鑰即成立） | FR-M2-08；上限前不在正式環境設定金鑰 | `backend/intake/infrastructure/m2_acl.py` |
| R-02 | 即時比價在請求路徑啟動 Chromium，共用 10 執行緒池 | API 執行緒耗盡、回應變慢 | 中（快取與限流已降低重複與濫用；單次抓取仍佔執行緒） | 背景工作、每家賣場 adapter（快取、每會員限流已完成） | `backend/pricing/infrastructure/live_markets.py` |
| R-03 | 賣場頁面改版或封鎖爬取 | 比價失效（顯示「暫無報價」） | 高 | 失敗記錄與告警；M6 回退 AMIS／參考價；評估授權資料源 | `docs/features/archive/shopping-pricing/store-integration.md` |
| R-04 | 過敏與飲食限制以文字比對，可能漏判隱藏成分或新同義詞 | 使用者健康安全 | 中 | 規則只會更嚴；畫面提醒自行看成分；補 table-driven 測試；食材正規化目前有多份實作，合併時以 golden snapshot 審查 | `backend/food_knowledge/domain/allergens.py`、`backend/food_knowledge/domain/diets.py`、`docs/architecture/review-2026-12-24.md` §1 #3 |
| R-05 | LLM 幻覺、漏辨過敏、輸出格式錯 | 推薦錯誤 | 中 | LLM 只排序、理由由程式產生、Pydantic 驗證、失敗回退；辨識結果需人工確認 | K07；`backend/recipes/application/rerank.py` |
| R-06 | 食譜由 AI 撰寫或整理，未經人工試做；份量可能偏多 | 使用者體驗、可信度 | 中 | 畫面照實標示；偏多者提醒先少放 | `docs/features/archive/recommendation/today-recommendation.md` |
| R-07 | 第三方資料授權（TheMealDB 僅限開發與個人專案、政府教材著作權、農業部內容） | 公開上線受阻 | 中 | 上線前逐項確認；不符者下架或改來源 | 同上；`docs/features/archive/recommendation/ai-recipes-chat.md`「資料來源與授權」 |
| R-08 | ~~Docker 模式未傳入 LLM 與網路食譜環境變數，功能靜默關閉~~ 已修正：變數已傳入，預設關閉 | 在 `.env` 開啟後行為與預期一致 | 低 | 開啟前確認環境允許對外呼叫（內容會送到 Google／Tavily） | `compose.full.yaml`、`tests/test_docker_deployment.py` |
| R-09 | 限流、監控、價格節流狀態在 process 內 | 多副本時防暴力破解與節流失效 | 低（目前單 process） | 移至共享儲存（PG 或 Redis） | K05；`backend/identity/router.py` |
| R-10 | 「有程式」被誤認為「已驗收」 | 發布決策錯誤 | 中 | 狀態欄區分完成與實機驗收；遵守 release-gates 記錄格式 | `docs/operations/release-gates.md` §2 |
| R-11 | 週菜單 legacy 與 draft/confirm 兩代實作寫同一張表 | 維護混淆、資料形狀不一 | 中 | 保留 API-059 契約，內部改呼叫新 planner | `docs/architecture/review-2026-12-24.md` §3.2 |

## 11. 開放問題

| # | 問題 | 建議（假設） | 決策者 |
|---|---|---|---|
| Q1 | PRD owner 與各模組負責人是誰？ | — | 組長 |
| Q2 | 成功指標的基準值與目標（§8 TBD）；是否投入埋點 | 先做 M-03、M-06、M-07、M-08 的事件記錄 | PM／組長 |
| Q3 | Gemini 正式環境額度：每會員每日、全站每日上限 | 20／500，超過回 429 `M2_QUOTA_EXCEEDED` | AI 負責人 |
| Q4 | 推薦與比價的 P95 目標、比價快取 TTL | 比價 15 分鐘 TTL | 整合負責人 |
| Q5 | legacy `POST /meal-plans`（API-059）是否改呼叫新 planner？有無外部用戶端依賴舊回應形狀？ | 契約保留、內部換實作 | M6 負責人 |
| Q6 | demo 環境是否要開啟 LLM 與網路食譜（會對外呼叫）？ | 目前傳入後預設關閉；要開再於 `.env` 設定 | 組長 |
| Q7 | 正式 DB 是否已匯入食藥署營養資料？ | 依 `docs/database/nutrition-sources.md` 流程匯入並記錄版本與 hash | 資料／DB 負責人 |
| Q8 | 食材數量要不要成為正式欄位（取代備註「庫存：300克」）？ | V1.3.6 新增欄位，需另版契約 | M3 負責人 |
| Q9 | 忘記密碼信是否改為附重設連結？SMTP 未設定時是否改回 200？ | 附連結；SMTP 檢查移到啟動時 | API 負責人 |
| Q10 | K03：API-062/063 的 Swagger 安全宣告與 runtime 管理者權限不一致，以哪邊為準？ | 保留原 YAML，於展示層註明 | API 負責人 |
| Q11 | 公開上線的第三方資料授權結論 | 逐項列冊並由組長簽核 | 組長 |
| Q12 | 是否支援多人共享同一家庭帳號？ | V1.x 維持非目標 | PM |

---

## 附錄 A 詞彙表

| 詞 | 意義 |
|---|---|
| M1 | 帳號、家庭、通知（含主檔清單 `backend/food_knowledge/domain/reference_lists.py` 的負責範圍） |
| M2 | 拍照辨識入庫（API-021＋photo-intake） |
| M3 | 庫存與效期（API-010～020、效期規則） |
| M4 | 今日推薦、對話找食譜、飲食限制、食譜庫 |
| M5 | 五星評價與個人偏好記憶 |
| M6 | 一週菜單（預算晚餐規劃、報價快取） |
| M7 | 採買清單與賣場比價、買完入庫 |
| 庫存扣抵 | M6 估價時把「仍有效且備註寫了數量的庫存」算成已有，減少要採買的量；**只影響估價與採買清單，不會修改庫存資料**（`backend/meal_planning/application/stock.py`） |
| W1／W2 | 團隊 2026-12 的衝刺週次。W1（約 2026-12-18）：M3、M4 MVP；W2（2026-12-21～24）：M2、M4 食譜庫、M5、M6、M7。是時程代號，不是功能名稱 |
| 原規格 W1～W6 | 原 V1.3.5 需求清單的開發週次：W1 身分與 DB、W2 類別／庫存／廚具、W3 家庭／提醒、W4 AI／料理、W5 整合與文件、W6 驗收。與上一列不同義 |
| Batch 02–16 | Flask→FastAPI Modern 遷移的交付批次；Batch 09 為 2026-12-12 交接基線，Batch 15 為 RC1，Batch 16 為雲端部署。歷史紀錄在 `docs/archive/migration-history/` |
| API-ID（API-001～063） | 原 V1.3.5 契約的端點編號（YAML `x-api-id`），共 60 項有效；API-023～025 已取消、編號保留，不重編 |
| operationId | FastAPI 路由的操作識別碼；原 60 項必須與 YAML 一致，擴充端點不得沿用原值 |
| 擴充端點 | 不在原 60 項、登記於 `scripts/check_structure.py` `EXTENSION_ROUTES` 並記載於 `docs/api_extensions.md` 的端點 |
| 選填欄位擴充 | 原 60 項端點新增的選填欄位（`FIELD_EXTENSIONS`），舊用戶端不帶也不受影響 |
| UI-xxx | 前端頁碼，對應 hash 路由 `#n`（UI-001 登入～UI-023 管理者後台） |
| K01～K15 | 已知問題編號（`docs/operations/known-issues.md`） |
| G01～G12 | 發布門檻編號（`docs/operations/release-gates.md`） |
| T01～T13 | 交接後續任務編號（`docs/archive/handover-2026-12-12/12_後續任務與驗收門檻.md`） |
| demo／verified 報價 | `source_type`。demo 為合成展示價（來源與觀測時間 NULL）；verified 需來源與觀測時間，僅代表觀測紀錄，不保證最新 |
| remaining／depleted | 食材狀態：有剩餘／已用完（不可恢復） |
| batch_source | 庫存批次來源：`confirmed_intake`、`shopping_restock`、`null`（遷移前） |
| expiry_source | 效期來源：`label`（包裝）、`estimated`（M3 估算）、`unknown` |
| 草稿（draft） | M6 未保存的週計畫，以簽章快照回傳前端，30 分鐘有效 |
| AMIS | 農糧署農產品批發行情，M6 缺零售價時的估價來源 |
| 常備調味料（STAPLES） | 視為家中都有、不算缺料的調味料清單（`backend/recipes/domain/rules.py`） |
| 提味食材（AROMATICS） | 蔥薑蒜類；只缺這類的菜不往後排 |

## 附錄 B 需求追溯矩陣

測試檔路徑相對 repo 根。`tests/test_pg_*.py` 需 `FRESHCHEF_PG_TEST=1` 與隔離 PG（5434）。`e2e/browser_workflow.py`、`e2e/browser_fixture.py` 為 Chromium E2E。未列測試者標「無專屬測試」。

| FR | API／端點 | 測試 |
|---|---|---|
| FR-M1-01、02 | API-001～003 | `tests/test_api.py`、`tests/test_pg_workflow.py`、`tests/test_schemas.py` |
| FR-M1-03 | （Limiter） | 無專屬測試 |
| FR-M1-04 | API-004、005 | `tests/test_pg_service_sources.py`、`tests/test_service_integrations.py`（SMTP mock） |
| FR-M1-05、07 | API-006、007、009 | `tests/test_api.py`、`tests/test_pg_workflow.py` |
| FR-M1-06 | API-008 | `tests/test_api.py` |
| FR-M1-08、09 | API-026～029、034、035 | `tests/test_pg_household.py`、`tests/test_household_schemas.py`、`tests/test_api.py` |
| FR-M1-10 | API-022、054 | `tests/test_api.py`、`tests/test_pg_inventory.py` |
| FR-M1-11、12 | API-042～044 | `tests/test_pg_household.py`、`tests/test_api.py`、`e2e/browser_workflow.py` |
| FR-M2-01、03、07 | API-021 | `tests/test_w2_intake_workflow.py`、`tests/test_w2_category_lexicon.py`、`backend/m2/tests/test_delivery.py`、`tests/w2_m2_smoke.py` |
| FR-M2-02 | API-021 | `tests/test_w2_intake_workflow.py`、`backend/m2/tests/test_delivery.py` |
| FR-M2-04、05、06 | `POST /ingredients/photo-intake` | `tests/test_photo_intake.py`、`tests/test_pg_photo_intake.py`、`tests/test_api.py` |
| FR-M2-08 | API-021 | `tests/test_recognition_quota.py`、`tests/test_pg_recognition_quota.py` |
| FR-M2-09 | （前端） | `scripts/check_frontend.py` |
| FR-M3-01～06 | API-010～019 | `tests/test_pg_inventory.py`、`tests/test_inventory_schemas.py`、`tests/test_api.py` |
| FR-M3-07、08 | API-020、API-012 | `tests/test_m3_w2_storage.py`、`tests/test_pg_inventory.py` |
| FR-M3-09 | API-012 notes | `tests/test_weekly.py`（`meal_planning/application/stock.py` 的 `allocate` 扣抵分配；備註文字解析本身無專屬測試） |
| FR-M4-01、02 | API-036 | `tests/test_catalog_recommend.py`、`tests/test_pg_catalog_recommend.py`、`tests/test_pg_main_ingredients.py`、`tests/test_m4_w2.py`、`tests/test_pg_m4_w2.py` |
| FR-M4-03 | API-036、`/recipes/chat` | `tests/test_allergen_meat.py`、`tests/test_synonyms.py`、`tests/test_pg_synonyms.py`、`tests/test_dislike_scope.py`、`tests/test_pg_external_dislikes.py` |
| FR-M4-04 | API-036 | `tests/test_llm_recommend.py`、`tests/test_llm_fallback.py`、`tests/test_pg_llm_refresh.py`、`tests/test_reason_and_dislikes.py` |
| FR-M4-05 | `POST /recipes/chat` | `tests/test_recipe_chat.py`、`tests/test_pg_recipe_chat.py`、`tests/test_chat_mentioned_ingredients.py`、`tests/test_pg_chat_blocked_main.py` |
| FR-M4-06 | `POST /recipes/chat` | `tests/test_diets.py`、`tests/test_pg_diets.py` |
| FR-M4-07 | API-036、037、039 | `tests/test_quantities.py`、`tests/test_pg_quantities.py` |
| FR-M4-08 | `GET /recipe-catalog` | `tests/test_recipe_library.py`、`tests/test_official_recipes.py`、`tests/test_pg_recipe_preferences.py` |
| FR-M4-09 | API-036 | `tests/test_web_recipes.py` |
| FR-M4-10 | API-036 | `tests/test_llm_review_fixes.py`、`tests/test_pg_recipes.py`、`tests/test_recipe_chat.py` |
| FR-M4-11 | API-037～039 | `tests/test_pg_recipes.py`、`tests/test_recipe_schemas.py`、`e2e/browser_workflow.py` |
| FR-M4-12 | API-036 | `tests/test_health_rules.py`、`tests/test_pg_low_oil_salt.py` |
| FR-M4-13 | — | 未做 |
| FR-M5-01、03、04、05 | rating 端點、`/meal-plans/preference-preview` | `tests/test_recipe_preferences.py`、`tests/test_pg_recipe_preferences.py` |
| FR-M5-02 | `PUT /meal-plans/{id}/days/{day}/rating` | `tests/test_pg_meal_plans.py` |
| FR-M6-01～03、05～09 | draft／swap／confirm／history、API-060、061 | `tests/test_weekly.py`、`tests/test_pg_meal_plans.py`、`tests/test_meal_plan_schemas.py`、`e2e/browser_workflow.py` |
| FR-M6-04 | draft（估價） | `tests/test_m6_cache.py`、`tests/test_weekly.py` |
| FR-M6-10 | API-059 | `tests/test_pg_meal_plans.py`、`tests/test_api.py` |
| FR-M7-01、02 | API-030～033、040 | `tests/test_pg_shopping.py`、`tests/test_shopping_schemas.py`、`tests/test_api.py` |
| FR-M7-03 | API-041 | `tests/test_pg_prices.py`、`tests/test_pg_shopping.py` |
| FR-M7-04 | live-prices 兩支 | `tests/test_shopping_live.py`、`tests/test_pg_m7採買與比價.py`、`e2e/m7採買與比價_browser.py` |
| FR-M7-05、06 | restock、repurchase | `tests/test_pg_m7採買與比價.py` |
| FR-M7-07 | CLI | `tests/test_verified_price_rules.py` |
| FR-NU-01～03 | API-053 | `tests/test_pg_nutrition.py`、`tests/test_nutrition_schemas.py`、`tests/test_nutrition_source_report.py` |
| FR-AD-01～03 | API-045～048 | `tests/test_pg_workflow.py`、`tests/test_api.py`、`e2e/browser_workflow.py` |
| FR-AD-04、05 | API-049～052、055～058 | `tests/test_pg_inventory.py`、`tests/test_api.py` |
| FR-AD-06 | API-062、063 | `tests/test_pg_prices.py`、`tests/test_price_admin_schemas.py` |
| FR-AD-07、08 | `/admin/system-status`、`/health*` | `tests/test_observability.py`、`tests/test_docker_deployment.py`、`tests/test_pg_workflow.py` |
| NFR-COMP-01 | 原 60 項＋擴充登記 | `scripts/check_structure.py`（CI `backend` job）、`tests/test_repository_policy.py` |
| NFR-SEC-03、04 | 全域 | `tests/test_http_safety.py`、`tests/test_ai_loopback.py` |
