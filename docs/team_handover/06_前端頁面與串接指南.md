# 06｜前端頁面與串接指南
前端原生 HTML5/CSS3/TypeScript，Vite 多入口。沿用原日系生活風配色、貓咪、側邊欄及週曆，不是視覺逐像素重新驗收。前後台獨立登入；前台 hash 導航不需 backend HTML routing。未新增 React/Vue。

|UI 編號|名稱|入口（5173）|主要 TS|狀態|
|---|---|---|---|---|
|001/002|登入／註冊|/#1、/#2|member.ts|已接線|
|003|首頁總覽|/#3|dashboard.ts|已接線|
|004|我的冰箱|/#4|inventory.ts|已接線|
|005|食材登記／辨識|/#5、/#5/recognize|inventory.ts、recognition.ts|手動已接線，辨識需模型|
|006|食材詳細|/#6/ID|inventory.ts|已接線|
|007|我的廚具|/#7|member.ts|已接線|
|008|智慧料理|/#8|recipes.ts|需文字模型|
|009/010/011|推薦結果／詳細／完成|/#9、/#10/ID、/#11/ID|recipes.ts|已接線，需真實工作流驗收|
|012|採買清單|/#12|shopping.ts|已接線|
|013/014|比價／商品資訊|/#13、/#14/商品名|market.ts、market_rules.ts|已接線；以展示報價為主|
|015|健康專區|/#15|nutrition.ts|需官方營養匯入|
|016/017|週晚餐規劃／採買|/#16、/#17/ID|meal_plans.ts|已接線、固定候選|
|018|效期通知中心|/#18|notifications.ts|已接線，查詢時生成|
|019|家庭管理|/#19|household.ts|已接線|
|020|個人設定|/#20|member.ts|已接線|
|021|料理日記|/#21|recipes.ts|已接線|
|022|AI 料理 Q 版生成|保留路由 /#22|member.ts|未實作；原契約無對應|
|023|管理者後台|/admin.html，#prices 等|admin.ts、admin_prices.ts|已接線，需管理者|
|另|忘記／重設密碼|/#forgot、/#reset|member.ts|需 SMTP|

## 實作規則
- 修改 TS 應配套 Pydantic API body、契約與交易測試；不私增欄位、路由或直接寫資料庫。
- 用 api.ts 統一 fetch、Envelope、角色 token、例外；密碼、token、金鑰不得放 HTML、TS、Vite VITE_* 變數。
- 動態使用者內容經 escape 或 textContent，不可信文字不可直接拼 raw HTML。URL 做來源及格式驗證。ctx.active 保障非同步路由切換時不覆蓋另一頁。
- 非同步表單避免重送；料理完成沿用 request_id；PATCH 只送差異。重新載入頁面可能失去暫存的推薦列表與週別映射，服務端存的 ID 不變。
- 編譯：cd frontend；npm.cmd install；npm.cmd run check；npm.cmd run build。此次只有 Node 純規則 28/28 與 TS 解析 17 檔通過，完整型別與 build 尚未跑。
- RWD 驗收：桌面、手機寬度，導航、輸入框、表格、捲動、鍵盤焦點、錯誤提示、重登及 401、空狀態；與舊版 UI 逐頁比較後記錄，不能認定畫面完全一致。
