# 架構文件導覽

這個資料夾回答「這個系統怎麼組成、資料怎麼流、程式碼放在哪」。依你想問的問題選一份讀。

## 我想先快速看懂整包在做什麼

| 順序 | 文件 | 看完會知道 |
|---|---|---|
| 1 | [data-flow.md](data-flow.md) | 前後端怎麼分離、一個請求怎麼走完、八條主要業務流程的資料流、外部服務邊界、30 秒導讀順序 |
| 2 | [codebase-map.md](codebase-map.md) | 資料夾樹狀圖、每個檔案在做什麼、各 context 的結構 |
| 3 | [api-map.md](api-map.md) | 80 條 API 各由哪個檔案處理、哪個前端檔案呼叫、改一個功能要動哪些檔 |
| 4 | [class-diagrams.md](class-diagrams.md) | 資料表與 ORM 模型、Pydantic 模型、執行期物件、模組依賴、前端型別 |

## 我想看正式的系統設計

[system-design.md](system-design.md) 是索引，內容分成六份：

| 文件 | 內容 |
|---|---|
| [01 概述與情境](system-design/01-overview-and-context.md) | 範圍、C4 L1 |
| [02 容器與元件](system-design/02-containers-and-components.md) | C4 L2、L3（bounded context 分層、依賴規則與強制測試） |
| [03 資料流與時序](system-design/03-flows-and-sequences.md) | 食材生命週期、4 張時序圖 |
| [04 部署與資料模型](system-design/04-deployment-and-data-model.md) | Compose 拓樸、migration、ERD |
| [05 整合、安全、維運](system-design/05-integrations-security-ops.md) | 外部依賴、安全、可觀測性、已知限制 |
| [06 ADR](system-design/06-adr.md) | 架構決策紀錄（含 ADR-0007 分層、ADR-0010 api.py 規則、ADR-0011 snapshot 護欄） |

## 其他

| 文件 | 內容 |
|---|---|
| [backend-ddd-plan.md](backend-ddd-plan.md) | backend 的 DDD 重整規劃與執行結果：Context Map、版型評估、試點、新舊對照、遷移計畫 |
| [review-2026-12-24.md](review-2026-12-24.md) | 當時的 code review 與重整規劃（歷史快照，開頭有更正說明） |
| [frontend.md](frontend.md) | 前端頁面與串接（Batch 09 時期，部分內容已過時，以 data-flow.md 為準） |
| [../product/PRD.md](../product/PRD.md) | 產品需求 |

## 這些文件的關係

- **data-flow** 講「怎麼運作」，**api-map** 講「在哪個檔案」，**class-diagrams** 講「資料長什麼樣」，三者互相補足，不重複。
- 後端目錄已依 bounded context 重整完成；目前實際的目錄以程式碼為準，規則由 `tests/test_layering.py` 強制。
- 行號與數量以 2026-12-24 的 `refactor/architecture-restructure` 分支為準，程式碼更動後請重新核對。
