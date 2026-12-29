"""正式來源報價離線匯入規則：不抓取、不證明來源真實性、不取代 demo。"""
import csv,io,re,ipaddress,hashlib
from datetime import datetime,timezone
from decimal import Decimal,InvalidOperation
from urllib.parse import urlsplit
from ...kernel.numbers import decimal_number

COLUMNS=('store','product_name','price','currency','package_quantity','unit','source_url','observed_at','availability')
STORES={'全聯','家樂福','愛買','大全聯','好市多'}
STOCK={'in_stock','out_of_stock','unknown'}
MAX_ROWS=5000
MAX_BYTES=5*1024*1024

def source_url(value):
    value=value.strip()
    if not 1<=len(value)<=1000 or any(c.isspace() or ord(c)<32 or c=='\\' for c in value):raise ValueError('來源網址不合法')
    try:
        u=urlsplit(value)
        if u.scheme!='https' or not u.hostname or u.username or u.password or u.port not in (None,443):raise ValueError
        host=u.hostname.rstrip('.').lower()
        try: ip=ipaddress.ip_address(host)
        except ValueError:
            if '.' not in host or host.endswith(('.localhost','.local','.internal','.invalid','.test','.example')):raise ValueError
        else:
            if not ip.is_global:raise ValueError
    except ValueError:raise ValueError('來源須為公開 HTTPS 網址（不含帳密）') from None
    return value

def decimal_text(v,places):
    if not re.fullmatch(r'[0-9]+(?:\.[0-9]+)?',v) or len(v)>40:raise ValueError('數值格式不合法')
    try:return decimal_number(Decimal(v),places)
    except (ValueError,InvalidOperation):raise ValueError('正數、上限或精度不符') from None

def name(value,maxlen):
    value=value.strip()
    if not 1<=len(value)<=maxlen or any(ord(c)<32 for c in value):raise ValueError('字串長度或控制字元不合法')
    return value

def timestamp(v,now):
    # 必須明確時區，不接受只有日期、無時區或未來報價。
    if not re.fullmatch(r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?(?:Z|[+-]\d{2}:\d{2})',v):raise ValueError('observed_at 須為含時區 ISO 8601')
    d=datetime.fromisoformat(v.replace('Z','+00:00')).astimezone(timezone.utc)
    if d.year<2000 or d>now:raise ValueError('觀測時間不合法或在未來')
    return d

def key(row):
    return tuple(row[x] for x in ('store','product_name','unit','package_quantity'))

def parse_verified_csv(content,now=None):
    now=now or datetime.now(timezone.utc)
    reader=csv.DictReader(io.StringIO(content),strict=True)
    if tuple(reader.fieldnames or [])!=COLUMNS:raise ValueError('CSV 欄位或順序不符模板')
    result=[];seen=set()
    for index,r in enumerate(reader,2):
        if len(result)>=MAX_ROWS:raise ValueError(f'最多 {MAX_ROWS} 筆')
        try:
            if None in r or any(v is None for v in r.values()):raise ValueError('欄位缺漏')
            if r['store'] not in STORES or r['currency']!='TWD' or r['availability'] not in STOCK:raise ValueError('賣場、幣別或供貨狀態不符契約')
            row=dict(store=r['store'],product_name=name(r['product_name'],80),
                     price=decimal_text(r['price'],2),currency='TWD',package_quantity=decimal_text(r['package_quantity'],3),
                     unit=name(r['unit'],30),source_type='verified',source_url=source_url(r['source_url']),
                     observed_at=timestamp(r['observed_at'],now),availability=r['availability'])
            k=key(row)
            if k in seen:raise ValueError('同批複合鍵重複')
            seen.add(k);result.append(row)
        except ValueError as e:raise ValueError(f'第 {index} 列：{e}') from None
    if not result:raise ValueError('沒有報價列；不允許用空檔清除資料')
    return result

def read_verified_file(path):
    with path.open('rb') as f:raw=f.read(MAX_BYTES+1)
    if len(raw)>MAX_BYTES:raise ValueError('CSV 超過 5 MiB')
    return parse_verified_csv(raw.decode('utf-8-sig')),hashlib.sha256(raw).hexdigest()

def decision(old,new):
    """同一 verified 複合鍵：新觀測可更新，相同內容可重送，拒絕回溯覆蓋。"""
    if old is None:return 'insert'
    if old['observed_at']>new['observed_at']:raise ValueError('禁止用較舊觀測覆蓋新報價')
    if old['observed_at']==new['observed_at']:
        if any(old[k]!=new[k] for k in ('price','currency','availability','source_url')):
            raise ValueError('同一觀測時間內容衝突')
        return 'unchanged'
    return 'update'
