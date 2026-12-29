# Batch 13｜系統安全、資料備份及隔離還原

適用 FreshChef AI V1.3.5 Modern、Windows VS Code PowerShell、Docker Desktop + PostgreSQL 16。保留原 60 項 API 路徑與編號、OpenAPI YAML、29 業務表、Alembic 0001、兩份鎖檔及十二份交接文件。不需要清空原資料庫或重新建立會員。

## 1. 安全措施與範圍

| 項目 | 原本／本批 |
|---|---|
| 身分驗證 | 原 JWT、資料庫 session 撤銷、會員與管理者角色分離；保留 |
| SQL 操作 | 原 SQLAlchemy/Psycopg、原帳號資料隔離；保留 |
| 登入 | 原登入速率限制、密碼 hash、管理員建立工具；保留 |
| 上傳 | 原 5 MiB 影像檢查、JPEG/PNG 重編碼；拒絕非正常頭像檔 |
| 請求大小 | FastAPI ASGI 在 API POST/PUT/PATCH/DELETE 解析前最多 8 MiB，超過 413，無效長度 400；Nginx 亦限制 8 MiB、回傳 JSON 413 |
| 瀏覽器 | 保留 no-store/nosniff/frame/referrer header；增加 Permissions-Policy；正式 Nginx 靜態頁加 CSP，同源 API、圖片與腳本（允許必要 inline CSS），不禁止 camera |
| Nginx | 增加 header/body 讀取逾時；Swagger 代理不套用靜態頁 CSP，避免 CDN 載入失敗 |
| 備份 | PostgreSQL custom archive + DB 關聯頭像 + SHA-256/筆數 manifest |
| 還原 | 專用 container/volume、無網路及主機 port，限定空白 DB，完成後撤銷還原的 session 與 reset token |
| 版控 | backups/、instance/、.env、暫存備份等不得提交 |

8 MiB 是單一 API 請求的上限（非整個伺服器的全域記憶體限制）；影像檔案仍為原 5 MiB。請求大小限制不取代限流、反向代理、TLS 或正式部署的安全防護。Vite 開發伺服器不套用 Nginx CSP。尚未進行真實 Nginx/Chromium 驗證、滲透測試、全依賴 CVE 或完整資安稽核。不把此版本宣稱為可直接公開上網的正式安全環境。

## 2. 開啟升級版本

1. 新資料夾解壓 Batch 13，VS Code 開啟專案根目錄（能看到 compose.yaml）。
2. 原 .env、原 Compose project name、原 PostgreSQL volume、原頭像目錄需沿用。若換資料夾，複製原頭像檔和自己的 .env；不要將 .env 傳到 GitHub。
3. 原 Uvicorn/Vite 若執行中請先 Ctrl+C。開啟 Docker Desktop。

```powershell
docker compose ls
docker compose -f compose.yaml -f compose.full.yaml ps -a
```

依 Batch 11 指南啟動：`docker compose -f compose.yaml -f compose.full.yaml up -d --build`。
前台 http://127.0.0.1:5173/、後台 http://127.0.0.1:5173/admin.html、Swagger http://127.0.0.1:5173/docs。開發模式仍可使用原 uv + Vite。若不是預設 project，所有指令加同一個 `-p 原名稱`；勿建立新的 DB 來假裝沿用原資料。

## 3. 建立備份（預設 freshchef-modern）

冷備份會暫停 API 與網站，避免資料庫與頭像不同步。請安排停機。關閉自己啟動的 Uvicorn、Vite、資料庫管理工具、背景排程與其他會連到資料庫的程式；PostgreSQL 本身保持執行。勿在備份期間重新啟動寫入者或手動修改任何檔案。不要使用 down -v。

```powershell
$source = "freshchef-modern"
docker compose -p $source -f compose.yaml -f compose.full.yaml stop web api
docker compose -p $source -f compose.yaml ps postgres
New-Item -ItemType Directory -Force backups
$stamp = Get-Date -Format yyyyMMdd-HHmmss
$backup = "backups/$stamp"
```

確認正確頭像目錄：預設為 instance/avatars，若 .env 使用 AVATAR_DIRECTORY 或 Docker bind 另設 DOCKER_AVATAR_HOST_DIRECTORY，必須選擇實際已有的目錄，不可猜測或拿空資料夾代替。只有已確認 DB 無任何頭像時，才可建立空目錄。檔名及 URL 必須符合原 API 產生格式。工具只支援 baseline PostgreSQL 16、freshchef DB 及標準 Compose named volume `<project>_pg_data`；自訂 external volume、遠端 Docker、不同 migration 不會假裝備份成功。

```powershell
uv run --no-project --python 3.12 python scripts/backup_restore.py backup --source-project $source --avatars "instance/avatars" --output $backup --confirm-quiesced
```

看到 PASS 代表工具完成資料庫 dump、archive 目錄檢查、頭像複製及 manifest 檔案核對；非真實還原驗證。若 FAIL，請核對 project、資料庫與頭像位置、剩餘磁碟空間、資料庫連線是否已停止。請勿為了備份修改原表或移除會員。工具不輸出 SQL stderr 避免敏感資訊出現在紀錄中。

```text
backups/20261212-153000/  # 實際名稱由本機時間決定
├── database.dump
├── avatars/             # 僅目前 DB 有關聯的正常 JPEG
└── manifest.json        # baseline、筆數、檔名、大小、SHA-256
```

```powershell
uv run --no-project --python 3.12 python scripts/backup_restore.py verify --backup $backup
docker compose -p $source -f compose.yaml -f compose.full.yaml up -d
```

若原本使用本機 uv/Vite，而非全容器部署，請回到原啟動方式，不要另開重複服務。即使備份失敗，也可在確認沒有備份程序執行後恢復原服務。

備份不會刪除孤立頭像、不備份 .env、外部 SMTP/AI 密鑰、node_modules 或辨識原始照片（原契約未保存這類照片）。備份含真實個資、密碼 hash、session hash 等敏感資料，**沒有自動加密**。應在權限受限且已加密的本機磁碟操作，另保留加密的離線／異地副本。不要上傳公開雲端、GitHub 或用聊天傳送 DB 備份。checksum 僅核對完整性，不能證明來源或阻止蓄意竄改。操作期間避免其他本機程序改動目錄；工具的 row count 和頭像清單不能證明所有欄位在並發寫入下都未變化。

## 4. 隔離還原演練（不覆蓋來源 PostgreSQL）

只還原自己備份的可信 archive。pg_restore 可執行 archive 內的 SQL；絕不使用陌生或外部來源 dump。新還原容器無公開 port、無網路、無 host bind；保留自己的獨立 volume。來源正常 DB 不需要停止。演練會增額使用磁碟（備份、暫存及還原資料），確認空間足夠。

```powershell
# 若重新開終端機，先重新設定 $backup 為自己的實際備份目錄。
uv run --no-project --python 3.12 python scripts/backup_restore.py verify --backup $backup
$secure = Read-Host "請輸入獨立還原 DB 密碼（不要使用原 DB 密碼）" -AsSecureString
$env:FRESHCHEF_RESTORE_PASSWORD = [System.Net.NetworkCredential]::new("",$secure).Password
Remove-Variable secure
$rp = "freshchef-modern-restore-" + (Get-Date -Format yyyyMMddHHmmss)
docker compose -p $rp -f compose.restore.yaml up -d --wait
docker compose -p $rp -f compose.restore.yaml ps
$restored = "backups/$rp-avatars"
uv run --no-project --python 3.12 python scripts/backup_restore.py restore --restore-project $rp --backup $backup --avatars-output $restored --confirm-trusted-backup
```

- 不可使用原 project 或已存在資料表的 restore DB；不執行 --clean / --create。
- 工具確認容器標籤、volume、無網路／port 以及 DB 名稱、角色、PostgreSQL 版本。archive 使用單一交易、忽略來源 owner/權限、遇錯即停止。這不是跨 DB + 檔案系統的原子交易。
- 驗證實際資料庫全部 public 表（0001 基線 29 張不可缺，0002 以後 migration 新增的表如 recipe_catalog 一併納入，另含 Alembic 版本表）、migration revision（備份來源必須等於 alembic head；還原後必須等於 manifest 記錄的 revision）、各表筆數與頭像清單；還原後撤銷 user_sessions、admin_sessions、password_resets 全部未撤銷 token，檢查 active count 為 0。帳號資料保留，但舊登入和重設憑證不可直接再使用。
- 頭像只輸出到不存在的新目錄。若 DB 還原成功後其他步驟失敗，保留隔離 DB，不會修改來源；調查並另用新 project 重做。勿嘗試以手動刪表繞過空白檢查。
- PASS 是隔離資料完整性演練，不代表整套 API/前端已在還原環境成功啟動。

演練完成後可先停止隔離容器、保留資料：

```powershell
docker compose -p $rp -f compose.restore.yaml stop
Remove-Item Env:FRESHCHEF_RESTORE_PASSWORD
```

不用手動清空容器或刪除 volume。保留演練 project 名稱及獨立密碼於自己的安全位置。實際災難復原切換到新的服務網路、資料庫帳權、JWT/外部服務密鑰、原頭像 base URL、檔案 ACL 與完整 E2E，必須另行核對；本工具不提供覆蓋正式 DB 或直接公開還原 DB 的操作。

## 5. 驗收清單與日後任務

| 項目 | 狀態／後續 |
|---|---|
| 檔案完整性、異常 manifest、錯誤路徑、同名輸出、非空 DB 拒絕 | 單元測試（合成 archive，無真實 PostgreSQL） |
| API 請求大小與 response envelope | ASGI 單元測試 |
| PostgreSQL 實際 dump/restore、頭像比對、重複還原拒絕 | GitHub Actions 新增 backup-restore job，需在 hosted runner 執行 |
| 正式 Nginx CSP 相容、15 瀏覽器案例 | 尚未實機驗證 |
| 使用者原有真實資料備份及還原 | 必須由使用者在本機驗收；本批未取得／修改任何真實資料 |
| 備份頻率 | 建議每次升級或資料匯入前、開發結束後；依實際資料重要性決定 |
| 備份保留／異地加密 | 由操作者保管並核對可讀取性，不自動刪除舊備份 |
| 目標 RPO/RTO | 尚未實測，不承諾損失時間或恢復速度；至少每月演練並記錄 |
| 正式環境 TLS、權限最小化、分離 migration 帳號、秘密管理、持續監控、WAL/PITR、定期弱點掃描 | 後續專項，不在此批假設完成 |

## 6. 技術參考

- PostgreSQL 16 pg_dump：https://www.postgresql.org/docs/16/app-pgdump.html
- PostgreSQL 16 pg_restore：https://www.postgresql.org/docs/16/app-pgrestore.html
- Docker Compose exec：https://docs.docker.com/reference/cli/docker/compose/exec/

本工具使用明確已核對的 container ID 與無 TTY 的 docker exec -i（二進位資料由 Python 檔案 handle 傳遞），避免 Windows PowerShell 文本重導向破壞 archive。完整備份仍需由可信操作者獨立保存與實際還原驗證。
