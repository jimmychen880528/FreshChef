"""維運者手動匯入人工查證來源的保存期限規則；預設只預檢。

不會被 migration、seed 或部署流程自動執行。資料需經核可後才以 --apply --confirm-source 寫入。
寫入採整批取代：同一交易內刪除舊規則、寫入 CSV 全部規則，任何錯誤即整批回滾。
"""
import argparse,csv,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from backend.shelf_life_rules import read_rules_file

def resolve_categories(rows,categories):
    """categories：{分類名稱: id}。分類名稱必須已存在，不自動建立主檔。"""
    by_name={name.casefold():ident for name,ident in categories.items()}
    resolved=[]
    for row in rows:
        out={k:v for k,v in row.items() if k!='category'}
        out['category_id']=None
        if row['category'] is not None:
            ident=by_name.get(row['category'].casefold())
            if ident is None: raise ValueError(f'分類不存在：{row["category"]}')
            out['category_id']=ident
        resolved.append(out)
    return resolved

def apply_rows(rows):
    from sqlalchemy import select,delete,text
    from backend.db import transaction
    from backend.models import FoodCategory,ShelfLifeRule
    with transaction() as s:
        s.execute(text('LOCK TABLE shelf_life_rules IN SHARE ROW EXCLUSIVE MODE'))
        categories={r.name:r.id for r in s.scalars(select(FoodCategory))}
        resolved=resolve_categories(rows,categories)
        before=s.query(ShelfLifeRule).count()
        s.execute(delete(ShelfLifeRule))
        s.add_all([ShelfLifeRule(**r) for r in resolved])
        s.flush()
    return {'deleted':before,'inserted':len(resolved)}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('file',type=Path,help='UTF-8 CSV，欄位順序依 docs/shelf_life/rules_draft.csv')
    p.add_argument('--apply',action='store_true',help='明確要求寫入目前 .env 指向的 DB（整批取代）')
    p.add_argument('--confirm-source',action='store_true',help='確認逐筆查核來源、天數與使用授權，且資料已獲核可')
    a=p.parse_args()
    if a.apply and not a.confirm_source:p.error('寫入需同時使用 --apply --confirm-source')
    try:
        rows,sha=read_rules_file(a.file)
        print(f'格式通過：{len(rows)} 筆；SHA256={sha}；格式驗證不等於來源正確')
        if not a.apply:
            print('預檢完成（未連接 DB；尚未檢查分類名稱是否存在）');return 0
        print('匯入交易成功：'+str(apply_rows(rows)))
    except (ValueError,OSError,csv.Error) as e:
        print(f'匯入失敗：{e}；交易已回滾',file=sys.stderr);return 1
    except Exception as e:
        print(f'匯入失敗（{type(e).__name__}），請核對 DB 與依賴；未顯示詳細憑證',file=sys.stderr);return 1
    return 0

if __name__=='__main__':sys.exit(main())
