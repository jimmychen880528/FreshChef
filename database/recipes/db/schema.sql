-- FreshChef 食譜資料庫（PostgreSQL）
-- 用法：psql -d freshchef -f schema.sql   （會先刪掉舊表再重建，可重跑）

DROP VIEW IF EXISTS v_recipe_ingredients;
DROP FUNCTION IF EXISTS find_recipes(TEXT[], INT);
DROP TABLE IF EXISTS reference_pages, images, recipe_ingredients, ingredient_aliases,
                     ingredients, recipe_steps, recipes, sources CASCADE;

-- 資料來源與授權（每道食譜屬於其中一種）
CREATE TABLE sources (
  source_key   TEXT PRIMARY KEY,          -- hakka / mealdb / tw
  name         TEXT NOT NULL,
  license      TEXT,
  license_url  TEXT,
  url          TEXT,
  attribution  TEXT                        -- 展示時要放的顯名文字
);

CREATE TABLE recipes (
  id                  TEXT PRIMARY KEY,    -- 例：hakka-01、mealdb-52945、tw-cabbage-01
  name_zh             TEXT NOT NULL,
  name_original       TEXT,
  cuisine             TEXT,                -- 客家 / 台式 / 中式 / 日式 / 泰式 / 越式
  category            TEXT,
  description         TEXT,
  main_ingredient     TEXT,                -- 原創批次的主食材（例：高麗菜），其他來源為 NULL
  source_key          TEXT NOT NULL REFERENCES sources(source_key),
  source_text         TEXT,
  source_url          TEXT,
  original_source_url TEXT,
  is_original         BOOLEAN NOT NULL DEFAULT FALSE,  -- Claude 原創撰寫
  translated          BOOLEAN NOT NULL DEFAULT FALSE,  -- 由英文翻譯
  steps_from_summary  BOOLEAN NOT NULL DEFAULT FALSE,  -- 步驟依摘要翻譯，可能缺細節
  test_cooked         BOOLEAN NOT NULL DEFAULT FALSE,  -- 組員實際試做確認後改成 TRUE
  notes               TEXT,
  data_file           TEXT                 -- 來自哪個 JSON 檔
);

CREATE TABLE recipe_steps (
  recipe_id TEXT REFERENCES recipes(id) ON DELETE CASCADE,
  step_no   INT,
  text      TEXT NOT NULL,
  PRIMARY KEY (recipe_id, step_no)
);

-- 標準化後的食材（「大蒜」「蒜末」都算「蒜頭」）
CREATE TABLE ingredients (
  id        SERIAL PRIMARY KEY,
  name      TEXT UNIQUE NOT NULL,
  name_en   TEXT,                          -- 方便對應辨識模型的英文類別
  is_pantry BOOLEAN NOT NULL DEFAULT FALSE -- 調味料／常備品，用食材找食譜時可忽略
);

CREATE TABLE ingredient_aliases (
  alias         TEXT PRIMARY KEY,
  ingredient_id INT NOT NULL REFERENCES ingredients(id)
);

CREATE TABLE recipe_ingredients (
  recipe_id         TEXT REFERENCES recipes(id) ON DELETE CASCADE,
  position          INT,
  ingredient_id     INT NOT NULL REFERENCES ingredients(id),
  raw_name          TEXT,                  -- 食譜上原本寫的名稱
  amount            TEXT,
  raw_name_original TEXT,                  -- 翻譯前原文
  amount_original   TEXT,
  PRIMARY KEY (recipe_id, position)
);
CREATE INDEX idx_ri_ingredient ON recipe_ingredients(ingredient_id);

CREATE TABLE images (
  recipe_id   TEXT PRIMARY KEY REFERENCES recipes(id) ON DELETE CASCADE,
  url         TEXT NOT NULL,
  author      TEXT,
  license     TEXT,
  license_url TEXT,
  file_page   TEXT,
  match_level TEXT                         -- 相符 / 相近（非本食譜成品） / 代替圖… / TheMealDB
);

CREATE TABLE reference_pages (
  id        SERIAL PRIMARY KEY,
  recipe_id TEXT REFERENCES recipes(id) ON DELETE CASCADE,
  title     TEXT,
  url       TEXT
);

CREATE VIEW v_recipe_ingredients AS
SELECT r.id AS recipe_id, r.name_zh, i.name AS ingredient, i.name_en, i.is_pantry, ri.raw_name, ri.amount
FROM recipes r
JOIN recipe_ingredients ri ON ri.recipe_id = r.id
JOIN ingredients i ON i.id = ri.ingredient_id;

-- 用手邊食材找食譜：傳入食材名稱（可用別名），回傳命中最多、缺最少的食譜
-- 例：SELECT * FROM find_recipes(ARRAY['高麗菜','雞蛋','豬肉']);
CREATE FUNCTION find_recipes(have TEXT[], max_rows INT DEFAULT 20)
RETURNS TABLE (recipe_id TEXT, name_zh TEXT, cuisine TEXT, matched INT, missing INT, missing_items TEXT)
LANGUAGE sql STABLE AS $$
  WITH h AS (
    SELECT DISTINCT COALESCE(a.ingredient_id, i.id) AS ingredient_id
    FROM unnest(have) AS x(name)
    LEFT JOIN ingredient_aliases a ON a.alias = x.name
    LEFT JOIN ingredients i ON i.name = x.name
  ), need AS (
    SELECT DISTINCT ri.recipe_id, ri.ingredient_id, ing.name
    FROM recipe_ingredients ri JOIN ingredients ing ON ing.id = ri.ingredient_id
    WHERE NOT ing.is_pantry
  )
  SELECT r.id, r.name_zh, r.cuisine,
         COUNT(*) FILTER (WHERE need.ingredient_id IN (SELECT ingredient_id FROM h))::INT AS matched,
         COUNT(*) FILTER (WHERE need.ingredient_id NOT IN (SELECT ingredient_id FROM h))::INT AS missing,
         string_agg(need.name, '、') FILTER (WHERE need.ingredient_id NOT IN (SELECT ingredient_id FROM h)) AS missing_items
  FROM need JOIN recipes r ON r.id = need.recipe_id
  GROUP BY r.id, r.name_zh, r.cuisine
  HAVING COUNT(*) FILTER (WHERE need.ingredient_id IN (SELECT ingredient_id FROM h)) > 0
  ORDER BY matched DESC, missing ASC, r.id
  LIMIT max_rows;
$$;
