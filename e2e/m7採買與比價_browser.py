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
from backend.db import database_url,transaction
from backend.main import create_app
from backend.models import User,Recipe,RecipeIngredient,Ingredient,ShoppingItem
from sqlalchemy import select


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
            expect(page.locator(".shopping-row button")).to_have_text(["標記已買", "編輯", "比價", "刪除"])
            page.locator("[id^=shop-price-]").click()
            expect(page.locator("[id^=m7-price-] a[data-store]")).to_have_count(5,timeout=25000)
            expect(page.locator("[data-db-price]")).to_be_visible()
            expect(page.locator("a[data-store]")).to_have_text(["全聯福利中心 ↗","聖德科斯 ↗","萬家福 ↗","好市多 ↗","愛買 ↗"])
            expect(page.locator("a[data-store]").last).to_have_attribute("href","https://ai4.ysdt.com.tw/BW067863")
            expect(page.locator(".listrow").filter(has_text="全佑牧場").first).to_contain_text("暫無報價")
            amart = page.locator("h4:has(a[data-store])").last.locator("xpath=following-sibling::*[1]")
            if amart.get_attribute("data-no-product") is not None:
                expect(amart).to_contain_text("暫無此商品")
                expect(amart).to_contain_text("暫無報價")
            print("AMART",amart.inner_text())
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
            expect(page.locator("[id^=m7-price-] a[data-store]")).to_have_count(5,timeout=25000)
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
        from sqlalchemy import text
        with transaction() as s:
            uid=s.scalar(select(User.id).where(User.email==email))
            if uid:
                for table in ("shopping_items","recipe_ingredients","recipes","notifications","ingredients","user_sessions","password_resets","family_settings"):
                    s.execute(text(f"DELETE FROM {table} WHERE user_id=:uid"),{"uid":uid})
                s.execute(text("DELETE FROM users WHERE id=:uid"),{"uid":uid})


if __name__=="__main__":
    run()
