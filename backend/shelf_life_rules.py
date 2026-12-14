"""保存期限規則：CSV 驗證與效期估算的純函式；不連 DB、不呼叫 AI。

規則只來自人工查證過來源的 CSV（每列都有 source_quote）。查不到就回 None，絕不推估。
"""
import csv,io,hashlib
from datetime import date,timedelta
from .recipe_rules import norm
from .synonyms import canonical
from .verified_price_rules import source_url

COLUMNS=('food_name','category','storage','opened','days_min','days_max','tip',
         'source_name','source_url','license','source_quote','checked_on')
STORAGES=('refrigerated','frozen','room_temperature')
MAX_DAYS=3650
MAX_ROWS=2000
MAX_BYTES=1024*1024
NO_RULE_BASIS='尚無可核驗的保存期限規則，請依產品標示或人工確認'
WARNING='僅供參考，不代表食用安全'

def _text(value,field,maxlen,required=True):
    value=(value or '').strip()
    if required and not value: raise ValueError(f'{field} 不可空白')
    if len(value)>maxlen or any(ord(c)<32 for c in value): raise ValueError(f'{field} 長度或控制字元不合法')
    return value

def _days(value,field):
    if not value.isdigit() or len(value)>4: raise ValueError(f'{field} 必須是非負整數')
    n=int(value)
    if n>MAX_DAYS: raise ValueError(f'{field} 不可超過 {MAX_DAYS}')
    return n

def rule_key(row):
    """同一目標＋儲存方式＋開封狀態只允許一條規則。"""
    target=('food',norm(row['food_name'])) if row['food_name'] else ('category',norm(row['category']))
    return (*target,row['storage'],row['opened'])

def parse_rules_csv(content,today=None):
    today=today or date.today()
    reader=csv.DictReader(io.StringIO(content),strict=True)
    if tuple(reader.fieldnames or [])!=COLUMNS: raise ValueError('CSV 欄位或順序不符')
    rows=[];seen=set()
    for line,r in enumerate(reader,2):
        try:
            if len(rows)>=MAX_ROWS: raise ValueError(f'最多 {MAX_ROWS} 筆')
            if None in r or any(v is None for v in r.values()): raise ValueError('欄位數不符')
            food=_text(r['food_name'],'food_name',80,False)
            category=_text(r['category'],'category',40,False)
            if bool(food)==bool(category): raise ValueError('food_name 與 category 必須恰好填一個')
            if r['storage'] not in STORAGES: raise ValueError('storage 不合法')
            if r['opened'] not in ('true','false'): raise ValueError('opened 只接受 true/false')
            lo,hi=_days(r['days_min'],'days_min'),_days(r['days_max'],'days_max')
            if lo>hi: raise ValueError('days_min 不可大於 days_max')
            try: checked=date.fromisoformat(r['checked_on'])
            except ValueError: raise ValueError('checked_on 須為 YYYY-MM-DD') from None
            if checked>today or checked.year<2000: raise ValueError('checked_on 不可在未來')
            row=dict(food_name=food or None,category=category or None,storage=r['storage'],
                     opened=r['opened']=='true',days_min=lo,days_max=hi,
                     tip=_text(r['tip'],'tip',500),source_name=_text(r['source_name'],'source_name',300),
                     source_url=source_url(r['source_url']),license=_text(r['license'],'license',300),
                     source_quote=_text(r['source_quote'],'source_quote',2000),checked_on=checked)
            key=rule_key(row)
            if key in seen: raise ValueError('同一目標、儲存方式與開封狀態重複')
            seen.add(key);rows.append(row)
        except ValueError as e: raise ValueError(f'第 {line} 列：{e}') from None
    if not rows: raise ValueError('沒有規則列；不允許用空檔清除資料')
    return rows

def read_rules_file(path):
    with path.open('rb') as f: raw=f.read(MAX_BYTES+1)
    if len(raw)>MAX_BYTES: raise ValueError('CSV 超過 1 MiB')
    return parse_rules_csv(raw.decode('utf-8-sig')),hashlib.sha256(raw).hexdigest()

def find_rule(rules,name,storage,opened,catalog_category_ids=(),category_ids=()):
    """依序查找：品名精確比對 → 食材目錄品項的分類 → 食材／請求帶入的分類。

    rules：dict 列表，含 id/food_name/category_id/storage/opened/days_min/tip/source_name。
    只比對相同 storage 與 opened 的規則；同一層多條規則取 days_min 最小者（較保守）。查不到回 None。
    """
    usable=[r for r in rules if r['storage']==storage and r['opened']==opened]
    named=[r for r in usable if r['food_name'] is not None]
    # 先試原名；找不到才試同義詞的標準名（例：鮮奶→牛奶）。規則名稱本身不做同義詞展開，
    # 所以「盒裝豆腐」的規則不會被套到「板豆腐」或「豆腐」。
    by_name=[r for r in named if norm(r['food_name'])==norm(name)] or \
            [r for r in named if norm(r['food_name'])==canonical(name)]
    catalog,own=set(catalog_category_ids),set(category_ids)
    layers=(by_name,
            [r for r in usable if r['category_id'] is not None and r['category_id'] in catalog],
            [r for r in usable if r['category_id'] is not None and r['category_id'] in own])
    for layer in layers:
        if layer: return min(layer,key=lambda r:(r['days_min'],r.get('id') or 0))
    return None

def estimate_expiry(rules,name,storage,purchase_date,opened_date=None,catalog_category_ids=(),category_ids=()):
    """有開封日只用開封規則並從開封日起算；不拿未開封規則代替開封，也不推估。查不到回 None。"""
    opened=opened_date is not None
    rule=find_rule(rules,name,storage,opened,catalog_category_ids,category_ids)
    if rule is None: return None
    try: estimated=(opened_date if opened else purchase_date)+timedelta(days=rule['days_min'])
    except OverflowError: return None
    return {'estimated_date':estimated.isoformat(),'basis':'來源：'+rule['source_name'],
            'tip':rule['tip'],'warning':WARNING}

def lookup_tip(rules,name,storage,opened,catalog_category_ids=(),category_ids=()):
    """到期提醒用的保鮮建議。tip 只是建議、不是日期，所以已開封但沒有開封規則時，可退回未開封規則的 tip。"""
    if storage is None: return None
    rule=find_rule(rules,name,storage,opened,catalog_category_ids,category_ids)
    if rule is None and opened:
        rule=find_rule(rules,name,storage,False,catalog_category_ids,category_ids)
    return rule['tip'] if rule else None

def no_rule():
    return {'estimated_date':None,'basis':NO_RULE_BASIS,'warning':WARNING}
