"""容器入口：先驗證設定及資料庫，成功後才提供 API。"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def check_database_env() -> None:
    from backend.kernel.db import database_url
    database_url()  # 不輸出含密碼的連線字串。


def check_api_env() -> None:
    from backend.kernel.security import key
    from backend.identity.avatar import directory, image_url
    try:
        key()
        image_url("probe.jpg")
    except Exception:
        raise RuntimeError("JWT 金鑰或頭像網址設定無效，請確認 .env") from None
    folder = directory()
    if not folder.is_dir():
        raise RuntimeError("頭像目錄不存在；請建立並掛載原 instance/avatars")
    try:
        with tempfile.TemporaryFile(dir=folder):
            pass
    except OSError:
        raise RuntimeError("頭像目錄不可寫入；請檢查 bind mount 權限（UID 10001）") from None


def run_script(*args: str) -> None:
    subprocess.run([sys.executable, *args], cwd=ROOT, check=True)


def health() -> None:
    with urlopen("http://127.0.0.1:8000/api/v1/health", timeout=3) as response:
        if response.status != 200 or json.load(response).get("success") is not True:
            raise RuntimeError("API/DB health check 未通過")


def main() -> None:
    mode = sys.argv[1:]
    os.chdir(ROOT)
    if mode == ["health"]:
        health()
        return
    if mode not in (["migrate"], ["serve"]):
        raise SystemExit("用法：docker_runtime.py migrate | serve | health")
    check_database_env()
    if mode == ["migrate"]:
        run_script("-m", "alembic", "upgrade", "head")
        run_script("scripts/check_db.py")
        return
    check_api_env()
    run_script("scripts/check_db.py")
    os.execv(sys.executable, [sys.executable, "-m", "uvicorn", "backend.main:app",
                             "--host", "0.0.0.0", "--port", "8000",
                             "--no-proxy-headers", "--no-access-log",
                             "--log-config", "deploy/logging.json"])


if __name__ == "__main__":
    main()
