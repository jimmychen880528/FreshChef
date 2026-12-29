# W2 食材辨識測試照片

14 張實拍的生鮮照片（原 repo 根目錄的 `W2 Test graph/`），用來手動驗證 `POST /api/v1/ingredients/recognize` 與照片入庫流程。自動化測試不會讀取這些檔案；它們是給人工驗收和調 prompt 用的樣本。

新增樣本時，檔名請改成描述內容的英文（例如 `veg-mixed-12items.png`），並避免含有個資或店家條碼以外的可識別資訊。
