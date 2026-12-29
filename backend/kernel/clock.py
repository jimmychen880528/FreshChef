"""時間來源（Clock）：服務層不直接呼叫 date.today()，改由 Depends 注入，測試時可換成固定日期。"""
from datetime import date,datetime,timedelta,timezone
from typing import Protocol

# 台灣時間 UTC+8（沒有日光節約），與 inventory_rules.today_tw 一致。
TW=timezone(timedelta(hours=8))

def today_tw()->date:
    """Taipei's current date (UTC+8, no daylight saving)."""
    return datetime.now(TW).date()

class Clock(Protocol):
    def today(self)->date: ...

class TaiwanClock:
    """正式環境用：回傳台灣今天的日期。"""
    def today(self)->date:
        return datetime.now(TW).date()

class FixedClock:
    """測試用：永遠回傳指定的日期。"""
    def __init__(self,day:date):
        self.day=day
    def today(self)->date:
        return self.day

def get_clock()->Clock:
    """FastAPI Depends 用的工廠；測試以 app.dependency_overrides[get_clock] 替換。"""
    return TaiwanClock()
