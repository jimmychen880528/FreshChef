# V1.3.5 技術遷移 API 對照（Batch 09）

原 60 項 OpenAPI YAML 逐位元保留；Batch 01 初始化已由使用者確認；Batch 02 新增 21 項；Batch 03 新增 9 項；Batch 04 新增 5 項；Batch 05 新增 6 項；Batch 06 新增 4 項；Batch 07 新增 2 項，累計 60/60（100% 原契約操作程式碼覆蓋）。以下「已改寫」僅代表原始碼存在，不代表已在 PostgreSQL 實機通過。Batch 08/09 採整合及服務強化，未新增契約與編號。

| API | 方法 | 路徑（/api/v1） | 遷移批次 | 狀態 |
|---|---|---|---|---|
| API-001 | POST | `/auth/register` | Batch 01 | 已改寫；實機待驗 |
| API-002 | POST | `/auth/login` | Batch 01 | 已改寫；實機待驗 |
| API-003 | POST | `/auth/logout` | Batch 01 | 已改寫；實機待驗 |
| API-004 | POST | `/auth/forgot-password` | Batch 01 | 已改寫；實機待驗 |
| API-005 | POST | `/auth/reset-password` | Batch 01 | 已改寫；實機待驗 |
| API-006 | GET | `/users/me` | Batch 01 | 已改寫；實機待驗 |
| API-007 | PATCH | `/users/me` | Batch 01 | 已改寫；實機待驗 |
| API-008 | POST | `/users/me/avatar` | Batch 01 | 已改寫；實機待驗 |
| API-009 | PATCH | `/users/me/password` | Batch 01 | 已改寫；實機待驗 |
| API-010 | GET | `/dashboard` | Batch 02 | 已改寫；實機待驗 |
| API-011 | GET | `/ingredients` | Batch 02 | 已改寫；實機待驗 |
| API-012 | POST | `/ingredients` | Batch 02 | 已改寫；實機待驗 |
| API-013 | GET | `/ingredients/{id}` | Batch 02 | 已改寫；實機待驗 |
| API-014 | PATCH | `/ingredients/{id}` | Batch 02 | 已改寫；實機待驗 |
| API-015 | DELETE | `/ingredients/{id}` | Batch 02 | 已改寫；實機待驗 |
| API-016 | POST | `/ingredients/{id}/consume` | Batch 02 | 已改寫；實機待驗 |
| API-017 | GET | `/ingredients/expiring` | Batch 02 | 已改寫；實機待驗 |
| API-018 | GET | `/ingredients/categories` | Batch 02 | 已改寫；實機待驗 |
| API-019 | GET | `/ingredients/catalog` | Batch 02 | 已改寫；實機待驗 |
| API-020 | POST | `/ingredients/estimate-expiry` | Batch 02 | 已改寫；實機待驗 |
| API-021 | POST | `/ingredients/recognize` | Batch 04 | 已改寫；實機待驗 |
| API-022 | GET | `/kitchenware` | Batch 02 | 已改寫；實機待驗 |
| API-026 | GET | `/family/members` | Batch 03 | 已改寫；實機待驗 |
| API-027 | POST | `/family/members` | Batch 03 | 已改寫；實機待驗 |
| API-028 | PATCH | `/family/members/{id}` | Batch 03 | 已改寫；實機待驗 |
| API-029 | DELETE | `/family/members/{id}` | Batch 03 | 已改寫；實機待驗 |
| API-030 | GET | `/shopping/items` | Batch 05 | 已改寫；實機待驗 |
| API-031 | POST | `/shopping/items` | Batch 05 | 已改寫；實機待驗 |
| API-032 | PATCH | `/shopping/items/{id}` | Batch 05 | 已改寫；實機待驗 |
| API-033 | DELETE | `/shopping/items/{id}` | Batch 05 | 已改寫；實機待驗 |
| API-034 | GET | `/family/settings` | Batch 03 | 已改寫；實機待驗 |
| API-035 | PUT | `/family/settings` | Batch 03 | 已改寫；實機待驗 |
| API-036 | POST | `/recipes/recommendations` | Batch 04 | 已改寫；實機待驗 |
| API-037 | GET | `/recipes/{id}` | Batch 04 | 已改寫；實機待驗 |
| API-038 | POST | `/recipes/{id}/complete` | Batch 04 | 已改寫；實機待驗 |
| API-039 | GET | `/recipes/history` | Batch 04 | 已改寫；實機待驗 |
| API-040 | POST | `/shopping/from-recipe` | Batch 05 | 已改寫；實機待驗 |
| API-041 | GET | `/shopping/prices` | Batch 05 | 已改寫；實機待驗 |
| API-042 | GET | `/notifications` | Batch 03 | 已改寫；實機待驗 |
| API-043 | PATCH | `/notifications/{id}` | Batch 03 | 已改寫；實機待驗 |
| API-044 | POST | `/notifications/read-all` | Batch 03 | 已改寫；實機待驗 |
| API-045 | POST | `/admin/login` | Batch 01 | 已改寫；實機待驗 |
| API-046 | POST | `/admin/logout` | Batch 01 | 已改寫；實機待驗 |
| API-047 | GET | `/admin/members` | Batch 01 | 已改寫；實機待驗 |
| API-048 | GET | `/admin/logs` | Batch 01 | 已改寫；實機待驗 |
| API-049 | GET | `/admin/categories` | Batch 02 | 已改寫；實機待驗 |
| API-050 | POST | `/admin/categories` | Batch 02 | 已改寫；實機待驗 |
| API-051 | PATCH | `/admin/categories/{id}` | Batch 02 | 已改寫；實機待驗 |
| API-052 | DELETE | `/admin/categories/{id}` | Batch 02 | 已改寫；實機待驗 |
| API-053 | GET | `/nutrition` | Batch 06 | 已改寫；實機待驗 |
| API-054 | PUT | `/kitchenware/{id}/ownership` | Batch 02 | 已改寫；實機待驗 |
| API-055 | GET | `/admin/tools` | Batch 02 | 已改寫；實機待驗 |
| API-056 | POST | `/admin/tools` | Batch 02 | 已改寫；實機待驗 |
| API-057 | PATCH | `/admin/tools/{id}` | Batch 02 | 已改寫；實機待驗 |
| API-058 | DELETE | `/admin/tools/{id}` | Batch 02 | 已改寫；實機待驗 |
| API-059 | POST | `/meal-plans` | Batch 06 | 已改寫；實機待驗 |
| API-060 | GET | `/meal-plans/{id}` | Batch 06 | 已改寫；實機待驗 |
| API-061 | POST | `/meal-plans/{id}/shopping` | Batch 06 | 已改寫；實機待驗 |
| API-062 | GET | `/admin/price-offers` | Batch 07 | 已改寫；實機待驗 |
| API-063 | PUT | `/admin/price-offers` | Batch 07 | 已改寫；實機待驗 |
