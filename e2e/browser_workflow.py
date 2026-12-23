"""真實 Chromium 點擊、輸入及 HTTP 驗收；兩種 profile 共用完全相同的流程。"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit
import re
from playwright.sync_api import expect
from scripts.check_docker import synthetic_png
from e2e.browser_fixture import RECIPE_NAME, SAMPLE_NAME


def run(browser, base, tag, password, admin_name, report):
    contexts = []
    page_errors = []
    unexpected_external = []

    def context():
        c = browser.new_context(viewport={"width": 1366, "height": 900},
                                timezone_id="Asia/Taipei", service_workers="block")
        contexts.append(c)
        def local_only(route):
            url = urlsplit(route.request.url)
            if url.scheme in ("data", "blob") or (url.scheme, url.netloc) == ("http", urlsplit(base).netloc):
                route.continue_()
            else:
                unexpected_external.append(url.scheme)
                route.abort()
        c.route("**/*", local_only)
        p = c.new_page()
        p.set_default_timeout(12000)
        p.on("pageerror", lambda _: page_errors.append("pageerror"))
        return p

    def step(name, fn):
        report.append({"case":name,"status":"RUNNING"})
        try:
            out = fn()
        except Exception:
            report[-1]["status"] = "FAIL"
            raise
        report[-1]["status"] = "PASS"
        print("PASS", name, flush=True)
        return out

    def action(p, method, path, status, click):
        with p.expect_response(lambda r: r.request.method == method and urlsplit(r.url).path == "/api/v1"+path) as result:
            click()
        response = result.value
        assert response.status == status, f"{method} {path}: expected {status}, got {response.status}"
        envelope = response.json()
        assert envelope["success"] is (status < 400)
        return envelope.get("data")

    def direct(p, method, path, status, role="member", payload=None, old_token=None):
        # 真實 HTTP 請求，用來測試角色／資源越權，不透過 UI 的主動封鎖。
        r = p.evaluate("""async ({method,path,role,payload,old}) => {
          const t=old ?? sessionStorage.getItem('freshchef-modern.'+role+'.token');
          const h={'Accept':'application/json'};
          if(t) h.Authorization='Bearer '+t;
          if(payload!==null) h['Content-Type']='application/json';
          const response=await fetch('/api/v1'+path,{method,headers:h,body:payload===null?undefined:JSON.stringify(payload)});
          return {status:response.status,body:await response.json()};
        }""", {"method":method,"path":path,"role":role,"payload":payload,"old":old_token})
        assert r["status"] == status, f"{method} {path}: expected {status}, got {r['status']}"
        assert r["body"]["success"] is (status < 400)
        return r["body"].get("data")

    def goto(p, hash):
        p.evaluate("(x)=>location.hash=x", hash)

    def submit(p, form):
        p.locator(form+" button[type=submit]").click()

    def register(p, email, name):
        p.goto(base+"/#2", wait_until="domcontentloaded")
        p.locator("#auth-form [name=email]").fill(email)
        p.locator("#auth-form [name=display_name]").fill(name)
        p.locator("#auth-form [name=password]").fill(password)
        identity = action(p,"POST","/auth/register",201,lambda:submit(p,"#auth-form"))
        expect(p.get_by_role("heading",name="登入",exact=True)).to_be_visible()
        p.locator("#auth-form [name=email]").fill(email)
        p.locator("#auth-form [name=password]").fill(password)
        action(p,"POST","/auth/login",200,lambda:submit(p,"#auth-form"))
        expect(p.get_by_role("heading",name="首頁總覽")).to_be_visible()
        expect(p.locator("#who")).to_contain_text(name)
        expect(p.locator("#overview")).to_contain_text("庫存食材")
        assert direct(p,"GET","/users/me",200)["id"] == identity["id"]
        return identity

    a = context()
    b = context()
    try:
        email_a = f"e2e-a-{tag}@example.invalid"
        email_b = f"e2e-b-{tag}@example.invalid"
        step("E2E-01 會員註冊登入與首頁", lambda:register(a,email_a,"合成驗收會員A"))

        def recognize():
            goto(a,"5/recognize")
            a.locator("#recognize-form [name=file]").set_input_files({"name":"test.png","mimeType":"image/png","buffer":synthetic_png()})
            a.locator("#recognize-form [name=consent]").check()
            action(a,"POST","/ingredients/recognize",200,lambda:submit(a,"#recognize-form"))
            expect(a.locator("#recognized article").first).to_contain_text("食材名稱：雞蛋")
            assert direct(a,"GET","/ingredients",200) == []
            # 自動開啟的六格可取消；候選保留後再驗證單筆核對表單。
            dialog = a.locator(".photo-intake-dialog[open]")
            expect(dialog).to_be_visible()
            expect(dialog.locator(".photo-intake-card").first).to_contain_text("雞蛋")
            dialog.locator("#photo-intake-cancel").click()
            expect(dialog).to_have_count(0)
            a.locator("#recognized article").first.get_by_role("button",name="核對後入庫").click()
            expect(a.locator("#ingredient-form [name=name]")).to_have_value("雞蛋")
        step("E2E-02 圖片候選與確認前不入庫（AI替身）",recognize)

        def inventory():
            expiry = (datetime.now(timezone(timedelta(hours=8))).date()+timedelta(days=1)).isoformat()
            storage = a.locator("#ingredient-form [name=storage]")
            storage.select_option("room_temperature")
            storage.select_option("refrigerated")
            expect(a.locator("#estimate-result")).to_contain_text("14 天")
            a.locator("#ingredient-form [name=expiry_date]").fill(expiry)
            a.locator("#ingredient-form [name=expiry_source]").select_option("label")
            row = action(a,"POST","/ingredients",201,lambda:submit(a,"#ingredient-form"))
            ident = row["id"]
            expect(a.get_by_role("heading",name="食材詳細資料")).to_be_visible()
            a.get_by_role("link",name="修改食材",exact=True).click()
            a.locator("#ingredient-form [name=notes]").fill("E2E合成備註")
            action(a,"PATCH",f"/ingredients/{ident}",200,lambda:submit(a,"#ingredient-form"))
            expect(a.locator(".detail-grid")).to_contain_text("E2E合成備註")
            goto(a,"4")
            expect(a.locator(".inventory-grid")).to_contain_text("雞蛋")
            return ident
        ingredient_id = step("E2E-03 庫存新增、修改、列表", inventory)

        def notices():
            goto(a,"18")
            expect(a.locator(".notice-row").first).to_contain_text("雞蛋")
            action(a,"POST","/notifications/read-all",200,lambda:a.locator("#read-all").click())
            expect(a.locator(".notice-row .muted").first).to_have_text("已讀")
        step("E2E-04 效期通知與已讀",notices)

        def family_tools():
            goto(a,"19")
            a.locator("#servings-form [name=servings]").fill("2")
            action(a,"PUT","/family/settings",200,lambda:submit(a,"#servings-form"))
            a.locator("#member-form [name=name]").fill("合成家庭成員")
            action(a,"POST","/family/members",201,lambda:submit(a,"#member-form"))
            expect(a.locator(".member-row").first).to_contain_text("合成家庭成員")
            goto(a,"7")
            tools = direct(a,"GET","/kitchenware",200)
            tool = next(t for t in tools if t["name"]=="炒鍋")
            action(a,"PUT",f"/kitchenware/{tool['id']}/ownership",200,lambda:a.locator(f"#tool-{tool['id']}").click())
            expect(a.locator(f"#tool-{tool['id']}")).to_have_text("取消擁有")
        step("E2E-05 家庭設定與廚具 ownership",family_tools)

        def recommendation():
            goto(a,"8")
            expect(a.locator("#recipe-form [name=servings]")).to_have_value("2")
            food = a.locator(f"#recipe-form [name=ingredient_ids][value='{ingredient_id}']")
            expect(food).not_to_be_checked()
            a.locator("#recipe-form [name=consent]").check()
            submit(a,"#recipe-form")
            expect(a.locator("#recipe-form [data-error]")).to_have_text("請至少勾選一樣食材")
            food.check()
            rows = action(a,"POST","/recipes/recommendations",200,lambda:submit(a,"#recipe-form"))
            rid = rows[0]["id"]
            assert rows[0]["title"]==RECIPE_NAME and any(not i["available"] for i in rows[0]["ingredients"])
            expect(a.locator("#recipe-results").get_by_role("heading",name=RECIPE_NAME)).to_be_visible()
            expect(a.locator("#recipe-form [name=consent]")).to_be_checked()   # 結果顯示在同一頁，設定還在
            assert urlsplit(a.url).fragment=="8"
            again = action(a,"POST","/recipes/recommendations",200,lambda:a.locator("[data-more]").click())
            assert again and all(r["title"]!=RECIPE_NAME or "剛才推薦過" in r.get("reason","") or not r.get("reason") for r in again)
            expect(a.locator("[data-more]")).to_be_enabled()
            rid = next((r["id"] for r in again if r["title"]==RECIPE_NAME),rid)
            a.get_by_role("link",name="查看料理",exact=True).first.click()
            expect(a.locator("#recipe-shopping")).to_be_visible()
            assert direct(a,"GET",f"/ingredients/{ingredient_id}",200)["stock_status"]=="remaining"
            return rid
        recipe_id = step("E2E-06 今日推薦（食譜資料庫）、缺料與未扣庫存",recommendation)

        def shopping():
            action(a,"POST","/shopping/from-recipe",200,lambda:submit(a,"#recipe-shopping"))
            row = a.locator(".shopping-row").filter(has_text="番茄")
            expect(row).to_be_visible()
            items = direct(a,"GET","/shopping/items",200)
            ident = next(x["id"] for x in items if x["name"] in ("番茄","牛番茄"))
            action(a,"PATCH",f"/shopping/items/{ident}",200,lambda:a.locator(f"#shop-toggle-{ident}").click())
            expect(row.locator("p")).to_contain_text("已買")
            assert len(direct(a,"GET","/ingredients",200))==1
            return ident
        shopping_id = step("E2E-07 食譜缺料轉採買、標記已買不入庫",shopping)

        def cooking():
            goto(a,f"11/{recipe_id}")
            a.locator(f"#complete-form [name=status-{ingredient_id}]").select_option("depleted")
            a.once("dialog",lambda d:d.accept())
            result = action(a,"POST",f"/recipes/{recipe_id}/complete",200,lambda:submit(a,"#complete-form"))
            assert result["updated_ingredients"][0]["stock_status"]=="depleted"
            expect(a.get_by_role("heading",name=re.compile("已保存料理紀錄"))).to_be_visible()
            a.get_by_role("link",name="查看料理日記",exact=True).click()
            expect(a.get_by_role("heading",name=RECIPE_NAME)).to_be_visible()
            assert direct(a,"GET","/ingredients",200)==[]
            goto(a,f"11/{recipe_id}")
            a.get_by_role("button",name="開始另一次料理",exact=True).click()
            expect(a.locator("#recipe-form")).to_be_visible()   # 回到智慧料理推薦，不是同一道菜的確認頁
            assert urlsplit(a.url).fragment=="8"
        step("E2E-08 料理完成、已用完與料理日記",cooking)

        def nutrition():
            goto(a,"15")
            a.locator("#nutrition-form [name=q]").fill(SAMPLE_NAME)
            action(a,"GET","/nutrition",200,lambda:submit(a,"#nutrition-form"))
            r = a.locator("#nutrition-results")
            expect(r).to_contain_text(SAMPLE_NAME)
            expect(r).to_contain_text("每 100 公克")
            expect(r).to_contain_text("未提供")
            expect(r).to_contain_text("0 mg")
        step("E2E-09 合成營養樣品、缺值非0",nutrition)

        def market():
            goto(a,"13")
            a.locator("#market-search [name=keyword]").fill("牛番茄")
            action(a,"GET","/shopping/live-prices",200,lambda:submit(a,"#market-search"))
            item=a.locator(".market-grid > article").filter(has=a.get_by_role("heading",name="牛番茄",exact=True))
            expect(item).to_contain_text("全聯福利中心")
            expect(item).to_contain_text("NT$ 65")
        step("E2E-10 賣場即時比價",market)

        def weekly():
            goto(a,"7")
            tool=next(t for t in direct(a,"GET","/kitchenware",200) if t["name"]=="電鍋")
            action(a,"PUT",f"/kitchenware/{tool['id']}/ownership",200,lambda:a.locator(f"#tool-{tool['id']}").click())
            expect(a.locator(f"#tool-{tool['id']}")).to_have_text("取消擁有")
            goto(a,"16")
            a.locator("#plan-form [name=budget]").fill("1500")
            a.locator("#plan-form [name=people]").fill("2")
            plan=action(a,"POST","/meal-plans/draft",200,lambda:submit(a,"#plan-form"))["plan"]
            expect(a.locator("#confirm-plan")).to_be_visible()
            ident=action(a,"POST","/meal-plans/confirm",201,lambda:submit(a,"#confirm-plan"))["id"]
            expect(a.get_by_role("heading",name=f"已保存計畫 #{ident}")).to_be_visible()
            a.reload()
            assert plan["scope"]=="dinner" and len(plan["days"])==7 and plan["estimated_total"]<=1500
            expect(a.get_by_role("heading",name=f"已保存計畫 #{ident}")).to_be_visible()
            expect(a.locator(".plan-metrics")).to_contain_text("七餐預算")
            assert direct(a,"GET",f"/meal-plans/{ident}",200)["days"]==plan["days"]
            a.get_by_role("link",name="確認一週食材採買").click()
            expect(a.locator("#weekly-shopping")).to_be_visible()
            a.once("dialog",lambda d:d.accept())
            action(a,"POST",f"/meal-plans/{ident}/shopping",200,lambda:submit(a,"#weekly-shopping"))
            expect(a.locator("#shopping-form")).to_be_visible()
            assert direct(a,"GET","/ingredients",200)==[]
            return ident
        plan_id=step("E2E-11 七天晚餐快照、依ID讀取、轉採買",weekly)

        def isolation():
            register(b,email_b,"合成驗收會員B")
            assert direct(b,"GET","/ingredients",200)==[]
            assert direct(b,"GET","/shopping/items",200)==[]
            assert direct(b,"GET","/recipes/history",200)==[]
            direct(b,"GET",f"/ingredients/{ingredient_id}",404)
            direct(b,"GET",f"/recipes/{recipe_id}",404)
            direct(b,"PATCH",f"/shopping/items/{shopping_id}",404,payload={"checked":False})
            assert next(x for x in direct(a,"GET","/shopping/items",200) if x["id"]==shopping_id)["checked"] is True
            direct(b,"GET",f"/meal-plans/{plan_id}",404)
            direct(a,"GET","/admin/members",403)
        step("E2E-12 跨會員與會員越權拒絕",isolation)

        def admin():
            # 同一分頁：確認會員與管理者 sessionStorage 獨立。
            a.goto(base+"/admin.html")
            a.locator("#admin-login [name=username]").fill(admin_name)
            a.locator("#admin-login [name=password]").fill(password)
            action(a,"POST","/admin/login",200,lambda:submit(a,"#admin-login"))
            expect(a.locator("#admin-app")).to_contain_text(email_a)
            expect(a.locator("#admin-app")).to_contain_text(email_b)
            direct(a,"GET","/users/me",403,role="admin")
            goto(a,"categories")
            category = "E2E-"+tag
            a.locator("#master-form [name=name]").fill(category)
            action(a,"POST","/admin/categories",201,lambda:submit(a,"#master-form"))
            expect(a.locator(".admin-master-row").filter(has_text=category)).to_be_visible()
            goto(a,"logs")
            expect(a.locator(".admin-table")).to_be_visible()
            direct(a,"GET","/admin/system-status",403)
            goto(a,"status")
            expect(a.locator("#admin-app")).to_contain_text("系統運行狀態")
            expect(a.locator(".ops-metric").filter(has_text="PostgreSQL")).to_contain_text("連線與 migration 檢查通過")
            expect(a.locator("#admin-app")).to_contain_text("外部服務")
            action(a,"GET","/admin/system-status",200,lambda:a.locator("#ops-refresh").click())
            t = a.evaluate("sessionStorage.getItem('freshchef-modern.admin.token')")
            a.once("dialog",lambda d:d.accept())
            action(a,"POST","/admin/logout",200,lambda:a.locator("#admin-logout").click())
            expect(a.locator("#admin-login")).to_be_visible()
            direct(a,"GET","/admin/members",401,role="admin",old_token=t)
            direct(a,"GET","/admin/system-status",401,role="admin",old_token=t)
            a.goto(base+"/#3")
            expect(a.locator("#who")).to_contain_text("合成驗收會員A")
        step("E2E-13 管理後台、主檔稽核、運行監控與角色隔離",admin)

        def logout():
            goto(a,"20")
            old = a.evaluate("sessionStorage.getItem('freshchef-modern.member.token')")
            action(a,"POST","/auth/logout",200,lambda:a.locator("#logout").click())
            expect(a.locator("#auth-form")).to_be_visible()
            direct(a,"GET","/users/me",401,old_token=old)
            assert direct(b,"GET","/users/me",200)["email"]==email_b
        step("E2E-14 會員登出撤銷且另一會員不受影響",logout)

        def responsive():
            b.set_viewport_size({"width":390,"height":844})
            goto(b,"3")
            expect(b.get_by_role("heading",name="首頁總覽")).to_be_visible()
            expect(b.locator("#overview")).to_contain_text("庫存食材")
            assert b.evaluate("document.documentElement.scrollWidth <= innerWidth+2"), "mobile layout overflow"
            assert not page_errors, "uncaught browser errors"
            assert not unexpected_external, "unexpected external request blocked"
        step("E2E-15 手機寬度、瀏覽器例外與外部請求",responsive)
    finally:
        for c in contexts:
            c.close()
