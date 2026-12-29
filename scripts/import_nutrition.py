"""手動匯入原契約指定官方 CSV/ZIP；不自動下載、不生成營養資料。"""
import argparse,sys,csv,json,zipfile
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from backend.nutrition.rules import SOURCE, NUTRIENTS, read_data, parse


def import_rows(rows, version):
    from sqlalchemy import func
    from sqlalchemy.dialects.postgresql import insert
    from backend.kernel.db import transaction
    from backend.models import FoodNutrition

    # 同來源同 ID 更新；不同來源 ID 衝突時整批回滾
    with transaction() as s:
        for row in rows:
            stmt = insert(FoodNutrition).values(
                **row,
                source_url=SOURCE,
                source_version=version
            )
            stmt = stmt.on_conflict_do_update(
                index_elements=[FoodNutrition.id],
                set_={
                    **{
                        k: getattr(stmt.excluded, k)
                        for k in (
                            "name", "aliases", "description",
                            *NUTRIENTS, "source_version"
                        )
                    },
                    "imported_at": func.now()
                },
                where=FoodNutrition.source_url == SOURCE
            )

            result = s.execute(stmt.returning(FoodNutrition.id))
            if result.scalar_one_or_none() is None:
                raise ValueError("樣品 ID 與其他來源衝突，匯入已回滾")


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file",type=Path,help="手動從原契約官方資料集下載的 CSV 或單一 CSV ZIP")
    parser.add_argument("--source-version",required=True,help="實際下載日期或資料版本（最多 34 字元）")
    parser.add_argument("--dry-run",action="store_true",help="只驗證，不連線 DB")
    parser.add_argument("--expected-sha256",help="比對已知來源檔 SHA256（選配）")
    parser.add_argument("--inspect",action="store_true",help="輸出逐營養素覆蓋數及略過列統計；即使未給 dry-run 也不寫入")
    args=parser.parse_args();label=args.source_version.strip()
    if not 1<=len(label)<=34 or "\x00" in label:parser.error("source-version 須為 1～34 字元")
    try:
        content,digest=read_data(args.file)
        if args.expected_sha256 and args.expected_sha256.lower()!=digest:raise ValueError("檔案 SHA256 不符")
        report={};rows=parse(content,report)
        print(f"有效樣品：{len(rows)}；SHA256：{digest}；來源：{SOURCE}")
        print("雜湊只可識別檔案，不能證明官方真偽；請自行核對來源。")
        print("欄位覆蓋與略過列統計："+json.dumps(report,ensure_ascii=False))
        if any(n==0 for n in report["coverage"].values()):print("注意：至少一種營養素全檔無有效數值；請確認官方分析項與單位，不會補造數值。")
        if args.dry_run or args.inspect:return
        import_rows(rows,label+"|"+digest)
        print("匯入完成；同來源同 ID 更新、未出現舊紀錄不刪除。")
    except (ValueError,OSError,csv.Error,zipfile.BadZipFile) as exc:parser.exit(1,f"匯入失敗：{exc}\n")
    except Exception as exc:parser.exit(1,f"匯入失敗（{type(exc).__name__}），請核對 DB、檔案及依賴。\n")

if __name__=="__main__":main()
