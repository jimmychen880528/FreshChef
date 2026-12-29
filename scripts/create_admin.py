"""本機建立獨立管理者，沒有 demo/demo，不覆寫既有密碼。"""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from getpass import getpass
from sqlalchemy.exc import IntegrityError
from werkzeug.security import generate_password_hash
from backend.kernel.db import transaction
from backend.models import Admin

def main():
    name=input("管理者名稱：").strip()
    pw=getpass("密碼（至少 12 字元）：")
    if not 1<=len(name)<=100 or not 12<=len(pw)<=128 or pw!=getpass("確認密碼："):
        raise SystemExit("輸入不合法")
    try:
        with transaction() as session:
            session.add(Admin(username=name,password_hash=generate_password_hash(pw)))
    except IntegrityError as exc:
        if getattr(exc.orig,"sqlstate",None)=="23505":
            raise SystemExit("管理者名稱已存在，原密碼未變更") from None
        raise
    print("管理者已建立")
if __name__=="__main__":
    main()
