"""官方來源樣品與 CSV/ZIP 匯入純規則。沒有樣品不產生假數字。"""
import csv,hashlib,io,re,zipfile
from decimal import Decimal,InvalidOperation

SOURCE='https://data.gov.tw/dataset/8543'
NUTRIENTS=('energy','protein','carbs','fat','sugar','sodium','fiber')

def rank(row,q):
    exact=q.casefold() in [row['name'].casefold(),*(a.strip().casefold() for a in re.split(r'[,、，;；/|\n]',row['aliases']))]
    return (not exact,row['name'],row['id'])

def query_text(q):
    q=q.strip()
    if not 1<=len(q)<=80 or '\x00' in q:raise ValueError("q 必須為 1～80 字元")
    q.encode("utf-8")
    return q

def result_rows(rows,q):
    return [{**{k:row[k] for k in ('id','name','aliases','description')},
              'nutrients':{k:float(row[k]) if row[k] is not None else None for k in NUTRIENTS}}
            for row in sorted(rows,key=lambda r:rank(r,q))[:50]]

FIELDS={'熱量':('energy','kcal'),'粗蛋白':('protein','g'),'總碳水化合物':('carbs','g'),
        '粗脂肪':('fat','g'),'糖質總量':('sugar','g'),'鈉':('sodium','mg'),'膳食纖維':('fiber','g')}
REQUIRED={'整合編號','樣品名稱','分析項','含量單位','每100克含量'}
MAX_BYTES=100*1024*1024

def read_data(path):
    if path.stat().st_size>MAX_BYTES: raise ValueError('檔案超過 100 MiB')
    raw=path.read_bytes()
    digest=hashlib.sha256(raw).hexdigest()
    if zipfile.is_zipfile(io.BytesIO(raw)):
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            entries=[i for i in z.infolist() if not i.is_dir() and i.filename.lower().endswith('.csv')]
            if len(entries)!=1 or entries[0].file_size>MAX_BYTES: raise ValueError('ZIP 必須含單一 100 MiB 內 CSV')
            raw=z.read(entries[0])
    try: content=raw.decode('utf-8-sig')
    except UnicodeDecodeError: content=raw.decode('cp950')
    return content,digest

def parse(content,report=None):
    reader=csv.DictReader(io.StringIO(content),strict=True)
    fields=reader.fieldnames or []
    if len(fields)!=len(set(fields)) or not REQUIRED<=set(fields):raise ValueError('CSV 欄位不符官方契約或標題重複')
    if report is None:report={}
    report.update(rows=0,missing_key=0,other_analysis=0,unit_mismatch=0,missing_or_invalid=0)
    samples={}
    for line,row in enumerate(reader,2):
        report["rows"]+=1
        if None in row or any(row[k] is None for k in REQUIRED): raise ValueError(f'第 {line} 列格式不完整')
        ident,name=row['整合編號'].strip(),row['樣品名稱'].strip()
        if not ident or not name:
            report["missing_key"]+=1;continue
        if '\x00' in ident or '\x00' in name or len(ident)>100 or len(name)>200: raise ValueError(f'第 {line} 列 ID 或名稱過長')
        item=samples.setdefault(ident,dict(id=ident,name=name,aliases='',description='',**dict.fromkeys(NUTRIENTS)))
        if item['name']!=name: raise ValueError(f'樣品 {ident} 名稱衝突')
        for key,col in [('aliases','俗名'),('description','內容物描述')]:
            value=(row.get(col) or '').strip()
            if '\x00' in value: raise ValueError(f'樣品 {ident} 文字不合法')
            if value and item[key] and item[key]!=value: raise ValueError(f'樣品 {ident} 描述衝突')
            if value: item[key]=value
            if len(item[key].encode('utf-8'))>65535: raise ValueError(f'樣品 {ident} 文字過長')
        field=FIELDS.get(row['分析項'].strip())
        if not field:
            report["other_analysis"]+=1;continue
        key,unit=field
        actual=row['含量單位'].strip().lower()
        if {'公克':'g','毫克':'mg','大卡':'kcal'}.get(actual,actual)!=unit:
            report['unit_mismatch']+=1;continue
        try:
            v=Decimal(row['每100克含量'].strip())
            if not v.is_finite() or not 0<=v<100000000:
                report["missing_or_invalid"]+=1;continue
            v=v.quantize(Decimal('0.000001'))
            if v>=100000000: raise ValueError(f'樣品 {ident} 數值超過資料庫精度')
        except InvalidOperation:
            report["missing_or_invalid"]+=1;continue
        if item[key] is not None and item[key]!=v: raise ValueError(f'樣品 {ident} 的 {key} 重複數值衝突')
        item[key]=v
    valid=[r for r in samples.values() if any(r[k] is not None for k in NUTRIENTS)]
    if not valid: raise ValueError('無有效營養資料；請確認檔案格式與單位')
    report["samples"]=len(valid)
    report["coverage"]={k:sum(r[k] is not None for r in valid) for k in NUTRIENTS}
    return valid

