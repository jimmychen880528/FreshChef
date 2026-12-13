"""真實本機 Uvicorn HTTP + JSON runtime 驗收；強制禁止 DB 與外部服務連線。

只使用合成字串、localhost 暫用埠、短生命週期子程序，不修改 .env 或 DB。
"""
from __future__ import annotations
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
import tempfile
import time
from urllib.request import Request, build_opener, ProxyHandler
from urllib.error import HTTPError, URLError

ROOT = Path(__file__).resolve().parents[1]
MARKER = "SYNTHETIC_OBSERVABILITY_PRIVATE"
OPENER = build_opener(ProxyHandler({}))


def request(port, path, method="GET", headers=None, raw=None):
    req = Request(f"http://127.0.0.1:{port}"+path, data=raw,
                  headers=headers or {}, method=method)
    try:
        resp = OPENER.open(req, timeout=3)
    except HTTPError as exc:
        resp = exc
    with resp:
        return resp.status, resp.headers.get("X-Request-ID"), json.load(resp)


def main():
    # 不使用使用者真實 DB，database_url 遇 replace_me 在建立連線前即拒絕。
    env = dict(os.environ, POSTGRES_HOST="127.0.0.1", POSTGRES_PORT="1",
               POSTGRES_DB="never_connect", POSTGRES_USER="never_connect",
               POSTGRES_PASSWORD="replace_me", AI_ENABLED="0", AI_API_KEY="",
               SMTP_HOST="", SMTP_FROM="", SMTP_PASSWORD="", SMTP_USER="",
               JWT_SECRET_KEY="synthetic_runtime_test_only_not_real_12345")
    with socket.socket() as sock:
        sock.bind(("127.0.0.1",0))
        port = sock.getsockname()[1]
    with tempfile.TemporaryFile(mode="w+b") as logs:
        process = subprocess.Popen([sys.executable,"-m","uvicorn","backend.main:app",
                    "--host","127.0.0.1","--port",str(port),"--no-access-log",
                    "--no-proxy-headers","--log-config","deploy/logging.json"],
                    cwd=ROOT, env=env, stdout=logs, stderr=logs)
        try:
            deadline = time.monotonic()+30
            while True:
                if process.poll() is not None or time.monotonic()>deadline:
                    raise RuntimeError("Uvicorn 未啟動")
                try:
                    status, _, data = request(port,"/api/v1/health/live")
                    if status==200 and data["data"]["status"]=="alive":
                        break
                except (OSError,URLError,ValueError,KeyError):
                    time.sleep(.25)
            status, rid, data = request(port,"/api/v1/health/ready")
            assert status==503 and data["error"]["code"]=="DATABASE_UNAVAILABLE"
            status, rid, data = request(port,"/api/v1/"+MARKER+"?email="+MARKER,
                                    headers={"X-Request-ID":MARKER,"Authorization":"Bearer "+MARKER})
            assert status==404 and re.fullmatch("[0-9a-f]{32}",rid)
            unknown_id=rid
            status, rid, data = request(port,"/api/v1/auth/register",method="POST",
                                    headers={"Content-Type":"application/json"},
                                    raw=json.dumps({"email":MARKER,"password":MARKER}).encode())
            assert status==400 and re.fullmatch("[0-9a-f]{32}",rid)
            assert request(port,"/api/v1/admin/system-status")[0]==401
        finally:
            process.terminate()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)
        logs.seek(0)
        raw_logs=logs.read().decode("utf-8",errors="replace")
        assert MARKER not in raw_logs, "不應記錄合成敏感字串"
        rows=[json.loads(line) for line in raw_logs.splitlines() if line.strip()]
        assert any(row.get("event")=="runtime" for row in rows)
        assert any(row.get("request_id")==unknown_id and row.get("route")=="unmatched"
                   and row.get("status")==404 for row in rows)
        assert any(row.get("request_id")==rid and row.get("route")=="/api/v1/auth/register"
                   and row.get("status")==400 for row in rows)
        assert not any("traceback" in row or "body" in row or "query" in row for row in rows)
        print("PASS 真實本機 Uvicorn / HTTP / JSON log：liveness、503、404、400、401、關聯 ID、合成敏感字串未出現在日誌")


if __name__=="__main__":
    try:
        main()
    except Exception as exc:
        print("FAIL 本機運行日誌驗收："+type(exc).__name__,file=sys.stderr)
        sys.exit(1)
