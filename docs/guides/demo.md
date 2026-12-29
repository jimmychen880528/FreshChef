# Batch 15｜期末 DEMO 展示指南

## 1. 獨立展示模式與真實資料模式

| 項目 | 平常開發／真實資料 | 期末獨立 demo |
|---|---|---|
| Compose | compose.yaml + compose.full.yaml | compose.demo.yaml（單獨） |
| project | 原 freshchef-modern 或原自訂 | freshchef-modern-demo |
| DB | 原 freshchef | freshchef_demo |
| PostgreSQL volume | 原 pg_data | demo_pg（不發布主機 DB port） |
| 頭像 | 原 host bind | demo_avatars named volume |
| 前台 | 5173 | 15174 |
| API | 8000 | 18001 |
| 外部 AI/SMTP | 依自己授權設定 | 強制停用／空設定 |

展示使用真正 FastAPI、PostgreSQL、Vite/Nginx 及業務 API；**無 fake AI 成功結果、無內建帳密、無真實會員資料**。Seed 中價格均為合成展示價，尚未觀測，不能當作賣場即時報價。沒有匯入官方營養資料時營養模組明確不可用。實際 Docker demo 在本開發環境尚未運行，請於上台前先驗收。

## 2. Windows 啟動獨立 demo

在根目錄開啟 Docker Desktop。第一次由程式產生僅屬 demo 的 DB 密碼及 JWT，寫入忽略 Git 的 .local-data/demo.env，不印出或覆寫原檔：

```powershell
uv run --no-project --python 3.12 python scripts/demo_environment.py
docker context show
```

必須使用本機 Docker Desktop，勿選遠端 Docker context。若曾手動設定 demo 變數，先避免它們覆蓋檔案中的值；這只是清除本次終端環境，不刪檔案。
```powershell
Remove-Item Env:FRESHCHEF_DEMO_DB_PASSWORD -ErrorAction SilentlyContinue
Remove-Item Env:FRESHCHEF_DEMO_JWT_SECRET -ErrorAction SilentlyContinue
docker compose --env-file .local-data/demo.env -p freshchef-modern-demo -f compose.demo.yaml config --quiet
docker compose --env-file .local-data/demo.env -p freshchef-modern-demo -f compose.demo.yaml up -d --build
docker compose --env-file .local-data/demo.env -p freshchef-modern-demo -f compose.demo.yaml ps -a
```

不要把此檔和正式 compose 疊加。若 15174/18001 已被占用，排查占用後再啟動；不用停原 DB。postgres/api/web 應 healthy；migrate/avatar_init 正常完成後退出。初始化檢查實際 DB、角色及 major，才允許執行 migration/seed。初次 build 需要安裝映像及鎖版依賴的網路。因維護 demo 資料保留 named volume，下一次沿用相同 demo.env。

- 前台 http://127.0.0.1:15174/
- 後台 http://127.0.0.1:15174/admin.html
- Swagger http://127.0.0.1:15174/docs
- 健康檢查 http://127.0.0.1:15174/api/v1/health/ready

第一次建立專用管理者（自己選名稱與至少 12 字元密碼，不是 demo/demo）：

```powershell
docker compose --env-file .local-data/demo.env -p freshchef-modern-demo -f compose.demo.yaml exec api python scripts/create_admin.py
uv run --locked python scripts/release_acceptance.py --profile live --base http://127.0.0.1:15174
```

前台自行註冊「展示會員」，使用虛構的 example.test 或 example.invalid Email、專用密碼；不得使用真實姓名、電話、過敏史、照片或真實帳密。主任意重複展示時不需重新 seed/create_admin。停止 demo（保留 DB 與照片）：

```powershell
docker compose --env-file .local-data/demo.env -p freshchef-modern-demo -f compose.demo.yaml stop
```

避免 down -v、刪除或換密碼使資料遺失；清除展示資料需由組長另作決定。公開網際網路部署不在範圍，本 demo 僅綁定 localhost。

## 3. 建議 8～10 分鐘展示流程（使用實際演示資料）

| 時間 | 操作 | 要展示的亮點／限制 |
|---|---|---|
| 0:00–1:00 | 開前台、註冊/登入虛構會員、首頁 | 真實帳號與角色、儀表板 |
| 1:00–2:30 | 我的冰箱：手動新增 10 顆雞蛋、500 克牛番茄，將效期設為明天，冰箱篩選 | 日期依台北今日填寫，保留庫存/效期；圖片辨識選配外部 AI |
| 2:30–3:30 | 效期通知中心查看、標已讀；我的廚具勾炒鍋、平底鍋等 | 站內提醒與使用者主檔 |
| 3:30–4:30 | 家庭成員管理：使用虛構姓名、示範用人數及忌口設定 | 資料隔離、飲食限制；不保證過敏安全 |
| 4:30–5:30 | 採買清單新增缺料、比價查雞蛋並比較整包價格 | 清單與庫存分離；**展示價格非即時** |
| 5:30–7:00 | 一週食譜規劃（選定人數與預算、包含候選需要的廚具；可先試較寬鬆預算如 NT$2,500） | 固定候選的週晚餐規劃、轉採買；不可行會返回 422/無可行方案，不造成功資料 |
| 7:00–8:30 | 管理者後台、分類/廚具、展示報價、操作稽核、系統運行狀態 | 管理者獨立 session、真實運行監控 |
| 8:30–10:00 | Swagger 摘要與 DB ERD、展示技術架構、說明 AI/資料來源限制與下一版 | 60 原契約、29 業務表、現有選配服務及待驗門檻 |

實際時間由組員試走調整；表中是操作建議，不宣稱每次都產生相同紀錄。上台前預先完整走一次流程，記下 request ID，若遇未設定的 AI/SMTP/營養，說明系統如何安全回應 503/設定錯誤，不臨時只靠假資料。另有 Batch 12 的 fixture profile 供自動測試，並非真正式服務，不能拿 fixture 當實際 AI 準確率證明。

## 4. 若要展示真正 AI

獨立 demo stack 故意停用 AI，不能透過原 .env 偷偷啟用。另在**專用開發測試環境**依 Batch 09 設定有權限的供應商，確認費用、圖片/食材/飲食限制傳輸與資料用途，使用合成資料進行實際探測；不得在公開簡報顯示 key。可用預先驗收、已標記的合成測試截圖補充；若未通過，誠實說明 API 有實作但是 AI 服務待驗，UI-022 Q 版仍未在 V1.3.5 契約範圍。
