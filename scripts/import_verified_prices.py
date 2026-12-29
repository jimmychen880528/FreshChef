"""維運者手動匯入已核對來源的觀測報價；預設只預檢，無自動爬取。"""
import argparse,csv,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from backend.pricing.domain.verified_import import read_verified_file, decision

def apply_rows(rows):
    from sqlalchemy import select,text
    from backend.kernel.db import transaction
    from backend.models import PriceComparison
    counters={'insert':0,'update':0,'unchanged':0}
    # 與 API-063 相同表鎖；維運資料來源不經會員或管理者公開 API。
    with transaction() as s:
        s.execute(text('LOCK TABLE price_comparisons IN SHARE ROW EXCLUSIVE MODE'))
        for row in rows:
            old=s.scalar(select(PriceComparison).where(
                PriceComparison.source_type=='verified',
                PriceComparison.store==row['store'],PriceComparison.product_name==row['product_name'],
                PriceComparison.unit==row['unit'],PriceComparison.package_quantity==row['package_quantity']))
            status=decision({k:getattr(old,k) for k in row} if old is not None else None,row)
            if status=='insert':s.add(PriceComparison(**row))
            if status=='update':
                for k in ('price','currency','source_url','observed_at','availability'):
                    setattr(old,k,row[k])
            counters[status]+=1
        s.flush()
    return counters

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('file',type=Path,help='UTF-8 CSV，欄位順序依 templates/verified_prices.csv')
    p.add_argument('--apply',action='store_true',help='明確要求寫入目前 .env 指向的 DB')
    p.add_argument('--confirm-source',action='store_true',help='確認逐筆查核來源、觀測時間與使用授權')
    a=p.parse_args()
    if a.apply and not a.confirm_source:p.error('寫入需同時使用 --apply --confirm-source')
    try:
        rows,sha=read_verified_file(a.file)
        print(f'格式通過：{len(rows)} 筆；SHA256={sha}；格式驗證不等於來源真實性')
        if not a.apply:
            print('預檢完成（未連接 DB；尚未檢查 DB 中的觀測衝突）');return 0
        counters=apply_rows(rows)
        print('匯入交易成功：'+str(counters))
    except (ValueError,OSError,csv.Error):
        # 避免輸出完整 CSV 或含秘密的 URL。
        print('匯入失敗：檔案、欄位或觀測衝突；未完整提交時交易回滾',file=sys.stderr);return 1
    except Exception as e:
        print(f'匯入失敗（{type(e).__name__}），請核對 DB 與依賴；未顯示詳細憑證',file=sys.stderr);return 1
    return 0

if __name__=='__main__':sys.exit(main())
