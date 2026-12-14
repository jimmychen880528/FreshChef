# 效期規則草案：來源與授權（T2-1，研究草稿，尚未寫入 DB）

原則：每一列規則都必須有可查證的來源；`source_quote` 欄保留原文（或表格原始儲存格），只存檔、不顯示在 UI。
`tip` 是我們自己改寫的文字，會顯示在 UI；API 的 `basis` 只顯示來源名稱。查不到具體天數就不寫，不自行推估。
查核日期：2026-12-14。本檔案**不會**被任何 seed 或 migration 自動匯入，需經核可後手動執行 `scripts/import_shelf_life_rules.py`。

## 筆數與來源分布（共 68 筆）

| 來源 | 筆數 | 涵蓋 |
|------|------|------|
| S1 農業部 冷凍肉品 | 2 | 肉（冷藏、真空冷凍） |
| S2 農業部 雞蛋 | 1 | 水煮蛋（剝殼）冷藏 |
| S3 食藥署 PDF 第 133 頁表 | 19 | 牛排、豬排、絞肉、香腸、燻肉（品名）；牛肉、羊肉、豬肉、雞肉、魚、蛋、蔬菜、水果（分類） |
| S4 USDA FSIS FoodKeeper | 46 | 豆製品、乳品、剩菜、熟飯/麵、主食乾貨、調味料、罐頭；其中開封規則 13 筆 |

台灣來源（S1–S3）已涵蓋的品項與分類（肉、禽、魚、蛋、蔬菜、水果）**沒有**用 S4 補充或覆蓋。

## 已採用的來源

| # | 來源 | 網址 | 採用的內容 | 授權 |
|---|------|------|-----------|------|
| S1 | 農業部 食農教育資訊整合平臺〈解密！冷凍肉品如何保存？〉，發布 110-07-05 | https://fae.moa.gov.tw/theme_data.php?theme=topics&sub_theme=knowledge&id=4458 | 生鮮肉冷藏（7℃以下）2–7 天；真空包裝冷凍肉（-18℃以下）1 年 | 授權 A |
| S2 | 農業部 食農教育資訊整合平臺〈雞蛋〉挑選保存（引用「國產農漁畜產品教材-雞蛋」） | https://fae.moa.gov.tw/map/food_item.php?type=AS06&id=276 | 剝殼水煮蛋冷藏約 4 天 | 授權 A |
| S3 | 食藥署網站 PDF〈第四章 食材安全衛生管理〉，作者張正昇（統一超商品質檢驗經理），PDF 建立於 2015-11-30；第 133 頁（PDF 第 23 頁）表〈各類食品之貯存期限（供作參考）〉 | https://www.fda.gov.tw/upload/137/2015123000004.pdf | 見下方「S3 對應方式」 | 授權 B |

### ⚠ S3 是餐飲業用的資料
S3 出自給**餐飲業**的食材衛生管理教材，不是寫給一般家庭的。表格的冷藏欄是 **0~5°C**，比家用冰箱建議的 0~7°C 更嚴格。
家用冰箱溫度通常較高，開關門也較頻繁，實際可保存天數可能比表列短。因此 tip 一律註明「以 0~5°C 冷藏／-18°C 以下冷凍為前提，請以包裝標示為優先」。
這份資料是否適合直接用在家庭情境，**請主管決定**。

### S3 對應方式（解讀說明，請審查）
- 表格抽取：以 pypdf（安裝在 scratchpad，未進專案環境）的座標輸出比對欄位。「牛排、豬排」那一列的冷藏欄是 3~5 天，冷凍欄則分成三個子列：牛肉或羊肉 8~12 個月、豬肉 8~10 個月、香腸、燻肉 1~3 個月。**香腸、燻肉在表中沒有冷藏值，所以沒有建立冷藏規則。**
- 單位換算：1 個月 = 30 天、1 星期 = 7 天（例如 8~12 個月 → 240–360 天）。這是我們的換算慣例，不是來源寫的。
- 品名與分類的對應：
  - 用**分類**規則（food_categories 已有的名稱）：家禽→雞肉、魚貝類→魚、蛋類→蛋、蔬菜、水果→蔬菜與水果兩筆、牛肉或羊肉→牛肉與羊肉兩筆（只有冷凍）、豬肉→豬肉（只有冷凍）
  - 用**品名**規則：牛排、豬排（冷藏 3~5 天）只適用這兩種切法，不擴大到整個牛肉/豬肉分類，避免絞肉等更不耐放的肉被套用較長天數；絞肉另外建立品名規則（冷藏 1~2 天、冷凍 2~3 個月）
  - 牛肉、豬肉、羊肉分類因此**沒有冷藏規則**；冷藏只有 S1 的「肉」分類 2–7 天會套用（前提是食材有勾選「肉」分類）
  - 品名規則只做完整比對（NFKC＋casefold），所以「豬絞肉」不會對應到「絞肉」。是否要做部分比對，請另外決定
- 「蛋類」冷凍 9 個月是表列數值。餐飲業的冷凍蛋可能是指蛋液，不一定適用帶殼的蛋，**建議主管決定是否保留**
- 同頁上方「即食食品、對環境與溫度敏感的食品必須貯存於 7˚C 以下，貯存時間最多 7 天」：food_categories 沒有「熟食/剩菜」分類，所以沒有轉成規則

| S4 | USDA FSIS FoodKeeper 資料，檔案 FMA-Data-v128.xlsx 匯出的 JSON（Version 表：Data_Version_Number 128、Modified_Date 09-06-2018、Current_Version=Yes）；由主管於 2026-12-14 以瀏覽器下載，存放在 `docs/shelf_life/foodkeeper.json`（**未 commit**，是否放進 repo 由主管決定） | https://www.fsis.usda.gov/shared/data/EN/foodkeeper.json （data.gov 目錄：https://catalog.data.gov/dataset/fsis-foodkeeper-data ） | 見下方「S4 對應方式」 | 授權 C |

### S4 對應方式（請審查）
- 每列的數字都由腳本依產品 ID 直接從 JSON 讀取，不是手打；`source_quote` 保留英文原始欄位名稱與數值，例如 `FoodKeeper #168 "Tofu": DOP_Refrigerate_Min=1, DOP_Refrigerate_Max=1, DOP_Refrigerate_Metric=Weeks`。
- 欄位選擇：未開封優先使用 `DOP_`（Version 115 的說明：「if … from date of purchase」，即從購買日起算，和本系統用 purchase_date 起算一致），沒有 `DOP_` 時才用一般欄位。開封規則使用 `Pantry_After_Opening` / `Refrigerate_After_Opening`（opened=true，從開封日起算）。`Refrigerate_After_Thawing`（解凍後）沒有採用，理由與 S1 相同。
- 儲存方式：Pantry → room_temperature、Refrigerate → refrigerated、Freeze → frozen。
- 單位換算與 S3 一致：1 星期 = 7 天、1 個月 = 30 天，另加 **1 年 = 365 天**（S3 沒有年）。只有下限或只有上限時，以有值的那一端當作 min=max。
- 不轉成規則的值：Metric 為 `Indefinitely`（例如鹽、未開封的糖）、`Not Recommended`、`Package use-by date`（例如鮮奶冷藏）、`When Ripe`。
- 翻譯與對應（品名規則，完整比對）：Tofu→豆腐、板豆腐（同一列數值，兩個品名）；Milk (plain)→牛奶（只有冷凍）；Milk (shelf-stable)→保久乳；Yogurt→優格；Butter→奶油（tip 註明是 butter，不是鮮奶油）；Cheese hard→硬質起司；Cheese processed slices→起司片；Leftovers with/without meat, fish, poultry, or egg→剩菜（含肉魚蛋）／剩菜（不含肉魚蛋）；Cooked rice→白飯；Cooked pasta→義大利麵（煮熟）；Rice white→白米；Pasta dry→義大利麵（乾）；Flour white→麵粉；Oils olive or vegetable→食用油；Sugar granulated→砂糖（只有開封）；Soy sauce→醬油；Beans dried→乾豆；Canned goods low/high acid→罐頭（低酸性）／罐頭（高酸性）；Tuna canned→鮪魚罐頭；Commercial bread products→麵包；Peanut butter commercial→花生醬。
- 分類規則只有一組：「罐頭」分類合併低酸 #372 與高酸 #373，days_min 取兩者較短者（未開封 360 天、開封冷藏 3 天），days_max 取較長者；source_quote 同時保留兩列原文。
- ⚠ 需要主管判斷：
  - 豆腐 7 天是美國盒裝豆腐的數值，台灣傳統市場的散裝豆腐通常更不耐放（tip 已提醒，但沒有台灣的天數可以替代）。
  - 「奶油」在台灣可能指 butter 或鮮奶油，目前對應到 butter。
  - 「剩菜」的兩個品名使用者不太可能直接輸入，實際上要靠前端提供選項才會用到。
  - 美國的保存條件（冰箱溫度、包裝方式）可能與台灣不同。

### 授權 A：食農教育資訊整合平臺（https://fae.moa.gov.tw/ws.php?id=64）
採**著作權保護**，不是開放授權。平臺允許在合理範圍內引用、重製，但須「註明出處」。
天數本身屬於事實；tip 已改寫成我們自己的文字，原文只存在 source_quote，不顯示。

### 授權 B：食藥署網站資料開放宣告（https://www.fda.gov.tw/TC/opendata.aspx）
採「政府資料開放授權條款-第1版」，使用時須註明出處。但宣告中寫明，部分委託撰寫的文章等可能需要另外同意；S3 是作者署名的教材章節，**是否屬於例外，需要確認**。

### 授權 C：USDA FSIS FoodKeeper
FoodKeeper 是美國農業部食品安全檢驗局（FSIS）發布的資料。美國聯邦政府員工職務上的著作依 **17 U.S.C. §105** 不受美國著作權保護；data.gov 目錄頁標示 `accessLevel: public`、`accessRights: public`。本次擷取的 data.gov 頁面**沒有看到明確的授權條款文字**（先前搜尋摘要曾提到 CC0，但未經原頁查證，所以不引用）。使用時仍註明出處「USDA FSIS FoodKeeper」。

## 有查到、但未轉成規則的來源

| 來源 | 網址 | 內容 | 授權 |
|------|------|------|------|
| 食藥署 藥物食品安全週報 第1034期〈冰箱收納有技巧，聰明保存食材更安心〉2025/07/11 | https://www.fda.gov.tw/tc/PublishOtherEpaperContent.aspx?id=1574&tid=5264&r=1794511877 | 冷藏 0–7℃、冷凍低於 -18℃、危險溫度帶 7–60℃，以及收納建議。**沒有各食材天數** | 授權 B |
| 衛福部〈春節食安掌握352口訣〉115-02-11 | https://www.mohw.gov.tw/cp-16-85417-1.html | 熟食/剩菜 2 小時內冷藏或冷凍；復熱至中心 70℃ 以上。**沒有天數** | 政府網站資料開放宣告 |
| 食藥署 闢謠〈市售盒裝嫩豆腐可以直接吃嗎?〉2022-10-04 | https://www.fda.gov.tw/tc/newsContent.aspx?cid=5049&id=28263 | 購買後須冷藏。**沒有天數** | 授權 B |
| 農業部〈如何選購生鮮蛋品〉FAQ | https://www.moa.gov.tw/ws.php?id=2504843 | 蛋應冷藏、鈍端朝上、儘快吃完。**沒有天數** | 農業部網站 |
| S1 另一句：解凍後的肉放冷藏「最好在2天之內用完」 | 同 S1 | `opened` 不代表「已解凍」，所以沒有轉成規則；已寫進冷凍肉規則的 tip | 授權 A |
| S2 另一句：帶殼水煮蛋「在10℃的環境下保存，約可保存二週」 | 同 S2 | 10℃ 不屬於三種儲存分類 | 授權 A |

## 未能取得

| 來源 | 狀況 |
|------|------|
| 食藥好文網〈生鮮食品買回家了，該如何保存？〉article-consumer.fda.gov.tw id=1295 | 擷取工具解析不到網域（DNS 失敗）。需要人工開啟並提供原文 |
| 農業知識入口網〈一般肉加工製品保存形式及保存期限〉kmweb id=30222 | 頁面只回傳網站外框，沒有內文 |

## 仍未涵蓋

- 分類規則：豆、主食、乾貨三個分類內容太雜，沒有建立分類規則（只有品名規則）。
- 台灣常見但 FoodKeeper 沒有、台灣來源也沒有天數的品項：散裝豆腐、現做豆漿、鮮乳冷藏（FoodKeeper 只寫「依包裝日期」）。
- 鹽：FoodKeeper 寫 Indefinitely，沒有天數。
- 價格 seed 的 14 個品項中：白米、板豆腐、食用油有品名規則；雞胸肉、雞蛋、蔬菜類只要食材有勾選分類，就能估算；鹽沒有規則。food_catalog 目前沒有任何 seed 資料，所以「目錄分類」這一層要等目錄有資料才會生效。
