# FreshChef V1.3.4 本機開發版
三個終端機從根目錄啟動。Windows PowerShell：
1. cd shared_api；uv venv；uv pip install -r requirements.txt；執行 `uv run --no-sync python app.py`。
2. cd frontend；python -m http.server 8000 --bind 127.0.0.1
3. cd admin；python -m http.server 8001 --bind 127.0.0.1
前台 http://127.0.0.1:8000；後台 http://127.0.0.1:8001；管理者預設帳號 demo、密碼 demo，不需設定環境變數。若已有 FRESHCHEF_ADMIN 或 FRESHCHEF_ADMIN_PASSWORD 環境變數，會覆蓋預設值。僅限本機展示。
新會員及操作紀錄、類別存於 SQLite freshchef.sqlite3，密碼雜湊，不回傳密碼。管理者 token 僅存於記憶體，重啟或重新整理後需重新登入。操作紀錄含登入成功/失敗、登出、查看會員、類別異動，最新500筆。舊會員不自動移轉；庫存仍為本機展示，會員登入尚無正式 session，忘記密碼暫停等待安全驗證。僅供本機測試，不可公開部署；正式版需 MySQL、會員 session、管理者權限、token 到期、限流、HTTPS、稽核保存政策。不要提交 SQLite 資料檔或密碼。

## V1.3.2
庫存改為 stock_status（remaining/depleted），舊本機資料載入時依 q 轉換並移除 q/unit，下次儲存生效。已用完可在我的食材切換狀態查詢或恢復；不列入提醒及推薦。料理難度 all/easy/medium/hard，固定食譜規則展示，非 LLM。料理完成逐批確認狀態，不扣數量；食譜建議用量保留。食材齊全率僅表示種類存在。API/後台與 V1.3.1 相同，正式庫存與推薦 API 仍待開發。

## V1.3.3 營養資訊
從 https://data.gov.tw/dataset/8543 下載食藥署 CSV（或含單一 CSV 的 ZIP），放到本機後，在 shared_api 執行 `uv run --no-sync python nutrition.py "下載檔案完整路徑"`，再啟動 API。前台食材卡片點營養資訊，可查詢及選擇官方樣品。每100克含量，缺值不當作零。未匯入時顯示提示，不使用假資料。分析項及單位對照須以實際下載版本驗證。公開唯讀端點 GET /api/v1/nutrition?q=雞蛋；回傳 items、source、basis_g；400 無效查詢、503 未匯入。正式 MySQL 遷移由團隊處理。

## V1.3.4
食材保存方式 storage：refrigerated 冷藏、frozen 冷凍、room_temperature 常溫。舊資料未設定時顯示未設定，編輯時必選；展示初始食材預設冷藏。保存方式不自動推算效期。廚具主檔由後台管理，GET /api/v1/tool-catalog 公開讀取，PUT 同路徑需管理者 token，body {"tools":["炒鍋"]}，SQLite config 儲存及記錄異動。前台僅勾選及篩選，個人選擇仍在 localStorage；重新整理或切換視窗同步。刪除/更名後舊名稱不計入可用廚具；若重新新增同名可能恢復舊勾選。固定食譜以名稱比對，更名須同步調整食譜。正式版建議使用穩定 ID 與 MySQL。營養功能保留，仍需官方資料匯入。
