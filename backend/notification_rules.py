"""不含 DB 的通知判定；站內通知在讀取時生成，並非背景推播。"""
from datetime import timedelta

def notification_type(stock_status,deleted_at,expiry_date,today,days):
    if deleted_at is not None or stock_status!="remaining" or expiry_date is None:
        return None
    if expiry_date<today: return "expired"
    if expiry_date<=today+timedelta(days=days): return "expiring"
    return None

def notification_message(name,kind,expiry_date):
    label="已過期" if kind=="expired" else "即將到期"
    return f"{name} {label}（效期 {expiry_date.isoformat()}）"
