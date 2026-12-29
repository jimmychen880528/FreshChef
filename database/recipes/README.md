# FreshChef 食譜資料庫（M4，B-M4-1）

M4 食譜庫的 PostgreSQL 版本。12/22 匯入測試：共 1894 道，W2 可用（主食材都在主檔、不重複）1723 道，主檔食材有 103 樣達到 10 道以上。份量照來源記錄，有疑問的地方都寫在 `待確認.md`，請先看。

## 匯入

```
python3 db/build_sql.py             # 先產生 db/data.sql（約 8 MB，不進 git）
createdb freshchef_recipes
psql -v ON_ERROR_STOP=1 -d freshchef_recipes -f db/schema.sql -f db/data.sql
```

`db/data.sql` 從 `opendata/`、`original/`、`gov/` 的 JSON 產生。

## 接到 App（recipe_catalog）

App（組上 repo main 的 backend）推薦和「食譜資料庫」頁讀的是 `recipe_catalog` 表，不是這裡的 `recipes` 表。轉換和匯入：

```
# 在專案根目錄執行：
uv run python scripts/import_official_recipes.py           # 用 App 的規則檢查
uv run python scripts/import_official_recipes.py --apply   # 寫入 recipe_catalog（source=freshchef_db）
```

匯入的是 `data/recipes/official_recipes.json`（W2 可用的 1723 道），已經產生好，不必先建這裡的資料庫。

要從原始資料重新匯出時，建好上面的資料庫後執行 `python3 db/export_catalog.py --db freshchef_recipes`，結果寫到 `db/export/`（不進 git）。正式檔有 8 道人工改過菜系，重新匯出的不含那些修正，請先比對再更新。

份量拆成數量＋單位，「少許」記成「適量」；過敏原標記是依食材名稱自動判斷，只是輔助。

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

- `gov/`：38 個來源，照政府機關（農業部所屬改良場、試驗所、各縣市衛生局等）教材份量整理的食譜，單一官方來源
- `original/`：8 種食材，Claude 原創撰寫並和網頁核對份量的食譜
- `opendata/`：客委會開放資料與 TheMealDB
- `common_ingredients/`：依農業部資料整理的台灣常見食材
- `db/`：建表、產生 `data.sql` 與匯出的程式

原本的 CSV（內容和 JSON 相同）、`data.sql`、`catalog/`、`w2_audit/` 已於 2026-12-29 移除，需要時可從 git 歷史找回。

## 注意

- 份量都未經實際試做，展示前請試做確認。
- 圖片來自 Wikimedia Commons，CC BY / CC BY-SA 的圖要顯名。
- TheMealDB 的資料只限開發與個人專案使用。
