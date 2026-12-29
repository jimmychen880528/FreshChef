# Batch 12｜原 60 項 API 端到端驗收追蹤清單

依原 V1.3.5 YAML 自動列出；API-023～025 已依原契約取消，API-054～063 依原規格保留。以下欄位表示本批瀏覽器腳本的**設計覆蓋**，並非實機通過。所有 60 項實機瀏覽器結果均尚待驗。未納入本批自動瀏覽器流程的端點可依原 Postman collection、Swagger 或既有 PostgreSQL pytest 分開驗收。

本批腳本計劃觸及 37 / 60 項 API（含正負向、畫面自動讀取或直接 HTTP 驗證）；其餘 23 項不宣稱瀏覽器覆蓋。

| 原編號 | 方法 | 路徑（/api/v1 下） | 原功能 | 設計瀏覽器案例 | 真實瀏覽器/PG |
|---|---|---|---|---|---|
| API-001 | POST | `/auth/register` | 註冊 | 01,12 | 待驗 |
| API-002 | POST | `/auth/login` | 登入 | 01,12 | 待驗 |
| API-003 | POST | `/auth/logout` | 登出 | 14 | 待驗 |
| API-004 | POST | `/auth/forgot-password` | 申請重設密碼 | 另行驗收 | 待驗 |
| API-005 | POST | `/auth/reset-password` | 重設密碼 | 另行驗收 | 待驗 |
| API-006 | GET | `/users/me` | 取得個人資料 | 01,12–14 | 待驗 |
| API-007 | PATCH | `/users/me` | 更新個人資料 | 另行驗收 | 待驗 |
| API-008 | POST | `/users/me/avatar` | 上傳頭像 | 另行驗收 | 待驗 |
| API-009 | PATCH | `/users/me/password` | 修改密碼 | 另行驗收 | 待驗 |
| API-010 | GET | `/dashboard` | 取得儀表板 | 01,12,15 | 待驗 |
| API-011 | GET | `/ingredients` | 取得食材清單 | 02–03,06–08,11–12 | 待驗 |
| API-012 | POST | `/ingredients` | 新增食材 | 03 | 待驗 |
| API-013 | GET | `/ingredients/{id}` | 取得單筆食材 | 03,06,12 | 待驗 |
| API-014 | PATCH | `/ingredients/{id}` | 修改食材 | 03 | 待驗 |
| API-015 | DELETE | `/ingredients/{id}` | 刪除食材 | 另行驗收 | 待驗 |
| API-016 | POST | `/ingredients/{id}/consume` | 更新食材使用狀態 | 另行驗收 | 待驗 |
| API-017 | GET | `/ingredients/expiring` | 查詢即將到期食材 | 另行驗收 | 待驗 |
| API-018 | GET | `/ingredients/categories` | 取得食材分類 | 03 | 待驗 |
| API-019 | GET | `/ingredients/catalog` | 搜尋食材品種字典 | 另行驗收 | 待驗 |
| API-020 | POST | `/ingredients/estimate-expiry` | 估算保存期限 | 另行驗收 | 待驗 |
| API-021 | POST | `/ingredients/recognize` | 辨識食材或收據 | 02 | 待驗 |
| API-022 | GET | `/kitchenware` | 取得廚具清單 | 05,11 | 待驗 |
| API-026 | GET | `/family/members` | 取得家庭成員清單 | 05–06 | 待驗 |
| API-027 | POST | `/family/members` | 新增家庭成員 | 05 | 待驗 |
| API-028 | PATCH | `/family/members/{id}` | 修改家庭成員 | 另行驗收 | 待驗 |
| API-029 | DELETE | `/family/members/{id}` | 刪除家庭成員 | 另行驗收 | 待驗 |
| API-030 | GET | `/shopping/items` | 取得採買項目清單 | 07,11–12 | 待驗 |
| API-031 | POST | `/shopping/items` | 新增採買項目 | 另行驗收 | 待驗 |
| API-032 | PATCH | `/shopping/items/{id}` | 修改採買項目 | 07,12 | 待驗 |
| API-033 | DELETE | `/shopping/items/{id}` | 刪除採買項目 | 另行驗收 | 待驗 |
| API-034 | GET | `/family/settings` | 取得家庭人數設定 | 01,05–06,11 | 待驗 |
| API-035 | PUT | `/family/settings` | 更新家庭人數設定 | 05 | 待驗 |
| API-036 | POST | `/recipes/recommendations` | AI 料理推薦 | 06 | 待驗 |
| API-037 | GET | `/recipes/{id}` | 取得料理詳細步驟 | 06,08,12 | 待驗 |
| API-038 | POST | `/recipes/{id}/complete` | 完成料理並更新食材狀態 | 08 | 待驗 |
| API-039 | GET | `/recipes/history` | 取得料理紀錄 | 08,12 | 待驗 |
| API-040 | POST | `/shopping/from-recipe` | 將缺少食材加入採買清單 | 07 | 待驗 |
| API-041 | GET | `/shopping/prices` | 查詢賣場價格 | 10 | 待驗 |
| API-042 | GET | `/notifications` | 取得到期提醒 | 04 | 待驗 |
| API-043 | PATCH | `/notifications/{id}` | 更新通知已讀狀態 | 另行驗收 | 待驗 |
| API-044 | POST | `/notifications/read-all` | 全部標記已讀 | 04 | 待驗 |
| API-045 | POST | `/admin/login` | 管理者登入 | 13 | 待驗 |
| API-046 | POST | `/admin/logout` | 管理者登出 | 13 | 待驗 |
| API-047 | GET | `/admin/members` | 查詢註冊會員 | 12–13 | 待驗 |
| API-048 | GET | `/admin/logs` | 查詢管理者操作紀錄 | 13 | 待驗 |
| API-049 | GET | `/admin/categories` | 查詢全部類別 | 13 | 待驗 |
| API-050 | POST | `/admin/categories` | 新增類別 | 13 | 待驗 |
| API-051 | PATCH | `/admin/categories/{id}` | 修改或停用類別 | 另行驗收 | 待驗 |
| API-052 | DELETE | `/admin/categories/{id}` | 停用類別 | 另行驗收 | 待驗 |
| API-053 | GET | `/nutrition` | 查詢食材營養資訊 | 09 | 待驗 |
| API-054 | PUT | `/kitchenware/{id}/ownership` | 前台勾選／取消擁有廚具 | 05,11 | 待驗 |
| API-055 | GET | `/admin/tools` | 查詢廚具主檔 | 另行驗收 | 待驗 |
| API-056 | POST | `/admin/tools` | 新增廚具 | 另行驗收 | 待驗 |
| API-057 | PATCH | `/admin/tools/{id}` | 修改廚具 | 另行驗收 | 待驗 |
| API-058 | DELETE | `/admin/tools/{id}` | 停用廚具 | 另行驗收 | 待驗 |
| API-059 | POST | `/meal-plans` | 產生並保存一週預算晚餐食譜 | 11 | 待驗 |
| API-060 | GET | `/meal-plans/{id}` | 取得已保存一週食譜 | 11–12 | 待驗 |
| API-061 | POST | `/meal-plans/{id}/shopping` | 週食譜加入採買清單 | 11 | 待驗 |
| API-062 | GET | `/admin/price-offers` | 管理者讀取報價 | 另行驗收 | 待驗 |
| API-063 | PUT | `/admin/price-offers` | 管理者整批更新展示報價 | 另行驗收 | 待驗 |
