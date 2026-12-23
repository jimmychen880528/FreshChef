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

-- ---------- W2（Zoe 12/20 的 W2 工作清單 B-M4-1）----------
-- 200 樣食材主檔（M3_and_M4_要看ingredient-names-200.md）
DROP VIEW IF EXISTS v_w2_recipes, v_w2_ingredient_counts;
DROP TABLE IF EXISTS recipe_master_items, recipe_w2, ingredient_master, master_ingredients CASCADE;
CREATE TABLE master_ingredients (
  name     TEXT PRIMARY KEY,
  category TEXT NOT NULL CHECK (category IN ('蔬菜','肉類','海鮮','豆'))
);
-- 資料庫裡的標準化食材對到主檔的哪一樣（例：番茄 → 牛番茄）
CREATE TABLE ingredient_master (
  ingredient_id INT PRIMARY KEY REFERENCES ingredients(id),
  master_name   TEXT NOT NULL REFERENCES master_ingredients(name)
);
-- 每道食譜的 W2 標記
CREATE TABLE recipe_w2 (
  recipe_id     TEXT PRIMARY KEY REFERENCES recipes(id) ON DELETE CASCADE,
  cuisine_w2    TEXT CHECK (cuisine_w2 IN ('台式','義式','日式','西式','韓式','東南亞')),
  cookware      TEXT[] NOT NULL DEFAULT '{}',  -- 只用 8 項：炒鍋、平底鍋、湯鍋、電鍋、烤箱、氣炸鍋、微波爐、蒸籠
  w2_status     TEXT NOT NULL,                 -- 符合 / 改名後符合 / 不符合 / 沒有主檔食材
  master_items  TEXT,                          -- 用到的主檔食材
  rename_items  TEXT,                          -- 名稱太籠統、要改成主檔部位的（例：雞肉）
  not_in_master TEXT,                          -- 不在主檔的主要食材
  duplicate_of  TEXT REFERENCES recipes(id),   -- 同菜名＋同主要食材，保留的那一筆
  note          TEXT
);
-- 每道食譜用到哪些主檔食材（已把名稱寫法不同的對好，例：番茄 → 牛番茄）
-- role：主要＝主要食材；辛香料＝主檔裡的辛香料（青蔥、大蒜、辣椒…），不影響 W2 是否符合，但算「這道菜有用到」
CREATE TABLE recipe_master_items (
  recipe_id   TEXT REFERENCES recipes(id) ON DELETE CASCADE,
  master_name TEXT REFERENCES master_ingredients(name),
  role        TEXT NOT NULL DEFAULT '主要' CHECK (role IN ('主要','辛香料')),
  PRIMARY KEY (recipe_id, master_name)
);
-- W2 可用的食譜：主要食材都在主檔、不重複
CREATE VIEW v_w2_recipes AS
SELECT r.id, r.name_zh, w.cuisine_w2, w.cookware, w.w2_status, w.master_items, w.rename_items, w.note
FROM recipes r JOIN recipe_w2 w ON w.recipe_id = r.id
WHERE w.w2_status IN ('符合','改名後符合') AND w.duplicate_of IS NULL;
-- 每樣主檔食材出現在幾道 W2 可用食譜（W2 目標每樣 ≥10 道）
CREATE VIEW v_w2_ingredient_counts AS
SELECT m.name, m.category, COUNT(DISTINCT v.id) AS recipes,
       COUNT(DISTINCT v.id) FILTER (WHERE rm.role = '主要') AS main_recipes
FROM master_ingredients m
LEFT JOIN recipe_master_items rm ON rm.master_name = m.name
LEFT JOIN v_w2_recipes v ON v.id = rm.recipe_id
GROUP BY m.name, m.category;
