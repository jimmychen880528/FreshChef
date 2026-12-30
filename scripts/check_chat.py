"""對話推薦的自我檢測：把 chat_cases.txt 的對話真的跑一遍，列出每一句的理解與推薦的菜，再由人判斷合不合理。

  uv run python scripts/check_chat.py                       不用 AI，全部跑（約 2 分鐘，不花額度）
  uv run python scripts/check_chat.py --ids s1,n8           只跑幾組
  uv run python scripts/check_chat.py --ai --max-calls 350  用 Gemini；免費額度每天 500 次，和網站共用

需要 Docker。自己開一個用完就丟的 PostgreSQL（127.0.0.1:5434），不碰開發資料庫，結束時關掉。不上網找食譜。
--ai 模式不請 AI 重新排序，省下約三分之一的額度，所以同一組內的先後可能和網站不同。
每跑完一組就寫進輸出檔；額度用完會停下來，隔天用同一個指令會接著跑沒完成的（要重來就加 --fresh）。
指定 --ids 時一律重跑，新結果接在輸出檔最後。
"""

import argparse
import json
import os
import secrets
import subprocess
import sys
import time
from datetime import timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
CONTAINER = "freshchef-chatcheck"
FAILED = "Gemini 有失敗，這組不算數"


class Stop(Exception):
    """額度用完或到達 --max-calls。"""


def start_database(port="5434", recipes=True):
    """check_assistant.py 也用這個；recipes=False 時不匯入食譜，比較快。"""
    password = secrets.token_hex(16)
    env = {"POSTGRES_USER": "freshchef_test", "POSTGRES_PASSWORD": password, "POSTGRES_DB": "freshchef_test"}
    os.environ.update(env, POSTGRES_HOST="127.0.0.1", POSTGRES_PORT=port, FRESHCHEF_PG_TEST="1", SMTP_HOST="")
    os.environ.update(JWT_SECRET_KEY=secrets.token_hex(32), WEB_RECIPES_ENABLED="0", RECIPE_IDEAS="name")
    passed = [x for k in (*env, "TZ") for x in ("-e", k)]
    subprocess.run(
        ["docker", "run", "-d", "--rm", "--name", CONTAINER, "--tmpfs", "/var/lib/postgresql/data", *passed]
        + ["-p", f"127.0.0.1:{port}:5432", "postgres:16"],
        check=True,
        stdout=subprocess.DEVNULL,
        env={**os.environ, "TZ": "UTC"},
    )
    ready = ["docker", "exec", CONTAINER, "pg_isready", "-h", "127.0.0.1", "-U", "freshchef_test"]
    for _ in range(40):
        if subprocess.run(ready, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0:
            break
        time.sleep(1)
    commands = [["-m", "alembic", "upgrade", "head"], ["scripts/seed.py"]]
    if recipes:
        commands += [[f"scripts/import_{x}.py", "--apply"] for x in ("recipe_library", "official_recipes")]
    for command in commands:
        subprocess.run([sys.executable, *command], cwd=ROOT, check=True, capture_output=True)


def gemini(max_calls):
    from backend.integrations.llm.client import LLMError, get_gemini_clients
    from backend.recipes.application.rerank import SYSTEM as RERANK

    class Gemini:
        def __init__(self):
            clients = get_gemini_clients()
            if not clients:
                sys.exit(".env 沒有設定 Gemini，--ai 不能用")
            self.client, self.name, self.calls, self.log = clients[0], clients[0].name, 0, []
            self.stopped = ""  # 網站會把例外變成 500，所以先記下來，等這句回應後再停

        def chat_json(self, system, user):
            if system == RERANK:
                raise LLMError("檢測時不重新排序")
            for attempt in range(3):
                if self.calls >= max_calls:
                    self.stopped = f"已用 {self.calls} 次，到達 --max-calls"
                if self.stopped:
                    raise LLMError(self.stopped)
                self.calls += 1
                try:
                    out = self.client._chat_json(system, user)  # 不走 5 分鐘冷卻，免得把 Google 忙碌當成程式錯誤
                    self.log.append(out)
                    time.sleep(1)
                    return out
                except LLMError as e:
                    body = getattr(e.__cause__, "read", bytes)() or b""
                    if b"PerDay" in body or b"per day" in body:
                        self.stopped = "今天的 Gemini 免費額度用完了，台灣時間約下午 4 點恢復"
                        raise LLMError(self.stopped) from None
                    time.sleep(5 * (attempt + 1))
            self.log.append("GEMINI失敗")
            raise LLMError("Gemini 沒有回應")

    return Gemini()


def read_cases(path, ids):
    lines = [x for x in path.read_text(encoding="utf-8").splitlines() if x.strip() and not x.startswith("#")]
    cases = [(x.split("|") + ["", "", ""])[:4] for x in lines]
    unknown = ids - {c[0] for c in cases}
    if unknown:
        sys.exit("沒有這些編號：" + "、".join(sorted(unknown)))
    return [c for c in cases if not ids or c[0] in ids]


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--ai", action="store_true", help="用 Gemini（會花額度）")
    p.add_argument("--ids", default="", help="只跑這些編號，逗號分隔")
    p.add_argument("--max-calls", type=int, default=350)
    p.add_argument("--cases", type=Path, default=ROOT / "scripts/chat_cases.txt")
    p.add_argument("--out", type=Path, help="預設 instance/chat_check_ai.txt 或 chat_check_rule.txt（不進 git）")
    p.add_argument("--fresh", action="store_true", help="刪掉舊的輸出，從頭跑")
    a = p.parse_args()
    out = a.out or ROOT / f"instance/chat_check_{'ai' if a.ai else 'rule'}.txt"
    cases = read_cases(a.cases, {x for x in a.ids.split(",") if x})
    out.parent.mkdir(parents=True, exist_ok=True)
    if a.fresh or not a.ai:
        out.unlink(missing_ok=True)
    old = out.read_text(encoding="utf-8") if out.exists() else ""
    # 接著跑：跳過跑過的，但 Gemini 失敗的要重跑；指定 --ids 時一律重跑，新結果接在檔案最後
    done = {b.split(" ", 1)[0] for b in old.split("\n#")[1:] if FAILED not in b}
    todo = [c for c in cases if a.ids or c[0] not in done]
    start_database()
    try:
        run(todo, out, gemini(a.max_calls) if a.ai else None)
    finally:
        subprocess.run(["docker", "stop", CONTAINER], stdout=subprocess.DEVNULL)


def run(cases, out, ai):
    from fastapi.testclient import TestClient
    from backend.integrations.llm.client import get_llm_client
    from backend.kernel.clock import today_tw
    from backend.kernel.db import database_url
    from backend.main import create_app
    from backend.recipes.infrastructure.dish_finder import get_idea_llm
    from backend.recipes.infrastructure.mealdb_source import get_recipe_source

    assert database_url().port == 5434, "只能用測試資料庫"
    app = create_app()
    app.dependency_overrides.update(
        {get_recipe_source: lambda: None, get_llm_client: lambda: ai, get_idea_llm: lambda: ai}
    )
    client = TestClient(app)
    token = {}

    def call(method, path, body=None):
        r = client.request(method, "/api/v1" + path, json=body, headers=token)
        assert r.status_code < 300, (path, r.text[:300])
        return r.json()["data"] if r.content else None

    login = {"email": "chat-check@example.invalid", "password": secrets.token_urlsafe(18)}
    call("POST", "/auth/register", {**login, "display_name": "檢測"})
    token["Authorization"] = "Bearer " + call("POST", "/auth/login", login)["access_token"]
    stock = {"雞蛋": 6, "紅蘿蔔": 4, "洋蔥": 12, "馬鈴薯": 7, "雞腿": 30, "牛肉片": 20, "鮭魚": 17}
    for name, days in stock.items():
        expiry = (today_tw() + timedelta(days=days)).isoformat()
        food = {"name": name, "storage": "refrigerated", "expiry_source": "label", "expiry_date": expiry}
        call("POST", "/ingredients", food)
    for tool in call("GET", "/kitchenware"):
        call("PUT", f"/kitchenware/{tool['id']}/ownership", {"owned": True})

    done = flagged = 0
    try:
        for ident, talk, want, ban in cases:
            member = None
            lines = [f"\n#{ident} {talk}"]
            if talk.startswith("@花生 "):
                talk = talk[4:]
                member = call("POST", "/family/members", {"name": "家人", "allergens": ["花生"]})["id"]
            history, limits, failed = [], [], False
            try:
                for said in talk.split(" / "):
                    if ai:
                        ai.log = []
                    body = {"servings": 2, "count": 3, "message": said, "history": history[-5:], "diets": limits}
                    reply = call("POST", "/recipes/chat", body)
                    if ai and ai.stopped:
                        raise Stop(ai.stopped)
                    history.append(said)
                    limits = reply["diets"]
                    lines.append(f"  〔{said}〕→ {reply['understood']}")
                    lines += [f"      {r['title']}（{r['reason'][:60]}）" for r in reply["recipes"]]
                    if ai:
                        failed = failed or "GEMINI失敗" in ai.log
                        lines.append("      模型：" + json.dumps(ai.log, ensure_ascii=False)[:400])
            finally:
                if member:
                    call("DELETE", f"/family/members/{member}")
            lines.append("  說明：" + reply["note"][:250])
            titles = " ".join(r["title"] for r in reply["recipes"])
            foods = " ".join(i["name"] for r in reply["recipes"] for i in r["ingredients"])
            words = lambda text: [w.strip() for w in text.replace("、", ",").split(",") if w.strip()]
            bad = []
            if want and not any(w in reply["understood"] + titles for w in words(want)):
                bad.append("沒記得：" + want)
            bad += [
                "出現：" + w
                for w in words(ban)
                if w in (titles + " " + foods).replace("牛番茄", "番茄").replace("無蛋", "")
            ]
            if failed:
                bad.append(FAILED)
            if bad:
                lines.append("  ⚠ " + "；".join(bad))
                flagged += 1
            with out.open("a", encoding="utf-8") as f:
                f.write("\n".join(lines) + "\n")
            done += 1
    except Stop as e:
        print("提早停止：", e)
    print(f"這次完成 {done}／{len(cases)} 組，{flagged} 組有標記", f"，Gemini 用了 {ai.calls} 次" if ai else "")
    print("結果：", out)


if __name__ == "__main__":
    main()
