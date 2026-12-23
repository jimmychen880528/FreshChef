"""全容器 HTTP 驗收：預設唯讀；CI 專用選項在隔離測試 DB 寫入合成資料。"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import struct
import sys
import time
import uuid
import zlib
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, build_opener, ProxyHandler, HTTPRedirectHandler

ROOT = Path(__file__).resolve().parents[1]
METHODS = {"get", "post", "put", "patch", "delete", "head", "options", "trace"}


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


# 避免 HTTP_PROXY 或 redirect 將測試請求／授權資料導向外部。
OPENER = build_opener(ProxyHandler({}), NoRedirect())


def request(base, path, status=200, method="GET", payload=None, token=None, raw=None, content_type=None):
    headers = {}
    if payload is not None:
        raw = json.dumps(payload, ensure_ascii=False).encode()
        content_type = "application/json"
    if content_type:
        headers["Content-Type"] = content_type
    if token:
        headers["Authorization"] = "Bearer " + token
    req = Request(base + path, data=raw, headers=headers, method=method)
    try:
        response = OPENER.open(req, timeout=8)
    except HTTPError as exc:
        response = exc
    with response:
        body = response.read(8 * 1024 * 1024)
        if response.status != status:
            raise RuntimeError(f"{method} {path.split('?')[0]}：預期 {status}，實際 {response.status}")
        return body


def api_data(body):
    payload = json.loads(body)
    if payload.get("success") is not True:
        raise RuntimeError("API success/data 回應不符")
    return payload["data"]


def read_only(base, wait):
    deadline = time.monotonic() + wait
    while True:
        try:
            health = api_data(request(base, "/api/v1/health"))
            if health.get("database") != "connected" or health.get("version") != "1.3.5":
                raise RuntimeError("DB health 或版本不符")
            break
        except (URLError, OSError, RuntimeError, ValueError, KeyError):
            if time.monotonic() >= deadline:
                raise RuntimeError("等待 web/API/DB health 逾時；請檢查 Compose 狀態與日誌") from None
            time.sleep(2)
    print("PASS 同源 API health（含 DB 連線）")
    assert api_data(request(base, "/api/v1/health/live"))["status"] == "alive"
    assert api_data(request(base, "/api/v1/health/ready"))["database"] == "connected"
    request(base, "/api/v1/admin/system-status", status=401)
    print("PASS liveness、readiness、監控頁未授權拒絕")
    for path in ("/", "/admin.html"):
        body = request(base, path)
        if b"<html" not in body.lower() or b"/assets/" not in body:
            raise RuntimeError(f"{path} 未提供 Vite 編譯後 HTML")
    print("PASS 前台及管理後台編譯入口")
    if b"swagger-ui" not in request(base, "/docs").lower():
        raise RuntimeError("Swagger HTML 不符")
    spec = json.loads(request(base, "/openapi.json"))
    count = sum(m in METHODS for ops in spec["paths"].values() for m in ops)
    photo_intake = spec["paths"].get("/ingredients/photo-intake", {}).get("post", {})
    if (count != 61 or photo_intake.get("operationId") != "post_ingredients_photo_intake"
            or spec["servers"] != [{"url": "/api/v1"}]):
        raise RuntimeError("OpenAPI 端點數或同源 servers 不符")
    original = (ROOT / "docs/FreshChef_API_V1.3.5.yaml").read_bytes()
    remote = request(base, "/openapi.yaml")
    if hashlib.sha256(remote).digest() != hashlib.sha256(original).digest():
        raise RuntimeError("原始 YAML 內容不一致")
    print("PASS Swagger、60 項原契約加批次入庫及原始 YAML")
    failure = json.loads(request(base, "/api/v1/users/me", status=401))
    if failure.get("success") is not False:
        raise RuntimeError("未授權回應不符")
    request(base, "/api/v1/__not_a_route__", status=404)
    request(base, "/__not_a_static_file__", status=404)
    print("PASS 未授權 401、未知 API/靜態路徑 404")


def synthetic_png():
    def chunk(name, data):
        return struct.pack(">I", len(data)) + name + data + struct.pack(">I", zlib.crc32(name + data))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 2, 2, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress((b"\x00" + b"\x77\xaa\x88" * 2) * 2)) + chunk(b"IEND", b""))


def write_synthetic(base):
    # 僅允許 CI 內明確隔離的合成帳號/資料庫，不在一般安裝自動寫入。
    if not (os.getenv("CI") == "true" and os.getenv("COMPOSE_PROJECT_NAME", "").startswith("freshchef-ci-")
            and os.getenv("POSTGRES_DB") == "freshchef_test" and base == "http://127.0.0.1:15173"):
        raise RuntimeError("CI 合成資料寫入選項禁止在一般安裝使用")
    login = {"email": f"docker-{uuid.uuid4().hex}@example.test", "password": "SyntheticCI-Test-Only-123!"}
    user = api_data(request(base, "/api/v1/auth/register", status=201, method="POST",
                            payload={**login, "display_name": "容器測試會員"}))
    token = api_data(request(base, "/api/v1/auth/login", method="POST", payload=login))["access_token"]
    me = api_data(request(base, "/api/v1/users/me", token=token))
    if me["id"] != user["id"]:
        raise RuntimeError("註冊與登入 ID 不一致")
    boundary = "freshchef_" + uuid.uuid4().hex
    multipart = (f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="test.png"\r\n'
                 'Content-Type: image/png\r\n\r\n').encode() + synthetic_png() + f"\r\n--{boundary}--\r\n".encode()
    updated = api_data(request(base, "/api/v1/users/me/avatar", method="POST", token=token,
                               raw=multipart, content_type="multipart/form-data; boundary=" + boundary))
    path = urlsplit(updated["avatar_url"]).path
    if not path.startswith("/media/avatars/") or not request(base, path).startswith(b"\xff\xd8"):
        raise RuntimeError("上傳頭像及同源 JPEG 讀取不符")
    api_data(request(base, "/api/v1/auth/logout", method="POST", token=token))
    request(base, "/api/v1/users/me", status=401, token=token)
    print("PASS CI 合成會員註冊、登入、JWT、頭像上傳/讀取及登出失效")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", default="http://127.0.0.1:5173")
    parser.add_argument("--wait", type=int, default=90)
    parser.add_argument("--ci-smoke", action="store_true")
    args = parser.parse_args()
    parsed = urlsplit(args.base)
    if parsed.scheme != "http" or parsed.hostname != "127.0.0.1" or parsed.username or parsed.password or parsed.path not in ("", "/") or parsed.query or parsed.fragment:
        parser.error("--base 僅接受 http://127.0.0.1:連接埠")
    base = args.base.rstrip("/")
    try:
        read_only(base, args.wait)
        if args.ci_smoke:
            write_synthetic(base)
    except (RuntimeError, URLError, OSError, KeyError, ValueError) as exc:
        # 不列印 response body、token 或連線憑證。
        print(f"FAIL 容器驗收：{exc if isinstance(exc, RuntimeError) else type(exc).__name__}", file=sys.stderr)
        return 1
    print("容器 HTTP 驗收 PASS（不代表所有 60 項 API 已實機驗收）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
