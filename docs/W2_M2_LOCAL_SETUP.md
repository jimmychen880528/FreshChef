# FreshChef M2 本機啟動

使用團隊完整專案與既有 Compose 啟動方式。M2 的遷移接續 M5 0008，包括分類 0009 與入庫 0010。

1. 複製 .env.example 為 .env，依團隊規範設定 PostgreSQL 密碼與 JWT 密鑰。
2. 在服務端 .env 填寫自己的 GEMINI_API_KEY 和 Google 專案可用的 M2_GEMINI_MODEL。任一留白時，網站可啟動，M2 停用。
   網路食譜仍讀 GEMINI_MODEL，推薦對話仍讀 GEMINI_LLM_MODEL。三個模型設定各自獨立，共用服務端 Gemini Key。
3. 在新環境建立 instance/avatars，然後建置並啟動。未初始化的本機測試庫需執行既有開發 seed，才能取得五類及其他主檔。正式資料庫的主檔由團隊部署程序管理。

```powershell
New-Item -ItemType Directory -Force instance/avatars
docker compose -f compose.yaml -f compose.full.yaml up -d --build --wait
docker compose -f compose.yaml -f compose.full.yaml exec api python -m scripts.seed
```

改 Key 或模型後執行：

```powershell
docker compose -f compose.yaml -f compose.full.yaml up -d --no-deps --force-recreate api
```

API-021 使用會員 Bearer、multipart file 和 consent=1，mode 為 food 或 receipt。兩種模式維持 name、alternatives、category、expiry_date、storage_method、shelf_life。批次入庫另用 photo-intake，每批最多六筆。詳見 W2_M2_API.yaml 與 W2_PHOTO_INTAKE_API.yaml。

正式路由由 Google 專案處理額度，保留會員認證、外送同意、圖片驗證、供應商錯誤處理及無自動重送。此部署無需研究帳本或模型定價檔。
