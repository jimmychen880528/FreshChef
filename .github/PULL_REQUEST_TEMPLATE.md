## 變更目的
- Issue：
- 原 API／UI 編號：
- 影響範圍：

## 驗收證據
- [ ] 鎖檔與 pyproject／package.json 一致；沒有私自更新另一位組員的依賴
- [ ] python scripts/check_repository.py --require-locks --require-git
- [ ] uv run --locked pytest -q（標註預期 skip；隔離 PG 完整測試由 CI 驗）
- [ ] uv run --locked python scripts/check_structure.py
- [ ] frontend npm ci、npm run build
- [ ] 權限、跨會員資料、失敗情境及截圖（脫敏）
- [ ] DB migration、備份與復原（如適用）
- [ ] 原契約/schema 保留；若需更改已取得組長批准
- [ ] 未提交 .env、金鑰、真實資料、備份或套件

### 執行結果（PASS / FAIL / SKIP）
請附 commit、環境、測試結果、失敗原因、待驗項目（勿貼 secret）。

### 回退及風險
描述回退方式；若變更 DB schema，不使用破壞性回退。
