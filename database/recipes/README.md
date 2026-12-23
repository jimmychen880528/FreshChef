# FreshChef 食譜資料庫（M4，B-M4-1）

M4 食譜庫的 PostgreSQL 版本。12/22 匯入測試：共 1894 道，W2 可用（主食材都在主檔、不重複）1723 道，主檔食材有 103 樣達到 10 道以上。份量照來源記錄，有疑問的地方都寫在 `待確認.md`，請先看。

## 匯入

```
createdb freshchef_recipes
psql -v ON_ERROR_STOP=1 -d freshchef_recipes -f db/schema.sql -f db/data.sql
```

`db/data.sql` 由 `python3 db/build_sql.py` 從各資料夾的 JSON 產生。

## 接到 App（recipe_catalog）

App（組上 repo main 的 backend）推薦和「食譜資料庫」頁讀的是 `recipe_catalog` 表，不是這裡的 `recipes` 表。轉換和匯入：

```
python3 db/export_catalog.py        # 從本機 freshchef 資料庫產生 catalog/freshchef_catalog.json（W2 可用的 1723 道）
# 到 App repo 根目錄：
uv run python database/recipes/db/import_catalog.py           # 用 App 的規則檢查
uv run python database/recipes/db/import_catalog.py --apply   # 寫入 recipe_catalog（source=freshchef_db）
```

`catalog/freshchef_catalog.json` 已經產生好，可以直接匯入。份量拆成數量＋單位，「少許」記成「適量」；過敏原標記是依食材名稱自動判斷，只是輔助。

## W2 用的表和查詢

- `master_ingredients`：200 樣主檔
- `recipe_w2`：每道的 W2 菜系（6 項）、廚具（8 項）、是否符合主檔、重複標記
- `recipe_master_items`：每道用到哪些主檔食材
- `v_w2_recipes`：W2 可用的食譜（主要食材都在主檔、不重複）
- `v_w2_ingredient_counts`：每樣主檔食材有幾道（目標 ≥10）

```
SELECT count(*) FROM v_w2_recipes;
SELECT * FROM v_w2_ingredient_counts ORDER BY recipes DESC;
```

## 資料夾

- `gov_*`：照政府機關（農業部所屬改良場、試驗所、各縣市衛生局等）教材份量整理的食譜，單一官方來源
- 其他食材資料夾：Claude 原創撰寫並和網頁核對份量的食譜
- `freshchef_recipes_100.*`：客委會開放資料與 TheMealDB
- `common_ingredients/`：依農業部資料整理的台灣常見食材
- `w2_audit/`：12/21 照 W2 規則盤點的結果

## 注意

- 份量都未經實際試做，展示前請試做確認。
- 圖片來自 Wikimedia Commons，CC BY / CC BY-SA 的圖要顯名。
- TheMealDB 的資料只限開發與個人專案使用。
