"""重建合併後的 RELEASE_MANIFEST.sha256，以 Git index 中將提交的 blob 為準。
使用前須先 git add 已解完的衝突及其他欲提交的來源；不讀未追蹤、私密檔案。
"""
import argparse
from pathlib import Path
import hashlib
import subprocess
from check_release_manifest import NAME, legal_path, parse

ROOT = Path(__file__).resolve().parents[1]


def git(*args):
    return subprocess.check_output(["git", "-C", str(ROOT), *args])


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check",action="store_true",help="只驗證現有清單，不寫入")
    args=parser.parse_args()
    entries = []
    for line in git("ls-files", "--stage", "-z").split(b"\0"):
        if not line:
            continue
        meta, raw_name = line.split(b"\t", 1)
        mode, oid, stage = meta.split()
        name = raw_name.decode("utf-8")
        if stage != b"0":
            raise SystemExit(f"仍有尚未解決並 git add 的衝突：{name}")
        if name == NAME:
            continue
        if mode not in (b"100644", b"100755") or not legal_path(name):
            raise SystemExit(f"拒絕非一般或私密檔案：{name}")
        entries.append((name, oid))
    # 一次開啟 Git，逐筆讀 staged blobs，避免在 Windows 啟動數百次 git.exe。
    lines = []
    with subprocess.Popen(["git", "-C", str(ROOT), "cat-file", "--batch"],
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE) as proc:
        for name, oid in sorted(entries):
            proc.stdin.write(oid + b"\n")
            proc.stdin.flush()
            header = proc.stdout.readline().split()
            if len(header) != 3 or header[1] != b"blob":
                raise SystemExit(f"無法讀取 Git blob：{name}")
            blob = proc.stdout.read(int(header[2]))
            if len(blob) != int(header[2]) or proc.stdout.read(1) != b"\n":
                raise SystemExit(f"Git blob 不完整：{name}")
            lines.append(f"{hashlib.sha256(blob).hexdigest()}  {name}\n")
        proc.stdin.close()
        if proc.wait():
            raise SystemExit("git cat-file failed")
    data = "".join(lines).encode("utf-8")
    parse(data)
    if args.check:
        if (ROOT / NAME).read_bytes().replace(b"\r\n",b"\n") != data:
            raise SystemExit("FAIL 清單與 Git index 不一致，請重建後重新 git add")
        print(f"PASS {NAME}：{len(lines)} 個 Git index 來源檔案")
        return
    (ROOT / NAME).write_bytes(data)
    print(f"PASS 重建 {NAME}：{len(lines)} 個已暫存來源檔案；請 git add {NAME}")


if __name__ == "__main__":
    main()
