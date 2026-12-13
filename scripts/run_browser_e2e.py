"""Batch 12 瀏覽器驗收。預設 fixture（無 DB）；postgres 必須使用專用隔離 DB。"""
from __future__ import annotations
import argparse
from datetime import datetime,timezone
import json
import secrets
import sys
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile",choices=("fixture","postgres"),default="fixture")
    parser.add_argument("--chromium",help="指定已安裝 Chromium executable；預設使用 Playwright 安裝的 Chromium")
    args=parser.parse_args()
    report={"profile":args.profile,"started_at":datetime.now(timezone.utc).isoformat(),"cases":[],
            "note":"真實 Chromium；fixture 是合成 HTTP 服務，不代表 FastAPI/PostgreSQL。postgres 仍使用 AI/營養替身。"}
    tag=secrets.token_hex(6)
    password=secrets.token_urlsafe(24)
    username="e2e-admin-"+tag
    dist=ROOT/"frontend/dist"
    output=ROOT/"test-results"/f"browser-{args.profile}.json"
    output.parent.mkdir(exist_ok=True)
    try:
        if not (dist/"index.html").is_file() or not (dist/"admin.html").is_file():
            raise RuntimeError("請先執行 frontend/npm ci 及 npm run build")
        from playwright.sync_api import sync_playwright
        from e2e.browser_workflow import run
        if args.profile=="fixture":
            from e2e.browser_fixture import serve_fixture
            server=serve_fixture(dist,username,password)
        else:
            from e2e.postgres_server import serve_postgres
            server=serve_postgres(dist,username,password,tag)
        with server as base, sync_playwright() as pw:
            browser=pw.chromium.launch(headless=True,executable_path=args.chromium)
            try:
                report["browser"]=browser.version
                run(browser,base,tag,password,username,report["cases"])
            finally:
                browser.close()
        assert len(report["cases"])==15 and all(c["status"]=="PASS" for c in report["cases"])
        report["result"]="PASS"
        return 0
    except Exception as exc:
        report["result"]="FAIL"
        # 避免 Playwright exception 的 request/response、DOM 值含 token 或密碼。
        report["error_type"]=type(exc).__name__
        print("FAIL",type(exc).__name__,report["cases"][-1]["case"] if report["cases"] else "環境初始化",file=sys.stderr)
        return 1
    finally:
        output.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
        print(f"報告：{output.relative_to(ROOT)}；{sum(x['status']=='PASS' for x in report['cases'])}/15 PASS（{args.profile}）")

if __name__=="__main__":
    sys.exit(main())
