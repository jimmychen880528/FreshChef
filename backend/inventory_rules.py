"""依 Asia/Taipei 日期計算效期，不代表食用安全。"""
from datetime import datetime,timedelta,timezone

def today_tw():
    return datetime.now(timezone(timedelta(hours=8))).date()

def expiry_status(stock,expiry,today,days=3):
    if stock=="depleted": return "depleted"
    if expiry is None: return "unknown"
    if expiry<today: return "expired"
    return "expiring" if (expiry-today).days<=days else "fresh"

