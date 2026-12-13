"""檢查 V1.3.5 Release Candidate 來源清單及 SHA256，不讀 .env/本機資料。

ZIP 模式核對完全相同的檔案集合；已解壓專案模式不遍歷未列於清單之檔案。
"""
from __future__ import annotations

import argparse
import hashlib
from pathlib import Path, PurePosixPath
import re
import stat
import sys
from zipfile import ZipFile, BadZipFile

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from scripts.check_repository import forbidden_path

NAME="RELEASE_MANIFEST.sha256"
ARCHIVE_ROOT="FreshChef_AI_V1.3.5_Modern/"
MAX_MANIFEST=2*1024*1024
REQUIRED={"README.md", "backend/main.py", "docs/FreshChef_API_V1.3.5.yaml",
          "database/001_schema.sql", "database/seed.sql", "alembic/versions/0001_baseline.py",
          "uv.lock", "frontend/package-lock.json", "compose.demo.yaml", "docs/BATCH15_RELEASE.md"}


def legal_path(rel):
    if not rel or "\\" in rel or ":" in rel or rel.startswith("/") or any(ord(c)<32 for c in rel):
        return False
    p=PurePosixPath(rel)
    # 避免 Windows 大小寫/路徑奈米字元、明確相對 canonical 形式。
    return (p.as_posix()==rel and all(v not in ("",".","..") and not v.endswith((" ","."))
            for v in rel.split("/")) and not forbidden_path(rel) and rel!=NAME)


def parse(data):
    if len(data)>MAX_MANIFEST:
        raise ValueError("清單過大")
    entries={}
    seen=set()
    for line in data.decode("utf-8").splitlines():
        m=re.fullmatch(r"([a-f0-9]{64})  (.+)",line)
        if not m:
            raise ValueError("清單格式錯誤")
        checksum,rel=m.groups()
        folded=rel.casefold()
        if not legal_path(rel) or folded in seen:
            raise ValueError("清單含不合法或重複路徑")
        seen.add(folded)
        entries[rel]=checksum
    if not REQUIRED<=entries.keys() or not len(entries)>=100:
        raise ValueError("清單缺必要來源或不完整")
    return entries


def regular_file(root,rel):
    p=root
    for part in PurePosixPath(rel).parts:
        p=p/part
        info=p.lstat()
        if stat.S_ISLNK(info.st_mode) or (
            getattr(info,"st_file_attributes",0)&getattr(stat,"FILE_ATTRIBUTE_REPARSE_POINT",0x400)):
            raise ValueError("拒絕 symlink/reparse point")
    if not stat.S_ISREG(p.lstat().st_mode):
        raise ValueError("非一般檔案")
    return p


def digest(stream):
    h=hashlib.sha256()
    for chunk in iter(lambda:stream.read(1024*1024),b""):
        h.update(chunk)
    return h.hexdigest()


def verify_folder(root):
    root=Path(root)
    path=regular_file(root,NAME)
    if path.stat().st_size>MAX_MANIFEST: raise ValueError("清單過大")
    entries=parse(path.read_bytes())
    for rel,expected in entries.items():
        with regular_file(root,rel).open("rb") as f:
            if digest(f)!=expected:
                raise ValueError("來源 SHA256 不符")
    return len(entries)


def verify_zip(path):
    with ZipFile(path) as z:
        infos=z.infolist()
        names=[i.filename for i in infos]
        if len(set(n.casefold() for n in names))!=len(names):
            raise ValueError("ZIP 重複路徑")
        manifest=ARCHIVE_ROOT+NAME
        m=z.getinfo(manifest)
        if m.file_size>MAX_MANIFEST: raise ValueError("清單過大")
        entries=parse(z.read(m))
        if set(names)!={ARCHIVE_ROOT+p for p in entries}|{manifest}:
            raise ValueError("ZIP 檔案集合不符")
        for info in infos:
            if info.is_dir() or stat.S_ISLNK(info.external_attr >> 16):
                raise ValueError("ZIP 含異常檔案類型")
        for rel,expected in entries.items():
            with z.open(ARCHIVE_ROOT+rel) as f:
                if digest(f)!=expected:
                    raise ValueError("ZIP 來源 SHA256 不符")
        return len(entries)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--zip",type=Path)
    args=p.parse_args()
    try:
        count=verify_zip(args.zip) if args.zip else verify_folder(ROOT)
        print(f"PASS release manifest：{count} 個來源檔案 SHA256")
        return 0
    except (OSError,ValueError,KeyError,BadZipFile) as exc:
        print("FAIL release manifest："+type(exc).__name__+"（可下載原始 ZIP 重新核對）",file=sys.stderr)
        return 1


if __name__=="__main__":
    sys.exit(main())
