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

# ── W1 新增：到期分級 ──────────────────────────────────────────────
# 原本的 expiry_status 只有 expired / expiring / fresh 三種，畫面很難分出「今天就要用」和「這週內用完就好」。
# 這裡再細分成五級，讓前端可以用不同顏色提醒；舊的 status 欄位完全不變（向下相容）。
EXPIRY_LEVELS={
    "expired":"已過期",
    "today":"今天到期",
    "soon":"3 天內到期",
    "week":"7 天內到期",
    "fresh":"新鮮",
    "unknown":"未填效期",
    "depleted":"已用完",
}

def expiry_level(stock,expiry,today):
    """回傳 (level, days_left)。純函式：只看參數，不讀資料庫，方便測試。

    days_left＝到期日減今天（已過期為負數）；沒有效期或已用完時為 None。
    """
    if stock=="depleted": return "depleted",None
    if expiry is None: return "unknown",None
    days_left=(expiry-today).days
    if days_left<0: level="expired"
    elif days_left==0: level="today"
    elif days_left<=3: level="soon"
    elif days_left<=7: level="week"
    else: level="fresh"
    return level,days_left

# ── W1 新增：浪費統計 ──────────────────────────────────────────────
def ending(stock,deleted_on,depleted_on):
    """食材的結束日與結束方式 (ended_on, ended_how)。純函式。

    已用完且有用完紀錄時，一律以用完日為準：先用完、之後才刪除紀錄（清理清單）不能算成「過期後刪除」。
    已用完但沒有用完紀錄的舊資料：有刪除日就用刪除日，否則 ended_on 為 None（不列入期間統計）。
    """
    if stock=="depleted" and depleted_on is not None: return depleted_on,"depleted"
    if deleted_on is not None: return deleted_on,"deleted"
    if stock=="depleted": return None,"depleted"
    return None,None

def waste_summary(items,today,days=30):
    """統計最近 days 天內「過期後才被用完或刪除」的食材，也就是可能被浪費掉的食材。

    items：dict 串列，每筆有 name、expiry_date（date 或 None）、ended_on（用完或刪除的日期）、
           ended_how（"depleted" 或 "deleted"）。還沒結束的食材 ended_on 為 None。
    回傳 total_ended（期間內結束的食材數）、wasted（其中過期才結束的數量）、waste_rate（0～1）、
         still_expired（目前仍標示有剩餘但已過期的數量）、top_wasted（最常浪費的品名前 5 名）。
    注意：過期後才標示用完，不一定代表真的丟掉，所以畫面上稱為「可能浪費」。
    """
    from collections import Counter
    # 「最近 days 天」含今天：today-(days-1) ～ today，共 days 個日期。
    start=today-timedelta(days=days-1)
    ended=[i for i in items if i["ended_on"] is not None and start<=i["ended_on"]<=today]
    wasted=[i for i in ended if i["expiry_date"] is not None and i["ended_on"]>i["expiry_date"]]
    # ended_how 是 None 才代表「還有剩」；已用完但找不到用完日期的舊資料（ended_on 為 None）不能算進來。
    still=[i for i in items if i["ended_how"] is None and i["expiry_date"] is not None and i["expiry_date"]<today]
    top=Counter(i["name"] for i in wasted).most_common(5)
    return {"days":days,"total_ended":len(ended),"wasted":len(wasted),
            "waste_rate":round(len(wasted)/len(ended),3) if ended else 0.0,
            "still_expired":len(still),
            "top_wasted":[{"name":n,"count":c} for n,c in top]}
