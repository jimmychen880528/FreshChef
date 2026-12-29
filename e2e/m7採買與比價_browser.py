"""Run from the repository root against a disposable, migrated freshchef_test DB."""
import os
import secrets
import sys
import threading
import time
from pathlib import Path

import uvicorn
from fastapi.staticfiles import StaticFiles
from playwright.sync_api import sync_playwright, expect

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from backend.kernel.db import database_url, transaction
from backend.main import create_app
from backend.models import User,Recipe,RecipeIngredient,Ingredient,ShoppingItem
from sqlalchemy import select, text


def run():
    db=database_url()
    if os.getenv("FRESHCHEF_PG_TEST")!="1" or (db.host,db.port,db.database,db.username)!=("127.0.0.1",5434,"freshchef_test","freshchef_test"):
        raise RuntimeError("Only run against the isolated test database")
    os.environ["JWT_SECRET_KEY"]=secrets.token_hex(32)
    email="m7-"+secrets.token_hex(8)+"@example.invalid"
    password=secrets.token_urlsafe(20)
    app=create_app()
    app.mount("/",StaticFiles(directory=ROOT/"frontend/dist",html=True))
    server=uvicorn.Server(uvicorn.Config(app,host="127.0.0.1",port=5199,log_level="error"))
    thread=threading.Thread(target=server.run,daemon=True)
    thread.start()
    base="http://127.0.0.1:5199/"
    try:
        for _ in range(100):
            if server.started:
                break
            time.sleep(.05)
        if not server.started:
            raise RuntimeError("Test server not ready")
        with sync_playwright() as pw:
            browser=pw.chromium.launch(channel=os.getenv("BROWSER_CHANNEL") or None)
            page=browser.new_page(viewport={"width":390,"height":844})
            page.set_default_timeout(25000)
            page.on("pageerror",lambda err:print("Page error",err))
            assert page.request.post(base+"api/v1/auth/register",data=dict(
                email=email,password=password,display_name="M7")).status==201
            with transaction() as s:
                uid=s.scalar(select(User.id).where(User.email==email))
                recipe=Recipe(user_id=uid,title="雞蛋測試",servings=1,difficulty="easy")
                s.add(recipe)
                s.flush()
                rid=recipe.id
                s.add(RecipeIngredient(user_id=uid,recipe_id=rid,name="雞蛋",quantity=1,unit="盒",available=False))
            page.goto(base+"#1")
            page.locator("#auth-form [name=email]").fill(email)
            page.locator("#auth-form [name=password]").fill(password)
            page.locator("#auth-form button[type=submit]").click()
            page.wait_for_url("**/#3")
            page.goto(base+"#10/"+str(rid))
            expect(page.locator("#recipe-shopping [name=missing]")).to_be_checked()
            page.locator("#recipe-shopping button[type=submit]").click()
            expect(page.locator(".shopping-row button")).to_have_text(["標記已買","編輯","比價","刪除"])
            page.locator('#shopping-form [name=name]').fill("牛奶")
            page.locator('#shopping-form [name=unit]').fill("瓶")
            page.locator('#shopping-form button[type=submit]').click()
            expect(page.locator(".shopping-row")).to_have_count(2)
            with transaction() as s:
                before=s.scalar(text("SELECT count(*) FROM price_comparisons"))
            page.locator('[data-shop-filter="pending"]').click()
            expect(page.locator('[data-shop-filter="pending"]')).to_have_attribute("aria-pressed","true")
            draft=page.locator('#shopping-form [name=name]')
            draft.fill("未儲存草稿")
            row=page.locator(".shopping-row").filter(has_text="雞蛋")
            original=row.text_content()
            for back in ("link","browser"):
                row.get_by_role("button",name="比價").click()
                expect(page.locator("#live-results h2")).to_have_text("雞蛋",timeout=30000)
                expect(page.locator("a[data-store]")).to_have_count(5,timeout=30000)
                expect(page.locator("#market-search [name=keyword]")).to_have_value("雞蛋")
                if back=="link":
                    queries=[]
                    page.on("request", lambda req: queries.append(req.url) if "/shopping/live-prices" in req.url else None)
                    button=page.locator("#market-search button[type=submit]")
                    store=page.locator("#market-search [name=store]")
                    page.locator("#market-items").select_option(label="牛奶")
                    expect(page.locator("#market-search [name=keyword]")).to_have_value("牛奶")
                    store.select_option(label="全聯福利中心")
                    expect(page.locator("#live-results article")).to_have_count(0)
                    assert not queries
                    button.click()
                    expect(page.locator("#live-results h2")).to_have_text("牛奶")
                    expect(page.locator("a[data-store]")).to_have_count(1,timeout=30000)
                    expect(page.locator("a[data-store]")).to_contain_text("全聯福利中心")
                    assert len(queries)==1
                    store.select_option(label="全部賣場")
                    page.locator("#market-items").select_option(label="全部待採買")
                    expect(page.locator("#live-results article")).to_have_count(0)
                    assert len(queries)==1
                    button.click()
                    expect(page.locator("a[data-store]")).to_have_count(10,timeout=50000)
                    expect(page.locator("#live-results article")).to_have_count(2)
                    page.get_by_role("link",name="返回採買清單").click()
                    expect(row).to_have_text(original)
                    expect(draft).to_have_value("未儲存草稿")
                    expect(page.locator('[data-shop-filter="pending"]')).to_have_attribute("aria-pressed","true")
            with transaction() as s:
                assert before==s.scalar(text("SELECT count(*) FROM price_comparisons"))
            print("Multiple searches, price rows unchanged:",before)
            expect(page.locator("a[data-store]")).to_have_text(["全聯福利中心 ↗","聖德科斯 ↗","萬家福 ↗","好市多 ↗","愛買 ↗"])
            expect(page.locator("a[data-store]").last).to_have_attribute("href","https://tw.buy.yahoo.com/search/product?p=%E6%84%9B%E8%B2%B7%20%E9%9B%9E%E8%9B%8B")
            expect(page.locator(".listrow").filter(has_text="全佑牧場").first).to_contain_text("暫無報價")
            amart = page.locator("h4:has(a[data-store])").last.locator("xpath=following-sibling::*[1]")
            if amart.get_attribute("data-no-product") is not None:
                expect(amart).to_contain_text("暫無此商品")
                expect(amart).to_contain_text("暫無報價")
            print("AMART",amart.inner_text())
            page.go_back()
            expect(row).to_have_text(original)
            expect(draft).to_have_value("未儲存草稿")
            page.locator('[data-shop-filter="all"]').click()
            expect(page.locator('[data-shop-filter="all"]')).to_have_attribute("aria-pressed","true")
            expect(page.locator(".shopping-row")).to_have_count(2)
            milk=page.locator(".shopping-row").filter(has_text="牛奶")
            milk.get_by_role("button",name="刪除").click()
            dialog=page.get_by_role("dialog")
            expect(dialog).to_contain_text("牛奶")
            dialog.get_by_role("button",name="取消").click()
            expect(milk).to_have_count(1)
            milk.get_by_role("button",name="刪除").click()
            dialog.get_by_role("button",name="確認刪除").click()
            expect(milk).to_have_count(0)
            expect(row).to_have_count(1)
            page.reload()
            expect(row).to_have_count(1)
            expect(milk).to_have_count(0)
            page.locator("[id^=shop-toggle-]").click()
            expect(page.locator("#m7-restock")).to_be_enabled()
            page.locator("#m7-restock").click()
            page.locator("#m7-cancel").click()
            expect(page.locator("#m7-form")).to_have_count(0)
            with transaction() as s:
                assert not s.scalar(select(Ingredient.id).where(Ingredient.user_id==uid))
            page.locator("#m7-restock").click()
            page.locator("#m7-form button[type=submit]").click()
            page.locator("[id^=again-]").click()
            expect(page.locator(".shopping-row")).to_have_count(1)
            page.goto(base+"#10/"+str(rid))
            expect(page.locator("#recipe-shopping [name=missing]")).not_to_be_checked()
            with transaction() as s:
                assert len(list(s.scalars(select(Ingredient).filter_by(user_id=uid))))==1
                assert len(list(s.scalars(select(ShoppingItem).filter_by(user_id=uid,checked=False))))==1
            print("PASS recipe, live comparison, cancel, restock, repeat and inventory preview")
            browser.close()
    finally:
        server.should_exit=True
        thread.join(5)
        with transaction() as s:
            uid=s.scalar(select(User.id).where(User.email==email))
            if uid:
                for table in ("shopping_items","recipe_ingredients","recipes","notifications","ingredients","user_sessions","password_resets","family_settings"):
                    s.execute(text(f"DELETE FROM {table} WHERE user_id=:uid"),{"uid":uid})
                s.execute(text("DELETE FROM users WHERE id=:uid"),{"uid":uid})


if __name__=="__main__":
    run()
