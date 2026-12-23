"""測試一律不連外部食譜（網路食譜、TheMealDB）與雲端 LLM（Gemini），即使本機 .env 有開。

必須在匯入 backend 之前設定：backend.db 的 load_dotenv 不會覆蓋已存在的環境變數。
需要這些來源的測試用假的 source 或 patch.dict 自己設定。
"""
import os

os.environ["WEB_RECIPES_ENABLED"]="0"
os.environ["MEALDB_ENABLED"]="0"
os.environ["GEMINI_LLM_ENABLED"]="0"   # 不呼叫雲端 LLM；需要時用假的 client
