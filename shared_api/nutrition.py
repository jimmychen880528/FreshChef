import csv, io, json, zipfile, sys
from pathlib import Path
from flask import request, jsonify
FILE=Path(__file__).with_name('nutrition_data.json')
SOURCE='https://data.gov.tw/dataset/8543'
FIELDS={'熱量':('energy','kcal'),'粗蛋白':('protein','g'),'總碳水化合物':('carbs','g'),'粗脂肪':('fat','g'),'糖質總量':('sugar','g'),'鈉':('sodium','mg'),'膳食纖維':('fiber','g')}
def import_csv(path):
    raw=Path(path).read_bytes()
    if zipfile.is_zipfile(io.BytesIO(raw)):
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            names=[n for n in z.namelist() if n.lower().endswith('.csv')]
            if len(names)!=1: raise ValueError('請提供單一官方 CSV')
            raw=z.read(names[0])
    try: txt=raw.decode('utf-8-sig')
    except UnicodeDecodeError: txt=raw.decode('cp950')
    reader=csv.DictReader(io.StringIO(txt)); required={'整合編號','樣品名稱','分析項','含量單位','每100克含量'}
    if not required.issubset(reader.fieldnames or []): raise ValueError('CSV 欄位不符官方資料集')
    items={}
    for r in reader:
        code=r['整合編號'].strip(); name=r['樣品名稱'].strip()
        if not code or not name: continue
        x=items.setdefault(code,{'id':code,'name':name,'aliases':r.get('俗名',''),'description':r.get('內容物描述',''),'nutrients':{k:None for k,u in FIELDS.values()}})
        field=FIELDS.get(r['分析項'].strip())
        if field:
            k,u=field; unit=r['含量單位'].strip().lower(); unit={'公克':'g','毫克':'mg','大卡':'kcal'}.get(unit,unit)
            if unit!=u: continue
            try:
                v=float(r['每100克含量']); x['nutrients'][k]=v if 0<=v<float('inf') else None
            except (ValueError,TypeError): pass
    if not items or not any(any(v is not None for v in x['nutrients'].values()) for x in items.values()): raise ValueError('未取得有效營養資料')
    FILE.write_text(json.dumps(list(items.values()),ensure_ascii=False),encoding='utf-8'); print('匯入樣品數:',len(items))
def register_nutrition(app):
    @app.get('/api/v1/nutrition')
    def nutrition():
        q=request.args.get('q','').strip()
        if not q or len(q)>80: return jsonify(error='請輸入食材名稱'),400
        if not FILE.exists(): return jsonify(error='尚未匯入食藥署營養資料'),503
        try: items=json.loads(FILE.read_text(encoding='utf-8'))
        except (OSError,ValueError): return jsonify(error='營養資料無法讀取'),503
        matches=[x for x in items if q in x['name'] or q in (x.get('aliases') or '')]
        matches.sort(key=lambda x:(x['name']!=q,x['name']))
        return jsonify(items=matches[:50],source=SOURCE,basis_g=100)
if __name__=='__main__': import_csv(sys.argv[1])
