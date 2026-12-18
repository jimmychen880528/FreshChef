"""對本機 W2 測試站驗收；--mock 只可對合成傳輸站執行。"""
import argparse
import json
import secrets
import struct
import zlib
from urllib.error import HTTPError
from urllib.request import ProxyHandler, Request, build_opener


def run(origin, mock):
    client = build_opener(ProxyHandler({}))
    if mock:
        # 只有隔離站回報合成傳輸時，才允許送出帶外送勾選的測試請求。
        with client.open(origin + "/api/v1/w2-offline-fixture", timeout=5) as response:
            assert json.load(response) == {"offline_fixture": True}
    account = {"email": f"w2-{secrets.token_hex(5)}@example.com", "password": secrets.token_urlsafe(18)}
    auth = {}
    def call(path, status, method="GET", data=None, mime=None):
        headers = dict(auth)
        if isinstance(data, dict):
            data, mime = json.dumps(data).encode(), "application/json"
        if mime:
            headers["Content-Type"] = mime
        try:
            response = client.open(Request(origin + "/api/v1" + path, data, headers, method=method), timeout=8)
        except HTTPError as error:
            response = error
        with response:
            body = json.load(response)
            assert response.status == status, (path, response.status, body.get("error"))
            return body.get("data", body.get("error"))

    call("/auth/register", 201, "POST", account | {"display_name": "W2 M2 合成驗收"})
    auth["Authorization"] = "Bearer " + call("/auth/login", 200, "POST", account)["access_token"]
    def chunk(kind, data):
        raw = kind + data
        return struct.pack(">I", len(data)) + raw + struct.pack(">I", zlib.crc32(raw))

    def recognize(status, rgb, *, consent=True, mode="food"):
        boundary = b"W2OfflineMultipart"
        # 增加尺寸變化，讓每次執行使用不同的合成圖。
        n = 32 + secrets.randbelow(800)
        png = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", n, 8, 8, 2, 0, 0, 0))
               + chunk(b"IDAT", zlib.compress((b"\x00" + bytes(rgb) * n) * 8)) + chunk(b"IEND", b""))
        data = boundary.join((b"--", b'\r\nContent-Disposition: form-data; name="file"; filename="synthetic.png"\r\n'
                              b"Content-Type: image/png\r\n\r\n" + png + b"\r\n--",
                              b'\r\nContent-Disposition: form-data; name="consent"\r\n\r\n1\r\n--'
                              if consent else b"--\r\n"))
        if consent:
            data += boundary + b"--\r\n"
        return call("/ingredients/recognize?mode=" + mode, status, "POST", data,
                    "multipart/form-data; boundary=" + boundary.decode())

    if not mock:
        assert recognize(503, (120, 120, 120), consent=False)["code"] == "SERVICE_UNAVAILABLE"
        print("No-key deployment returns controlled 503.")
        return
    assert recognize(400, (120, 120, 120), consent=False)["code"] == "M2_CONSENT_REQUIRED"
    before = call("/ingredients", 200)
    items = recognize(200, (120,120,120))["items"]
    assert len(items) == 2
    egg = items[0]
    assert set(egg) == {"name", "alternatives", "category", "expiry_date", "storage_method", "shelf_life"}
    assert (egg["name"], egg["alternatives"], egg["expiry_date"], egg["shelf_life"]) == (
        "雞蛋", ["鴨蛋"], "2026-12-30", "5 天")
    assert items[1]["expiry_date"] is None and items[1]["alternatives"] == []
    assert call("/ingredients", 200) == before
    saved = call("/ingredients", 201, "POST", {
        "name": egg["alternatives"][0], "storage": "refrigerated", "purchase_date": "2026-12-18",
        "expiry_date": egg["expiry_date"], "expiry_source": "label", "shelf_life": egg["shelf_life"],
    })
    assert (saved["name"], saved["expiry_date"], saved["batch_source"]) == (
        "鴨蛋", "2026-12-30", "confirmed_intake")
    receipt = recognize(200, (120,120,120), consent=False, mode="receipt")["items"]
    assert receipt[0]["confidence"] == 0.7
    assert recognize(503, (255,0,0))["code"] == "M2_PROVIDER_AUTH"
    assert recognize(504, (0,255,0))["code"] == "M2_TIMEOUT"
    assert recognize(429, (0,0,255))["code"] == "M2_QUOTA_EXCEEDED"
    assert recognize(429, (120,120,120))["code"] == "M2_BUDGET_BLOCKED"
    print("Mock six fields, no auto-intake, edited intake, receipt, invalid credential, timeout and quota passed.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--mock", action="store_true")
    parser.add_argument("--port", type=int, default=18181)
    args = parser.parse_args()
    run(f"http://127.0.0.1:{args.port}", args.mock)
