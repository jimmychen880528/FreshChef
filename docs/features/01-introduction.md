# 1. 導論（Introduction）

> 本文件是 FreshChef AI 軟體需求規格書（SRS）的第 1 章。章節結構依 ISO/IEC/IEEE 29148:2018 與 IEEE 830 的「系統功能」寫法；整份 SRS 的導覽見 [README](README.md)。

## 1.1 目的

本 SRS 規定 FreshChef AI 在 V1.x 範圍內「系統應該做到什麼」，供下列讀者使用：

| 讀者 | 用途 |
|---|---|
| 驗收與測試人員 | 由 [第 4 章](04-system-features/) 的需求規格與驗收準則設計測試案例；由[附錄 A](appendix-a-traceability-matrix.md) 找到對應測試 |
| 開發人員 | 由每項需求的「實作」欄找到程式位置；由「介面」欄找到 API |
| 產品與專案負責人 | 確認範圍、優先級與完成度；由[附錄 B](appendix-b-tbd-and-open-issues.md) 追蹤待決事項 |
| 稽核與審閱者 | 檢查需求是否可追溯到使用者故事、API 契約、程式與測試 |

與其他文件的分工：

| 文件 | 回答的問題 | 與本 SRS 的關係 |
|---|---|---|
| [PRD](../product/PRD.md) | 為什麼做、為誰做、成功與否怎麼衡量 | 需求 ID（FR-、NFR-）的來源與總表；SRS 把每一項展開成可驗證的規格 |
| 本 SRS | 系統應該做到什麼、如何驗收 | 需求規格的唯一詳細出處 |
| [系統設計](../architecture/system-design.md) | 系統怎麼做 | SRS 不寫設計；設計決策見該文件與 ADR |
| [API 規格](../api/) 與 [API 擴充說明](../api_extensions.md) | 介面細節與欄位 | SRS 引用 API 編號與路徑，不重複欄位定義 |

## 1.2 範圍

**產品名稱**：FreshChef AI（資策會專題「AI 冰箱」網頁應用）。

**產品範圍（包含）**：

1. 會員帳號、家庭成員與飲食限制、廚具、到期提醒（M1）。
2. 拍照辨識食材並由會員確認後入庫（M2）。
3. 食材庫存與效期管理（M3）。
4. 依庫存、效期、廚具與飲食限制的今日推薦與對話找食譜（M4）。
5. 食譜評價與偏好記憶（M5）。
6. 一週晚餐菜單、預算與庫存扣抵（M6）。
7. 採買清單、比價與買完入庫（M7）。
8. 營養查詢，以及後台主檔、稽核與營運功能。

**產品範圍（不包含）**：電商下單與金流、醫療或過敏安全保證、多人共享同一家庭登入、推播通知、三餐規劃、管理者停權與刪除會員。完整清單與依據見 [PRD §3.2](../product/PRD.md)。

**預期效益**：降低食材過期浪費；讓沒有 AI 時也能取得可用推薦；讓飲食限制「只會更嚴、不會放寬」；讓一週晚餐在預算內可行並一鍵轉採買。目標編號 G1～G6 見 PRD §3.1。

## 1.3 名詞定義、縮寫

通用詞彙表在 [PRD 附錄 A](../product/PRD.md)。本 SRS 額外使用下列規格用語：

| 詞 | 意義 |
|---|---|
| 應（shall） | 強制性需求；不滿足即為缺陷 |
| 不得（shall not） | 禁止事項 |
| 可（may） | 選用；實作者可決定 |
| 需求 ID | `FR-<模組>-<序號>` 為功能需求；`FR-xx-nn.m` 為其下的子規格；`NFR-<類別>-<序號>` 為非功能需求；`BR-`、`NFR-M?-` 為各模組內的業務規則與模組非功能需求 |
| 優先級 | P0＝缺少則產品不成立；P1＝重要；P2＝可延後。原 60 項契約沿用原始需求清單的優先級，W1／W2 擴充的優先級由 PRD 提出（假設）。 |
| 狀態 | 完成＝程式與自動化測試存在（不等於實機或正式環境驗收）；部分＝可用但有已記錄的缺口；未做＝沒有程式 |
| 模組 M1～M7 | 產品功能分組，沿用專題分工編號；與後端 bounded context 的對照見 [02 §2.1](02-overall-description.md) |

縮寫：API（應用程式介面）、JWT（JSON Web Token）、LLM（大型語言模型）、AMIS（農產品批發市場行情）、DDD（領域驅動設計）、TWD（新台幣）。

## 1.4 參考文件

| 編號 | 文件 | 位置 |
|---|---|---|
| R1 | 產品需求文件（PRD） | [docs/product/PRD.md](../product/PRD.md) |
| R2 | V1.3.5 原始規格（API、資料庫需求清單） | [docs/product/original-spec-v1.3.5/](../product/original-spec-v1.3.5/) |
| R3 | API 契約 V1.3.5（60 項有效 API） | [docs/FreshChef_API_V1.3.5.yaml](../FreshChef_API_V1.3.5.yaml) |
| R4 | 照片入庫 API 擴充 | [docs/W2_M2_API.yaml](../W2_M2_API.yaml)、[docs/W2_PHOTO_INTAKE_API.yaml](../W2_PHOTO_INTAKE_API.yaml) |
| R5 | API 擴充說明（原契約以外的端點與選填欄位） | [docs/api_extensions.md](../api_extensions.md) |
| R6 | 系統設計（架構、元件、流程、部署） | [docs/architecture/system-design.md](../architecture/system-design.md) |
| R7 | 資料庫 ERD 與資料字典 | [docs/database/erd-and-dictionary.md](../database/erd-and-dictionary.md) |
| R8 | 營運文件（外部服務、已知問題、發佈關卡） | [docs/operations/](../operations/) |
| R9 | ISO/IEC/IEEE 29148:2018 Systems and software engineering — Requirements engineering | 外部標準 |
| R10 | IEEE Std 830-1998 Recommended Practice for Software Requirements Specifications | 外部標準 |

## 1.5 文件概述

| 章 | 內容 | 檔案 |
|---|---|---|
| 1 | 導論 | 本檔 |
| 2 | 整體描述：產品觀點、功能摘要、使用者、環境、限制、假設 | [02-overall-description.md](02-overall-description.md) |
| 3 | 外部介面需求：使用者介面、軟體介面、外部服務 | [03-external-interface-requirements.md](03-external-interface-requirements.md) |
| 4 | 系統功能需求（依功能分節，每項需求含規格與驗收準則） | [04-system-features/](04-system-features/) |
| 5 | 非功能需求 | [05-nonfunctional-requirements.md](05-nonfunctional-requirements.md) |
| 6 | 其他需求：資料授權、相容性、驗證方式 | [06-other-requirements.md](06-other-requirements.md) |
| 附錄 | A 追溯矩陣、B 待決與開放問題、C 原始筆記對照 | [appendix-a](appendix-a-traceability-matrix.md)、[appendix-b](appendix-b-tbd-and-open-issues.md)、[appendix-c](appendix-c-source-mapping.md) |

## 1.6 文件管理

| 項目 | 內容 |
|---|---|
| 版本 | 1.0 draft |
| 日期 | 2026-12-25 |
| 負責人（Owner） | TBD（同 PRD；見附錄 B Q1） |
| 狀態 | Draft：需求內容回填自 repo 現況，尚未經負責人簽核 |
| 基準 | `main` 於 `f45f4a4` |
| 事實來源 | repo 程式碼與測試優先於文件；文件與程式不一致時，以程式為準並在該需求的「備註」記錄 |
| 變更方式 | 增修需求時同步更新 PRD §6 的總表與本 SRS 對應章節；`tests/test_srs_consistency.py` 會檢查兩者的需求 ID 一致 |
