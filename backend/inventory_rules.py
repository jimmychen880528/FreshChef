"""依 Asia/Taipei 日期計算效期，不代表食用安全。"""
from datetime import datetime,timedelta,timezone

def today_tw():
    return datetime.now(timezone(timedelta(hours=8))).date()

def expiry_status(stock,expiry,today,days=3):
    if stock=="depleted": return "depleted"
    if expiry is None: return "unknown"
    if expiry<today: return "expired"
    return "expiring" if (expiry-today).days<=days else "fresh"

def stock_transition(old,new,confirm=False):
    """庫存狀態轉換決策（純函式）。
    reject：已用完不可恢復有剩餘。
    change：狀態改變，寫 usage log 並更新 updated_at。
    confirm：consume 對 remaining 再送 remaining，代表使用者剛確認「還有剩」；只更新 updated_at，不寫 log。
    noop：其他相同狀態（PATCH 送相同 stock_status、depleted 重送 depleted），不更新任何欄位。
    """
    if old=="depleted" and new=="remaining": return "reject"
    if old!=new: return "change"
    if confirm and new=="remaining": return "confirm"
    return "noop"
