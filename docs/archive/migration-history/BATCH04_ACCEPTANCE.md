# FreshChef AI V1.3.5 Modern Batch 04｜AI 辨識與料理工作流

此為歷史批次手冊；目前 ZIP 的 API 數量、Postman 與整合功能請以 README 及 Batch 05 為準。

新增 5 支 API，累計 48/60（80% 是原始碼遷移數量，不代表實機通過）。原 29 張表、Alembic 0001、seed 及 60 支 YAML 未改；.env.example 只附加 AI 設定。依 README 升級既有 Modern 專案，不要重建 DB 或重複 seed。

## 1. 本機 AI 設定
預設 AI_ENABLED=0；可正常開啟其他功能，辨識與推薦回 503。若已取得相容模型服務，依 README 填入 AI_BASE_URL、AI_TEXT_MODEL、AI_VISION_MODEL、必要的 AI_API_KEY、最後 AI_ENABLED=1 並重啟後端。外部模型可能計費，應先了解供應商對圖片與飲食限制的處理用途；本專案未綁定特定供應商/模型，也未付費呼叫模型。不能用未取得的模型名稱或假 API key 當作運作保證。

若無模型，仍可先驗證 503、其他模組以及獨立 PG mock 工作流。不要為了 Demo 將假食譜當 AI 正式輸出。

## 2. API 對照
| API | 方法 | 路徑（/api/v1） | 成功 |
|---|---|---|---|
| API-021 | POST | /ingredients/recognize?mode=food/receipt | 200 |
| API-036 | POST | /recipes/recommendations | 200 |
| API-037 | GET | /recipes/{id} | 200 |
| API-038 | POST | /recipes/{id}/complete | 200 |
| API-039 | GET | /recipes/history | 200 |

Swagger http://127.0.0.1:8000/docs 顯示 48 支；原始契約 http://127.0.0.1:8000/openapi.yaml 為 60 支。

## 3. 手動驗收（用測試會員及資料）
- 在家庭頁（/#19）新增測試成員及飲食限制；廚具頁（/#7）標記擁有；庫存登記有標示日期、未過期及有剩餘食材。
- 冰箱點「AI 圖片辨識」（/#5/recognize），選食材／收據及 JPEG/PNG。裁切個資、確認告知後上傳。無 AI 設定應 503；不合法圖片應 415，超過 5 MiB 應 413。啟用相容視覺模型後，確認候選最多三個替代名稱並有信心度，效期可能為 null。選名稱填入新增食材表單，確認實物日期後自行儲存；未保存前不能新增庫存。
- 智慧料理推薦（/#8）：可調整食材、已擁有的廚具、成員、人數（1–12）、推薦數量（1–5）、難度、排除忌口與否、缺料、優先到期。未選成員套用全部，未選食材/廚具代表空選擇；API 若省略兩個欄位則使用全部有效庫存/自有廚具。啟用文字模型後才會生成。
- 推薦結果顯示可用食材（不代表份量足夠）；任何已過期、效期未知、已用完、已刪除食材不當作有效庫存，模型提供的廚具 ID 要是本人擁有且啟用。不應有不符合指定難度或明確過敏衝突的食譜；未符合回空陣列，而非假資料。模型的料理內容、隱藏過敏成分及食用安全仍需人工確認。
- 點「查看料理」取得已儲存食譜（/#10/食譜ID），顯示食材、廚具、步驟、警語與缺料。圖片目前使用圖示，未實作 AI 料理圖片；缺料採買下一批。
- 料理完成（/#11/食譜ID）：每筆本次使用食材選「有剩餘／已用完」，沒使用保持「未使用」，至少確認一筆。送出前請確認，更新庫存且寫入料理日記。不得選他人食材、過期、未知日期或已用完。任一失敗整筆回滾。料理會再檢查全部家庭過敏。
- 同 UUID 和相同確認內容重送應回同 cooking_id（陣列排序不同亦可）；不同內容應 409。前端若結果未確認，保留相同 UUID＋內容於該會員分頁 sessionStorage；若關閉分頁可能無法保留，應先查料理日記避免重複。請不要隨意放棄未確認請求。
- 日記（/#21）：每次成功料理一筆，依完成時間倒序；原契約回 Recipe，未回完成時間與歷史 ID，不自行新增欄位。登出並換帳號確認無法存取他人食譜與歷史。

## 4. 自動化驗收
在根目錄：
```powershell
uv run python scripts/check_structure.py
uv run python -m unittest discover -s tests -p "test*schemas.py"
uv run python scripts/check_frontend.py
uv run pytest -q
```
在獨立 5434/freshchef_test 資料庫（依 MIGRATION_PLAN.md 第 4 節，不要使用開發 DB）：
```powershell
uv run pytest -q tests/test_pg_recipes.py
```
獨立測試建立隨機臨時帳號，檢查辨識不自動入庫、AI 停用 503、錯誤圖片格式、會員隔離、過敏與廚具過濾、無符合回空陣列、完成交易回滾、相同 UUID 重送、使用明細與日記。這裡刻意使用測試替身，**不會發送資料給外部 AI**，不能當真實模型驗收。成功才記錄 API 功能已實機驗證。實際外部模型須另以無個資測試圖及資料人工驗證。

Postman 匯入 postman/FreshChef_Modern_Batch04.postman_collection.json，填測試帳密、日期，登入後逐項 Send；辨識須手動選檔，推薦成功會設定第一筆 recipe_id（空清單會清除）。完成之前確認 recipe_id、ingredient_id、completion_request_id（需新 UUID，同請求重送保持不變）。切勿整批 Runner：包含真實外部 AI 費用、刪除、改密碼、庫存異動及登出。勿儲存真實帳密、token 或 API key。

## 5. 交付驗證與後續
本環境靜態 5/5、Python 43/43、前端純邏輯 14/14、Python/TS 語法通過；uv/npm 離線依賴不齊，未實際執行 PostgreSQL、FastAPI TestClient、tsc/Vite build、瀏覽器、Postman、外部 AI 或 GitHub CI。模型可用性、資料安全/隱藏過敏原、真實辨識正確率及 RWD 皆需後續正式測試。下一批 Batch 05 採買清單與比價，並接上推薦缺料。
