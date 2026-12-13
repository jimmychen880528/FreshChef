"""生成獨立展示 env，永不覆寫已存在檔案；不輸出密碼或 JWT。"""
from pathlib import Path
import os
import secrets
import re
import stat
import sys

ROOT=Path(__file__).resolve().parents[1]


def normal_directory(path):
    info=path.lstat()
    return stat.S_ISDIR(info.st_mode) and not (
        getattr(info,"st_file_attributes",0) & getattr(stat,"FILE_ATTRIBUTE_REPARSE_POINT",0x400))


def prepare(root=ROOT):
    folder=root/".local-data"
    folder.mkdir(mode=0o700,exist_ok=True)
    if not normal_directory(folder):
        raise RuntimeError("拒絕非正常目錄")
    path=folder/"demo.env"
    # O_EXCL 不覆蓋原檔，也拒絕 symlink；Windows 權限由使用者保護資料夾。
    payload=("FRESHCHEF_DEMO_DB_PASSWORD="+secrets.token_hex(32)+"\n"+
             "FRESHCHEF_DEMO_JWT_SECRET="+secrets.token_hex(32)+"\n")
    try:
        fd=os.open(path,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
    except FileExistsError:
        info=path.lstat()
        if (not stat.S_ISREG(info.st_mode) or
                getattr(info,"st_file_attributes",0)&getattr(stat,"FILE_ATTRIBUTE_REPARSE_POINT",0x400)):
            raise RuntimeError("拒絕非正常 env")
        if info.st_size>512 or not re.fullmatch(
                r"FRESHCHEF_DEMO_DB_PASSWORD=[a-f0-9]{64}\nFRESHCHEF_DEMO_JWT_SECRET=[a-f0-9]{64}\n?",
                path.read_text(encoding="utf-8")):
            raise RuntimeError("既有 demo.env 格式不符；不會覆寫")
        return False
    with os.fdopen(fd,"w",encoding="utf-8",newline="\n") as out:
        out.write(payload)
    return True


if __name__=="__main__":
    try:
        created=prepare()
        print("已建立 .local-data/demo.env" if created else "已存在 demo.env；未覆寫")
        print("請勿提交或分享 demo.env；不要將原 .env 混入展示。")
    except (OSError,RuntimeError) as exc:
        print("FAIL demo env："+type(exc).__name__,file=sys.stderr)
        sys.exit(1)
