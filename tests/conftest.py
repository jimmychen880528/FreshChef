"""測試一律不連外部食譜（網路食譜、TheMealDB）與雲端 LLM（Gemini），即使本機 .env 有開。

必須在匯入 backend 之前設定：backend.kernel.db 的 load_dotenv 不會覆蓋已存在的環境變數。
需要這些來源的測試用假的 source 或 patch.dict 自己設定。
"""
import os

os.environ["WEB_RECIPES_ENABLED"]="0"
os.environ["MEALDB_ENABLED"]="0"
os.environ["GEMINI_LLM_ENABLED"]="0"   # 不呼叫雲端 LLM；需要時用假的 client
# 本機 .env 的 Qwen 與 Gemini 金鑰也不讀：否則推薦會真的呼叫本機 Qwen（ranked_by 變成 ai），
# 圖片辨識會當成已設定而要求同意（400），和 CI 沒有 .env 時的結果不同。設成空字串，load_dotenv 就不會再填。
os.environ["OLLAMA_BASE_URL"]=""
os.environ["OLLAMA_MODEL"]=""
os.environ["GEMINI_API_KEY"]=""
