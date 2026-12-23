"""明確標示的離線 HTTP 測試替身，不是正式 API 實作。不讀 .env、不連 PostgreSQL。"""
from __future__ import annotations

from datetime import date, datetime, timezone
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Lock, Thread
from urllib.parse import urlsplit, parse_qs
import json
import secrets
from contextlib import contextmanager

NUTRITION_SOURCE = "https://example.invalid/freshchef-e2e"
SAMPLE_NAME = "E2E合成營養樣品"
RECIPE_NAME = "E2E合成番茄炒蛋"
FIXTURE_NUTRITION_ID = "e2e-sample"
SAMPLE_NUTRIENTS = dict(energy=1, protein=None, carbs=None, fat=None, sugar=None, sodium=0, fiber=None)


def recipe_candidate(tool_id: int) -> dict:
    return {"title": RECIPE_NAME, "difficulty": "easy", "minutes": 10,
            "ingredients": [{"name": "雞蛋", "quantity": 2, "unit": "顆"},
                            {"name": "番茄", "quantity": 1, "unit": "顆"}],
            "steps": ["合成測試步驟，不作料理指導"], "kitchenware_ids": [tool_id], "warnings": []}


def stamp():
    return datetime.now(timezone.utc).isoformat()


class FixtureState:
    def __init__(self, username, password):
        self.admin = (username, password)
        self.accounts, self.tokens = {}, {}
        self.seq = 0
        self.lock = Lock()
        self.categories = [{"id": self.ident(), "name": "蛋", "active": True}]

    def ident(self):
        self.seq += 1
        return self.seq

    @staticmethod
    def offer():
        return dict(store="全聯",product_name="牛番茄",price=65.0,currency="TWD",package_quantity=500,
                    unit="克",source_type="demo",source_url=None,observed_at=None,availability="unknown")

    def dispatch(self, method, path, query, body, authorization):
        def ok(data, status=200):
            return status, {"success": True, "data": data}

        def fail(status, msg="合成驗收錯誤"):
            return status, {"success": False, "error": {"code": "E2E_FIXTURE", "message": msg}}

        def login(role, principal):
            token = secrets.token_urlsafe(20)
            self.tokens[token] = (role, principal)
            return ok({"access_token": token, "token_type": "Bearer", "expires_in": 3600})

        with self.lock:
            if path == "/auth/register" and method == "POST":
                email = body["email"]
                if email in self.accounts:
                    return fail(409)
                user = dict(id=self.ident(), email=email, display_name=body["display_name"], avatar_url=None)
                self.accounts[email] = dict(user=user, password=body["password"], items={}, shopping={},
                                            members={}, servings=1, owned=set(), recipes={}, history=[], notices={}, plans={})
                return ok(user, 201)
            if path == "/auth/login" and method == "POST":
                email = body["email"]
                if email not in self.accounts or self.accounts[email]["password"] != body["password"]:
                    return fail(401, "登入失敗")
                return login("member", email)
            if path == "/admin/login" and method == "POST":
                if (body["username"], body["password"]) != self.admin:
                    return fail(401)
                return login("admin", self.admin[0])
            if path == "/shopping/prices":
                return ok([self.offer()] if not query.get("keyword") or "番茄" in query["keyword"][0] else [])
            token = authorization.removeprefix("Bearer ")
            identity = self.tokens.get(token)
            if not identity:
                return fail(401)
            role, principal = identity
            if (role == "admin") != path.startswith("/admin/"):
                return fail(403)
            if path in ("/auth/logout", "/admin/logout") and method == "POST":
                del self.tokens[token]
                return ok({"message": "已登出"})
            if role == "admin":
                if path == "/admin/system-status" and method == "GET":
                    # 明確僅給瀏覽器合成 fixture；正式 API 由真實 Monitor 資料提供。
                    return ok(dict(scope="single_process",uptime_seconds=0,
                        database=dict(status="ready",age_seconds=0),
                        requests=dict(total=0,status_classes={"2xx":0,"3xx":0,"4xx":0,"5xx":0,"other":0},
                                      stream_failed=0,average_ms=None,p95_ms=None,p95_sample_size=0),
                        recent=[],services={name:dict(ok=0,unavailable=0,failed=0,last_outcome=None,last_at=None)
                                             for name in ("ai_text","ai_vision","smtp")},
                        configuration=dict(ai_text="disabled",ai_vision="disabled",smtp="invalid")))
                if path == "/admin/members":
                    return ok([dict(id=a["user"]["id"], name=a["user"]["display_name"], email=email,
                                    created_at=stamp(), last_login=None) for email,a in self.accounts.items()])
                if path == "/admin/logs":
                    return ok([dict(id=1, actor=principal, action="list_members", result="success", detail="", created_at=stamp())])
                if path == "/admin/categories":
                    if method == "POST":
                        row = dict(id=self.ident(), name=body["name"], active=True)
                        self.categories.append(row)
                        return ok(row, 201)
                    return ok(self.categories)
                return fail(404)
            account = self.accounts[principal]
            items, shopping, members = account["items"], account["shopping"], account["members"]
            if path == "/users/me":
                return ok(account["user"])
            if path == "/dashboard":
                active = [r for r in items.values() if r["stock_status"] == "remaining"]
                return ok(dict(ingredient_count=len(active), expiring_count=len(active), expired_count=0,
                               unknown_expiry_count=0, shopping_pending_count=sum(not r["checked"] for r in shopping.values()), expiring_items=active))
            if path == "/ingredients/categories":
                return ok(self.categories)
            if path == "/ingredients/estimate-expiry" and method == "POST":
                from backend.inventory_rules import estimate_expiry

                result = estimate_expiry(
                    body["name"],
                    body["storage"],
                    date.fromisoformat(body["purchase_date"]),
                    body.get("opened_date"),
                    body.get("shelf_life"),
                )
                if result["estimated_date"] is not None:
                    result["estimated_date"] = result["estimated_date"].isoformat()
                return ok(result)
            if path in ("/ingredients", "/ingredients/expiring"):
                if method == "POST":
                    row = {**body, "id": self.ident(), "stock_status": "remaining", "status": "expiring"}
                    items[row["id"]] = row
                    return ok(row, 201)
                return ok([r for r in items.values() if r["stock_status"] == "remaining" or query.get("include_depleted") == ["true"]])
            if path == "/ingredients/recognize":
                from backend.inventory_rules import today_tw

                return ok({
                    "items": [{"name": "雞蛋", "alternatives": ["鴨蛋"], "category": "蛋",
                               "expiry_date": None, "storage_method": None, "shelf_life": None}],
                    "purchase_date": today_tw().isoformat(),
                    "category_suggestions": [[{"name": name, "categories": ["蛋"]}
                                              for name in ("雞蛋", "鴨蛋")]],
                })
            if path.startswith("/ingredients/") and path.split("/")[-1].isdigit():
                ident = int(path.split("/")[-1])
                if ident not in items:
                    return fail(404)
                if method == "PATCH":
                    items[ident].update(body)
                return ok(items[ident])
            if path == "/family/settings":
                if method == "PUT":
                    account["servings"] = body["servings"]
                return ok({"servings": account["servings"]})
            if path == "/family/members":
                if method == "POST":
                    row = {"id": self.ident(), **body}
                    members[row["id"]] = row
                    return ok(row, 201)
                return ok(list(members.values()))
            if path == "/notifications":
                for row in items.values():
                    if row["status"] == "expiring" and row["id"] not in account["notices"]:
                        account["notices"][row["id"]] = dict(id=self.ident(), ingredient_id=row["id"], type="expiring",
                                                             message=row["name"]+" 即將到期", read=False, created_at=stamp())
                return ok(list(account["notices"].values()))
            if path == "/notifications/read-all":
                for n in account["notices"].values():
                    n["read"] = True
                return ok({"message":"已讀"})
            if path == "/kitchenware":
                return ok([dict(id=i,name=name,owned=i in account["owned"]) for i,name in [(1,"炒鍋"),(2,"電鍋")]
                           if query.get("owned") != ["true"] or i in account["owned"]])
            if path.startswith("/kitchenware/") and path.endswith("/ownership"):
                i=int(path.split("/")[2])
                if body["owned"]: account["owned"].add(i)
                else: account["owned"].discard(i)
                return ok({"id":i,"name":"炒鍋" if i==1 else "電鍋","owned":i in account["owned"]})
            if path == "/recipes/recommendations":
                row = recipe_candidate(1)
                ident = self.ident()
                for ingredient in row["ingredients"]:
                    match = next((x for x in items.values() if x["name"] == ingredient["name"]), None)
                    ingredient.update(ingredient_id=match["id"] if match else None, available=match is not None)
                recipe = {"id": ident, "servings": body["servings"], "image_url": None,
                          "required_kitchenware": ["炒鍋"], **{k:v for k,v in row.items() if k!="kitchenware_ids"}}
                account["recipes"][ident] = recipe
                return ok([recipe])
            if path == "/recipes/history":
                return ok(account["history"])
            if path.startswith("/recipes/") and path.split("/")[2].isdigit():
                ident = int(path.split("/")[2])
                if ident not in account["recipes"]:
                    return fail(404)
                if path.endswith("/complete"):
                    updated = []
                    for c in body["consumptions"]:
                        row = items[c["ingredient_id"]]
                        row["stock_status"] = c["stock_status"]
                        if c["stock_status"] == "depleted":
                            row["status"] = "depleted"
                        updated.append(row)
                    account["history"].append(account["recipes"][ident])
                    return ok({"cooking_id": self.ident(), "updated_ingredients": updated})
                return ok(account["recipes"][ident])
            if path == "/meal-plans" and method == "GET":
                return ok(list(reversed(account["plans"].values()))[:30])
            if path.startswith("/meal-plans/week/"):
                return ok({"id": account.get("weeks", {}).get(path.split("/")[-1])})
            if path == "/meal-plans/confirm":
                plan = account.pop("draft")
                account["plans"][plan["id"]] = plan
                account.setdefault("weeks", {})[plan["week_start"]] = plan["id"]
                return ok({"id": plan["id"]}, 201)
            if path in ("/meal-plans", "/meal-plans/draft") and method == "POST":
                ident=self.ident()
                purchase=dict(name="牛番茄",quantity=500,unit="克",offer=self.offer(),packs=1,total=65)
                plan=dict(id=ident,scope="dinner",budget=body["budget"],people=body["people"],estimated_total=65,
                          days=[dict(day=i,title="合成晚餐",tool="炒鍋",ingredients=[],steps=["合成步驟"]) for i in range(1,8)],
                          purchases=[purchase],created_at=stamp())
                if path.endswith("/draft"):
                    plan["week_start"] = body["week_start"]
                    account["draft"] = plan
                    return ok(dict(plan=plan, mode="規則排程", snapshot="fixture", signature="fixture"))
                account["plans"][ident]=plan
                return ok(plan,201)
            if path.startswith("/meal-plans/"):
                ident=int(path.split("/")[2])
                if ident not in account["plans"]: return fail(404)
                if not path.endswith("/shopping"): return ok(account["plans"][ident])
                for x in body["items"]:
                    row={k:x[k] for k in ("name","quantity","unit")}
                    row.update(id=self.ident(),checked=False)
                    shopping[row["id"]]=row
                return ok(list(shopping.values()))
            if path == "/shopping/from-recipe":
                for x in body["items"]:
                    row = {k: x[k] for k in ("name","quantity","unit")}
                    row.update(id=self.ident(), checked=False)
                    shopping[row["id"]] = row
                return ok(list(shopping.values()))
            if path == "/shopping/live-prices":
                return ok(dict(observed_at="2026-01-01T00:00:00Z",rows=[
                    dict(store="全聯福利中心",website="https://example.test/",products=[
                        dict(product_title="牛番茄",url="https://example.test/item",price=65)
                    ])
                ]))
            if path == "/shopping/items":
                if method == "POST":
                    row = {"id":self.ident(), **body}
                    shopping[row["id"]] = row
                    return ok(row,201)
                return ok(list(shopping.values()))
            if path.startswith("/shopping/items/"):
                ident = int(path.split("/")[-1])
                if ident not in shopping:
                    return fail(404)
                if method == "DELETE":
                    del shopping[ident]
                    return ok({"message":"已刪除"})
                shopping[ident].update(body)
                return ok(shopping[ident])
            if path == "/nutrition":
                return ok(dict(items=[dict(id=FIXTURE_NUTRITION_ID,name=SAMPLE_NAME,aliases="",description="E2E 合成數值，非真實營養資料",nutrients=SAMPLE_NUTRIENTS)],source=NUTRITION_SOURCE,basis_g=100))
            return fail(404, "Fixture 未涵蓋此端點")


@contextmanager
def serve_fixture(dist: Path, username: str, password: str):
    state = FixtureState(username, password)

    class Handler(SimpleHTTPRequestHandler):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, directory=str(dist), **kwargs)

        def log_message(self, *_):
            pass

        def dispatch(self):
            u = urlsplit(self.path)
            if not u.path.startswith("/api/v1/"):
                if self.command == "GET":
                    return super().do_GET()
                return self.send_error(404)
            try:
                raw = self.rfile.read(int(self.headers.get("Content-Length", "0")))
                body = json.loads(raw) if raw and self.headers.get("Content-Type","").startswith("application/json") else {}
                status, answer = state.dispatch(self.command, u.path.removeprefix("/api/v1"), parse_qs(u.query), body, self.headers.get("Authorization",""))
            except Exception:
                status, answer = 500, {"success":False,"error":{"code":"E2E_FIXTURE","message":"測試替身處理錯誤"}}
            raw = json.dumps(answer, ensure_ascii=False).encode()
            self.send_response(status)
            self.send_header("Content-Type","application/json; charset=utf-8")
            self.send_header("Content-Length",str(len(raw)))
            self.send_header("Cache-Control","no-store")
            self.end_headers()
            self.wfile.write(raw)
        do_GET = do_POST = do_PATCH = do_PUT = do_DELETE = dispatch

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(5)
