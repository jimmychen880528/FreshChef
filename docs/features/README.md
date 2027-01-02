# FreshChef AI 軟體需求規格書（SRS）

本目錄是 FreshChef AI 的軟體需求規格書，結構依 ISO/IEC/IEEE 29148:2018 與 IEEE 830。它回答「系統應該做到什麼、如何驗收」；為什麼做、為誰做在 [PRD](../product/PRD.md)；系統怎麼做在[系統設計](../architecture/system-design.md)。

| 項目 | 內容 |
|---|---|
| 版本 | 1.0 draft（2026-12-25） |
| 基準 | `main` 於 `f45f4a4` |
| 狀態 | Draft：回填自 repo 現況，負責人簽核待辦（附錄 B Q1） |

## 結構

| 章 | 檔案 | 內容 |
|---|---|---|
| 1 | [01-introduction.md](01-introduction.md) | 目的、範圍、定義、參考文件、文件管理 |
| 2 | [02-overall-description.md](02-overall-description.md) | 產品觀點、功能摘要、使用者、環境、限制、假設 |
| 3 | [03-external-interface-requirements.md](03-external-interface-requirements.md) | 使用者介面、API、外部服務、資料與通訊介面 |
| 4 | [04-system-features/](04-system-features/) | 系統功能需求（見下表） |
| 5 | [05-nonfunctional-requirements.md](05-nonfunctional-requirements.md) | 安全、隱私、效能、可用性、成本、相容性、可觀測性、資料授權 |
| 6 | [06-other-requirements.md](06-other-requirements.md) | 在地化、法律與免責、資料保存、驗證與驗收 |
| 附錄 A | [appendix-a-traceability-matrix.md](appendix-a-traceability-matrix.md) | 需求追溯矩陣（需求、API、實作、測試） |
| 附錄 B | [appendix-b-tbd-and-open-issues.md](appendix-b-tbd-and-open-issues.md) | 待決事項與開放問題 |
| 附錄 C | [appendix-c-source-mapping.md](appendix-c-source-mapping.md) | 原始功能筆記與本 SRS 的對照 |
| 歷史 | [archive/](archive/) | 改版前的原始功能筆記，保留供查證，不再維護 |

### 第 4 章：系統功能

| 節 | 檔案 | 需求 ID | 模組 |
|---|---|---|---|
| 4.1 | [01-account-household.md](04-system-features/01-account-household.md) | FR-M1-xx | 帳號、家庭、通知 |
| 4.2 | [02-photo-intake.md](04-system-features/02-photo-intake.md) | FR-M2-xx | 拍照辨識入庫 |
| 4.3 | [03-inventory.md](04-system-features/03-inventory.md) | FR-M3-xx | 庫存與效期 |
| 4.4 | [04-recommendation.md](04-system-features/04-recommendation.md) | FR-M4-xx | 今日推薦、對話找食譜、飲食限制 |
| 4.5 | [05-preference.md](04-system-features/05-preference.md) | FR-M5-xx | 評價與偏好 |
| 4.6 | [06-weekly-menu.md](04-system-features/06-weekly-menu.md) | FR-M6-xx | 一週菜單 |
| 4.7 | [07-shopping-pricing.md](04-system-features/07-shopping-pricing.md) | FR-M7-xx | 採買與比價 |
| 4.8 | [08-nutrition.md](04-system-features/08-nutrition.md) | FR-NU-xx | 營養查詢 |
| 4.9 | [09-admin-operations.md](04-system-features/09-admin-operations.md) | FR-AD-xx | 後台與營運 |

每個功能節的固定結構：`說明與優先級` → `使用情境與刺激／回應` → `功能需求` → `業務規則與資料需求` → `介面需求` → `模組非功能需求與限制` → `已知限制與未完成項目` → `來源對照`。

## 需求撰寫約定

**需求 ID**

| 形式 | 意義 |
|---|---|
| `FR-M3-01` | 功能需求；與 PRD §6 的總表同一個 ID，不另編號 |
| `FR-M3-01.2` | 該需求的第 2 條規格（子規格） |
| `NFR-SEC-01` | 非功能需求，總表在第 5 章 |
| `BR-M3-02`、`NFR-M3-01` | 該模組自己的業務規則與模組非功能需求 |
| `EIR-…`、`OR-…` | 外部介面需求（第 3 章）、其他需求（第 6 章） |

**一項功能需求的格式**

```
#### FR-M3-01　食材 CRUD

| 屬性 | 內容 |
| 優先級 | P0 | 狀態 | 完成 | PRD | §6.3 | 介面 | … | 實作 | … | 驗證 | … |

**規格**       系統應…（每條一個可測的句子）
**驗收準則**   Given … When … Then …
**備註**       限制、與 PRD 或舊文件的差異、TBD
```

**規格用語**：「應」是強制、「不得」是禁止、「可」是選用。規格只寫外部可觀察的行為，不寫設計。

**優先級與狀態**：優先級 P0／P1／P2；狀態「完成」「部分」「未做」。定義見 [01 §1.3](01-introduction.md)。優先級與狀態以 PRD 為準，改動時兩處同步。

**事實原則**：repo 程式碼與測試優先於文件。來源沒有寫的細節標示「來源未載明」或「TBD」，不猜測。

## 維護規則

1. 新增或修改需求時，同時更新 PRD §6（或 §7）的總表與本目錄對應章節。
2. `tests/test_srs_consistency.py` 會檢查：PRD 的每個需求 ID 在 SRS 中恰好出現一次；SRS 沒有 PRD 以外的功能需求 ID；各節屬性表的優先級與狀態與 PRD 一致；本目錄的相對連結都能解析。
3. 附錄 A（追溯矩陣）由 `scripts/build_srs_matrix.py` 從各功能節產生，請勿手改；修改需求後重新執行該腳本。
4. 原始筆記放在 [archive/](archive/)，不再更新；內容已轉入對應的功能節，對照見附錄 C。
