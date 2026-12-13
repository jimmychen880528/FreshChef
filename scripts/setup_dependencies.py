"""Batch 10：Windows/Linux 依現有鎖檔安裝；不讀 .env、不啟動 DB、不更新鎖檔。"""
from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def install(build: bool = False) -> None:
    uv = shutil.which("uv")
    npm = shutil.which("npm.cmd") if sys.platform == "win32" else shutil.which("npm")
    if not uv or not npm:
        raise RuntimeError("請先安裝 uv 與 Node.js/npm")
    if not (ROOT / "uv.lock").is_file() or not (ROOT / "frontend/package-lock.json").is_file():
        raise RuntimeError("缺少依賴鎖檔。請向整合負責人取得完整交付；勿私自重新解析。")
    subprocess.run([uv, "lock", "--check"], cwd=ROOT, check=True)
    subprocess.run([uv, "sync", "--locked", "--python", "3.12"], cwd=ROOT, check=True)
    subprocess.run([npm, "ci", "--no-audit", "--no-fund"], cwd=ROOT / "frontend", check=True)
    if build:
        subprocess.run([npm, "run", "build"], cwd=ROOT / "frontend", check=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build", action="store_true", help="安裝後執行 tsc/Vite build")
    args = parser.parse_args()
    try:
        install(args.build)
    except (RuntimeError, OSError, subprocess.CalledProcessError) as exc:
        print(f"依賴安裝未完成：{type(exc).__name__}；請檢查前面的錯誤及安裝文件。", file=sys.stderr)
        return 1
    print("鎖定依賴安裝完成；尚未執行 DB/API 整合驗收。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
