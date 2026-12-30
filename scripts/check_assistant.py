"""全站小幫手的考試：把 assistant_cases.txt 的問題真的問一遍，算出選對功能的比例，再由人看回答內容對不對。

  uv run python scripts/check_assistant.py                      只用規則（約 30 秒，不花額度）
  uv run python scripts/check_assistant.py --ai --max-calls 80  規則聽不懂的才問 Gemini；免費額度每天 500 次，和網站共用

需要 Docker。自己開一個用完就丟的 PostgreSQL，不碰開發資料庫，結束時關掉。
營養資料要另外下載官方檔案，用 --nutrition 指定；沒給就只會回答「查不到」。
題目格式：一句或多句（用 / 分開）|最後一句該用的功能（逗號＝都算對）|好答案的條件（給人看）
選對功能不等於答對，結果檔的回答內容一定要人看。
"""

import argparse
import subprocess
import sys
from datetime import timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts")]
from check_chat import CONTAINER, gemini, start_database  # noqa: E402

FOODS = {"豆腐": 0, "牛奶": 1, "雞蛋": 2, "洋蔥": 12, "雞腿": 30}


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--ai", action="store_true", help="規則聽不懂時用 Gemini（會花額度）")
    p.add_argument("--max-calls", type=int, default=80)
    p.add_argument("--cases", type=Path, default=ROOT / "scripts/assistant_cases.txt")
    p.add_argument("--nutrition", type=Path, help="食藥署營養資料檔（見 docs/database/nutrition-sources.md）")
    p.add_argument("--port", default="5434", help="測試資料庫的連接埠")
    p.add_argument("--out", type=Path, help="預設 instance/assistant_check_ai.txt 或 _rule.txt（不進 git）")
    a = p.parse_args()
    if a.port == "5433":
        p.error("5433 是開發資料庫")
    out = a.out or ROOT / f"instance/assistant_check_{'ai' if a.ai else 'rule'}.txt"
    lines = a.cases.read_text(encoding="utf-8").splitlines()
    cases = [(x.split("|") + ["", ""])[:3] for x in lines if x.strip() and not x.startswith("#")]
    start_database(a.port, recipes=False)
    try:
        if a.nutrition:
            command = ["scripts/import_nutrition.py", str(a.nutrition), "--source-version", "check"]
            subprocess.run([sys.executable, *command], cwd=ROOT, check=True, capture_output=True)
        run(cases, out, gemini(a.max_calls) if a.ai else None, a.port)
    finally:
        subprocess.run(["docker", "stop", CONTAINER], stdout=subprocess.DEVNULL)


def run(cases, out, ai, port):
    import secrets

    from fastapi.testclient import TestClient

    from backend.integrations.llm.client import get_llm_client
    from backend.kernel.clock import today_tw
    from backend.kernel.db import database_url
    from backend.main import create_app

    assert database_url().port == int(port), "只能用測試資料庫"
    app = create_app()
    app.dependency_overrides[get_llm_client] = lambda: ai
    client, token = TestClient(app), {}

    def call(method, path, body=None):
        r = client.request(method, "/api/v1" + path, json=body, headers=token)
        assert r.status_code < 300, (path, r.text[:300])
        return r.json()["data"]

    login = {"email": "assistant-check@example.invalid", "password": secrets.token_urlsafe(18)}
    call("POST", "/auth/register", {**login, "display_name": "檢測"})
    token["Authorization"] = "Bearer " + call("POST", "/auth/login", login)["access_token"]
    for name, days in FOODS.items():
        expiry = (today_tw() + timedelta(days=days)).isoformat()
        food = {"name": name, "storage": "refrigerated", "expiry_source": "label", "expiry_date": expiry}
        call("POST", "/ingredients", food)
    call("POST", "/family/members", {"name": "小美", "allergens": ["花生"]})
    for name, unit in (("高麗菜", "顆"), ("醬油", "瓶")):
        call("POST", "/shopping/items", {"name": name, "quantity": 1, "unit": unit})
    wok = next(t for t in call("GET", "/kitchenware") if t["name"] == "炒鍋")
    call("PUT", f"/kitchenware/{wok['id']}/ownership", {"owned": True})

    right = asked = by_ai = failed = 0
    report = []
    for talk, want, note in cases:
        history = []
        if ai:
            ai.log = []
        for said in talk.split(" / "):
            reply = call("POST", "/assistant/ask", {"message": said, "history": history[-5:], "allow_ai": bool(ai)})
            history.append(said)
        if ai and ai.stopped:
            print("提早停止：", ai.stopped)
            break
        if ai and "GEMINI失敗" in ai.log:  # Google 忙碌，不算小幫手答錯
            failed += 1
            report.append(f"？ {talk}（Gemini 沒有回應，不計分）")
            continue
        good = reply["tool"] in want.split(",")
        asked, right, by_ai = asked + 1, right + good, by_ai + (reply["answered_by"] == "ai")
        report.append(f"{'○' if good else '✗'} {talk} → {reply['tool']}（{reply['answered_by']}）應為 {want}")
        report.append("    " + reply["text"].replace("\n", " ")[:260])
        report += [f"    ・{i['title']}｜{i['detail']}" for i in reply["items"][:5]]
        if note:
            report.append("    條件：" + note)
    summary = f"選對功能 {right}／{asked} 組" + (f"；AI 判斷 {by_ai} 組，Gemini 用了 {ai.calls} 次" if ai else "")
    if failed:
        summary += f"；{failed} 組因 Gemini 沒回應不計分"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join([summary, *report]) + "\n", encoding="utf-8")
    print(summary)
    print("結果：", out)


if __name__ == "__main__":
    main()
