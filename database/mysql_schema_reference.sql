-- FreshChef V1.3.5 | MySQL 8.0.16+ | 不刪除既有資料

CREATE DATABASE IF NOT EXISTS freshchef CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;

USE freshchef;

SET NAMES utf8mb4;

SET time_zone = '+00:00';

-- 會員
CREATE TABLE IF NOT EXISTS users (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
  email VARCHAR(254) NOT NULL UNIQUE,
  password_hash VARCHAR(255) NOT NULL,
  display_name VARCHAR(100) NOT NULL,
  avatar_url VARCHAR(1000) NULL,
  last_login DATETIME(6) NULL,
  created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  updated_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6)
) ENGINE=InnoDB;

-- 管理者
CREATE TABLE IF NOT EXISTS admins (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
  username VARCHAR(100) NOT NULL UNIQUE,
  password_hash VARCHAR(255) NOT NULL,
  created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6)
) ENGINE=InnoDB;

-- 登入憑證或重設憑證
CREATE TABLE IF NOT EXISTS user_sessions (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
  user_id BIGINT UNSIGNED NOT NULL,
  token_hash CHAR(64) NOT NULL UNIQUE,
  expires_at DATETIME(6) NOT NULL,
  revoked_at DATETIME(6) NULL,
  created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE RESTRICT
) ENGINE=InnoDB;

-- 登入憑證或重設憑證
CREATE TABLE IF NOT EXISTS admin_sessions (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
  admin_id BIGINT UNSIGNED NOT NULL,
  token_hash CHAR(64) NOT NULL UNIQUE,
  expires_at DATETIME(6) NOT NULL,
  revoked_at DATETIME(6) NULL,
  created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  FOREIGN KEY (admin_id) REFERENCES admins (id) ON DELETE RESTRICT
) ENGINE=InnoDB;

-- 登入憑證或重設憑證
CREATE TABLE IF NOT EXISTS password_resets (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
  user_id BIGINT UNSIGNED NOT NULL,
  token_hash CHAR(64) NOT NULL UNIQUE,
  expires_at DATETIME(6) NOT NULL,
  revoked_at DATETIME(6) NULL,
  created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE RESTRICT
) ENGINE=InnoDB;

-- 家庭人數設定
CREATE TABLE IF NOT EXISTS family_settings (
  user_id BIGINT UNSIGNED NOT NULL PRIMARY KEY,
  servings TINYINT UNSIGNED NOT NULL DEFAULT 2,
  updated_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
  FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE RESTRICT,
  CHECK (servings BETWEEN 1 AND 12)
) ENGINE=InnoDB;

-- 家庭成員
CREATE TABLE IF NOT EXISTS family_members (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
  user_id BIGINT UNSIGNED NOT NULL,
  name VARCHAR(100) NOT NULL,
  notes TEXT NULL,
  created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  updated_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
  FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE RESTRICT,
  UNIQUE (user_id,id)
) ENGINE=InnoDB;

-- 過敏忌口與不喜歡
CREATE TABLE IF NOT EXISTS member_food_restrictions (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
  member_id BIGINT UNSIGNED NOT NULL,
  kind ENUM('allergen','avoid','dislike') NOT NULL,
  name VARCHAR(100) NOT NULL,
  FOREIGN KEY (member_id) REFERENCES family_members (id) ON DELETE RESTRICT,
  UNIQUE (member_id,kind,name)
) ENGINE=InnoDB;

-- 食材類別
CREATE TABLE IF NOT EXISTS food_categories (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
  name VARCHAR(100) NOT NULL UNIQUE,
  active BOOLEAN NOT NULL DEFAULT TRUE,
  created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  updated_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6)
) ENGINE=InnoDB;

-- 廚具主檔
CREATE TABLE IF NOT EXISTS kitchenware_catalog (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
  name VARCHAR(100) NOT NULL UNIQUE,
  active BOOLEAN NOT NULL DEFAULT TRUE,
  created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  updated_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6)
) ENGINE=InnoDB;

-- 食材品種字典
CREATE TABLE IF NOT EXISTS food_catalog (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
  name VARCHAR(100) NOT NULL,
  default_unit VARCHAR(30) NULL,
  created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6)
) ENGINE=InnoDB;

-- 字典分類關聯
CREATE TABLE IF NOT EXISTS food_catalog_categories (
  catalog_id BIGINT UNSIGNED NOT NULL,
  category_id BIGINT UNSIGNED NOT NULL,
  FOREIGN KEY (catalog_id) REFERENCES food_catalog (id) ON DELETE RESTRICT,
  FOREIGN KEY (category_id) REFERENCES food_categories (id) ON DELETE RESTRICT,
  PRIMARY KEY (catalog_id,category_id)
) ENGINE=InnoDB;

-- 會員食材庫存
CREATE TABLE IF NOT EXISTS ingredients (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
  user_id BIGINT UNSIGNED NOT NULL,
  catalog_id BIGINT UNSIGNED NULL,
  name VARCHAR(80) NOT NULL,
  storage ENUM('refrigerated','frozen','room_temperature') NULL,
  stock_status ENUM('remaining','depleted') NOT NULL DEFAULT 'remaining',
  purchase_date DATE NULL,
  expiry_date DATE NULL,
  opened_date DATE NULL,
  expiry_source ENUM('label','estimated','unknown') NOT NULL DEFAULT 'unknown',
  notes TEXT NULL,
  deleted_at DATETIME(6) NULL,
  created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  updated_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
  FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE RESTRICT,
  FOREIGN KEY (catalog_id) REFERENCES food_catalog (id) ON DELETE RESTRICT,
  UNIQUE (user_id,id),
  INDEX ix_ingredients_expiry (user_id,stock_status,deleted_at,expiry_date)
) ENGINE=InnoDB;

-- 食材多選分類
CREATE TABLE IF NOT EXISTS ingredient_categories (
  ingredient_id BIGINT UNSIGNED NOT NULL,
  category_id BIGINT UNSIGNED NOT NULL,
  FOREIGN KEY (ingredient_id) REFERENCES ingredients (id) ON DELETE RESTRICT,
  FOREIGN KEY (category_id) REFERENCES food_categories (id) ON DELETE RESTRICT,
  PRIMARY KEY (ingredient_id,category_id)
) ENGINE=InnoDB;

-- 會員擁有廚具
CREATE TABLE IF NOT EXISTS user_kitchenware (
  user_id BIGINT UNSIGNED NOT NULL,
  kitchenware_id BIGINT UNSIGNED NOT NULL,
  created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE RESTRICT,
  FOREIGN KEY (kitchenware_id) REFERENCES kitchenware_catalog (id) ON DELETE RESTRICT,
  PRIMARY KEY (user_id,kitchenware_id)
) ENGINE=InnoDB;

-- 官方營養樣品
CREATE TABLE IF NOT EXISTS food_nutrition (
  id VARCHAR(100) NOT NULL PRIMARY KEY,
  name VARCHAR(200) NOT NULL,
  aliases TEXT NOT NULL,
  description TEXT NOT NULL,
  energy DECIMAL(14,6) NULL,
  protein DECIMAL(14,6) NULL,
  carbs DECIMAL(14,6) NULL,
  fat DECIMAL(14,6) NULL,
  sugar DECIMAL(14,6) NULL,
  sodium DECIMAL(14,6) NULL,
  fiber DECIMAL(14,6) NULL,
  source_url VARCHAR(1000) NOT NULL,
  source_version VARCHAR(100) NOT NULL,
  imported_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  INDEX ix_nutrition_name (name),
  CHECK (energy >= 0),
  CHECK (protein >= 0),
  CHECK (carbs >= 0),
  CHECK (fat >= 0),
  CHECK (sugar >= 0),
  CHECK (sodium >= 0),
  CHECK (fiber >= 0)
) ENGINE=InnoDB;

-- AI 推薦請求與模型紀錄
CREATE TABLE IF NOT EXISTS recipe_recommendations (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
  user_id BIGINT UNSIGNED NOT NULL,
  request_json JSON NOT NULL,
  model VARCHAR(100) NULL,
  prompt_version VARCHAR(50) NULL,
  status VARCHAR(30) NOT NULL,
  created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE RESTRICT,
  UNIQUE (user_id,id)
) ENGINE=InnoDB;

-- 會員專屬食譜
CREATE TABLE IF NOT EXISTS recipes (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
  user_id BIGINT UNSIGNED NOT NULL,
  recommendation_id BIGINT UNSIGNED NULL,
  title VARCHAR(200) NOT NULL,
  image_url VARCHAR(1000) NULL,
  servings SMALLINT UNSIGNED NOT NULL,
  minutes SMALLINT UNSIGNED NULL,
  difficulty ENUM('easy','medium','hard') NOT NULL,
  warnings JSON NULL,
  created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE RESTRICT,
  FOREIGN KEY (user_id,recommendation_id) REFERENCES recipe_recommendations (user_id,id) ON DELETE RESTRICT,
  UNIQUE (user_id,id),
  CHECK (servings > 0),
  CHECK (minutes > 0)
) ENGINE=InnoDB;

-- 食譜建議食材
CREATE TABLE IF NOT EXISTS recipe_ingredients (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
  user_id BIGINT UNSIGNED NOT NULL,
  recipe_id BIGINT UNSIGNED NOT NULL,
  ingredient_id BIGINT UNSIGNED NULL,
  name VARCHAR(80) NOT NULL,
  quantity DECIMAL(12,3) NOT NULL,
  unit VARCHAR(30) NOT NULL,
  available BOOLEAN NOT NULL,
  FOREIGN KEY (user_id,recipe_id) REFERENCES recipes (user_id,id) ON DELETE RESTRICT,
  FOREIGN KEY (user_id,ingredient_id) REFERENCES ingredients (user_id,id) ON DELETE RESTRICT,
  CHECK (quantity > 0)
) ENGINE=InnoDB;

-- 料理步驟
CREATE TABLE IF NOT EXISTS recipe_steps (
  recipe_id BIGINT UNSIGNED NOT NULL,
  step_no SMALLINT UNSIGNED NOT NULL,
  instruction TEXT NOT NULL,
  FOREIGN KEY (recipe_id) REFERENCES recipes (id) ON DELETE RESTRICT,
  PRIMARY KEY (recipe_id,step_no),
  CHECK (step_no > 0)
) ENGINE=InnoDB;

-- 食譜所需廚具
CREATE TABLE IF NOT EXISTS recipe_kitchenware (
  recipe_id BIGINT UNSIGNED NOT NULL,
  kitchenware_id BIGINT UNSIGNED NOT NULL,
  FOREIGN KEY (recipe_id) REFERENCES recipes (id) ON DELETE RESTRICT,
  FOREIGN KEY (kitchenware_id) REFERENCES kitchenware_catalog (id) ON DELETE RESTRICT,
  PRIMARY KEY (recipe_id,kitchenware_id)
) ENGINE=InnoDB;

-- 料理完成與防重送
CREATE TABLE IF NOT EXISTS cooking_history (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
  user_id BIGINT UNSIGNED NOT NULL,
  recipe_id BIGINT UNSIGNED NOT NULL,
  request_id CHAR(36) NOT NULL,
  request_hash CHAR(64) NOT NULL,
  result_json JSON NOT NULL,
  created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  FOREIGN KEY (user_id,recipe_id) REFERENCES recipes (user_id,id) ON DELETE RESTRICT,
  UNIQUE (user_id,request_id),
  UNIQUE (user_id,id)
) ENGINE=InnoDB;

-- 食材狀態異動紀錄
CREATE TABLE IF NOT EXISTS ingredient_usage_logs (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
  user_id BIGINT UNSIGNED NOT NULL,
  ingredient_id BIGINT UNSIGNED NOT NULL,
  cooking_id BIGINT UNSIGNED NULL,
  before_status ENUM('remaining','depleted') NOT NULL,
  after_status ENUM('remaining','depleted') NOT NULL,
  created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  FOREIGN KEY (user_id,ingredient_id) REFERENCES ingredients (user_id,id) ON DELETE RESTRICT,
  FOREIGN KEY (user_id,cooking_id) REFERENCES cooking_history (user_id,id) ON DELETE RESTRICT
) ENGINE=InnoDB;

-- 到期提醒
CREATE TABLE IF NOT EXISTS notifications (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
  user_id BIGINT UNSIGNED NOT NULL,
  ingredient_id BIGINT UNSIGNED NOT NULL,
  type ENUM('expiring','expired') NOT NULL,
  message VARCHAR(500) NOT NULL,
  `read` BOOLEAN NOT NULL DEFAULT FALSE,
  expiry_date DATE NOT NULL,
  created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  FOREIGN KEY (user_id,ingredient_id) REFERENCES ingredients (user_id,id) ON DELETE RESTRICT,
  UNIQUE (user_id,ingredient_id,type,expiry_date)
) ENGINE=InnoDB;

-- 辨識結果紀錄
CREATE TABLE IF NOT EXISTS ocr_records (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
  user_id BIGINT UNSIGNED NOT NULL,
  result_json JSON NOT NULL,
  status VARCHAR(30) NOT NULL,
  created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE RESTRICT
) ENGINE=InnoDB;

-- 採買項目
CREATE TABLE IF NOT EXISTS shopping_items (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
  user_id BIGINT UNSIGNED NOT NULL,
  name VARCHAR(100) NOT NULL,
  quantity DECIMAL(12,3) NOT NULL,
  unit VARCHAR(30) NOT NULL,
  checked BOOLEAN NOT NULL DEFAULT FALSE,
  created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  updated_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
  FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE RESTRICT,
  CHECK (quantity > 0 AND quantity <= 999999),
  INDEX ix_shop_lookup (user_id,checked,name,unit)
) ENGINE=InnoDB;

-- 賣場報價
CREATE TABLE IF NOT EXISTS price_comparisons (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
  store VARCHAR(100) NOT NULL,
  product_name VARCHAR(200) NOT NULL,
  price DECIMAL(12,2) NOT NULL,
  currency CHAR(3) NOT NULL DEFAULT 'TWD',
  package_quantity DECIMAL(12,3) NOT NULL,
  unit VARCHAR(30) NOT NULL,
  source_type ENUM('demo','verified') NOT NULL DEFAULT 'demo',
  source_url VARCHAR(1000) NULL,
  observed_at DATETIME(6) NULL,
  availability ENUM('in_stock','out_of_stock','unknown') NOT NULL DEFAULT 'unknown',
  CHECK (price > 0 AND price <= 999999),
  CHECK (package_quantity > 0 AND package_quantity <= 999999),
  CHECK ((source_type = 'demo' AND source_url IS NULL AND observed_at IS NULL) OR (source_type = 'verified' AND source_url IS NOT NULL AND observed_at IS NOT NULL)),
  UNIQUE (source_type,store,product_name,unit,package_quantity),
  INDEX ix_price_search (product_name,unit,source_type)
) ENGINE=InnoDB;

-- 管理者操作紀錄
CREATE TABLE IF NOT EXISTS admin_logs (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
  admin_id BIGINT UNSIGNED NULL,
  actor VARCHAR(254) NOT NULL,
  action VARCHAR(100) NOT NULL,
  result VARCHAR(30) NOT NULL,
  detail TEXT NULL,
  created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  FOREIGN KEY (admin_id) REFERENCES admins (id) ON DELETE RESTRICT,
  INDEX ix_admin_logs_time (created_at)
) ENGINE=InnoDB;


-- 每週晚餐計畫：不可因報價或食譜更新改寫歷史快照。
CREATE TABLE IF NOT EXISTS weekly_meal_plans (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
  user_id BIGINT UNSIGNED NOT NULL,
  budget DECIMAL(12,2) NOT NULL,
  people TINYINT UNSIGNED NOT NULL,
  scope ENUM('dinner') NOT NULL DEFAULT 'dinner',
  estimated_total DECIMAL(12,2) NOT NULL,
  days JSON NOT NULL,
  purchases JSON NOT NULL,
  created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE RESTRICT,
  UNIQUE (user_id,id),
  INDEX ix_weekly_user_created (user_id,created_at),
  CHECK (budget BETWEEN 1 AND 1000000),
  CHECK (people BETWEEN 1 AND 12),
  CHECK (estimated_total >= 0 AND estimated_total <= budget),
  CHECK (JSON_TYPE(days) = 'ARRAY' AND JSON_LENGTH(days) = 7),
  CHECK (JSON_TYPE(purchases) = 'ARRAY' AND JSON_LENGTH(purchases) > 0)
) ENGINE=InnoDB;
