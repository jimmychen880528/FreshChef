# Batch 16｜GitHub Pages 與雲端部署（待實機驗收）

本版延續 Batch 15 RC1；不修改原 60 項 API YAML、29 張業務表、seed 或 migration。部署設定不等於已上線。

## 1. GitHub
先備份舊版分支，將本 ZIP 解壓後的專案根目錄提交至升級分支，PR 合併 main。保留 .github、鎖檔及 .env.example；勿提交 .env、真實資料、密碼。Pages 的可見性與 Repository 私人設定不一定相同，先確認帳號方案及公開展示是否獲團隊同意。不要在公開 Pages 使用真實個資。

## 2. 雲端後端與 DB（Render / Railway 等支援 Docker 的服務）
建立獨立 PostgreSQL 16 資料庫，勿使用原開發 DB。建立 Docker web service，根目錄為 repository 根，Dockerfile 路徑 deploy/cloud.Dockerfile。使用單一 API instance，平台 HTTPS ingress，健康檢查 /api/v1/health。先確認平台費用、持久磁碟與 DB TLS 設定；本版未建立任何付費資源。設定下列服務端環境變數：

| 變數 | 設定 |
|---|---|
| POSTGRES_HOST / PORT / DB / USER / PASSWORD | 各自使用平台提供的實際連線值，PORT 通常 5432 |
| POSTGRES_SSLMODE | 優先 verify-full，依供應商配置可信 CA；require 僅加密不驗證主機身分 |
| JWT_SECRET_KEY | 隨機至少 32 bytes，僅服務端保存 |
| FRESHCHEF_PAGES_ORIGIN | https://你的帳號.github.io（不可含 repository 路徑） |
| AVATAR_PUBLIC_BASE_URL | 後端 HTTPS origin，無尾斜線 |
| AVATAR_DIRECTORY | 平台可寫持久磁碟內的目錄，UID 10001 可寫 |
| AI_ENABLED | 0，確認供應商與費用後才啟用 |

PORT 由平台設定。啟動自動 migration；僅在新 DB 執行，勿直接套用至舊 MySQL。透過平台 shell 執行 `python scripts/seed.py`（含明確標記的展示報價）與 `python scripts/create_admin.py`。沒有持久磁碟時頭像可能在重新部署後遺失。先確認 HTTPS /api/v1/health 成功，再發布前端。

## 3. Pages
Settings → Pages → Source: GitHub Actions。Settings → Secrets and variables → Actions → Variables 新增 VITE_API_ORIGIN，值為後端 HTTPS origin（不是 secret，會公開於前端）。Actions → FreshChef Pages → Run workflow → main。刻意採手動發布，避免未經同意公開；日後可經團隊同意增加 push trigger。部署完成使用 Actions 提供的實際網址，後台在同一目錄 admin.html。不要把 API key 或 DB 密碼放進 VITE_ 變數。

## 4. 驗收
確認兩頁及圖片在 repository 子路徑可載入、CORS 預檢僅允許設定 origin、登入與會員隔離、頭像、庫存、管理者權限、AI 未配置時正確錯誤。GitHub Pages 同 origin 下其他 repository 頁面可能共享瀏覽器儲存空間；正式用途建議專用網域或同源部署。CORS 不是存取控制，API 仍需 JWT。保留原本本機 Compose 流程，不設定 VITE_API_ORIGIN 即使用原代理。

## 5. 本次限制
未執行遠端部署、Docker 或 PostgreSQL；npm 離線快取缺少 Vite，完整前端編譯待驗。雲端設定為通用 Docker 方案，平台特定 UI、方案與磁碟須自行確認。原 Batch 15 驗收證據屬歷史結果，不代表 Batch 16 通過。
