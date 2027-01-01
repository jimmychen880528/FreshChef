"""依工具查資料並寫成回答。每個函式只讀取；其他模組的資料一律經由對方的 api。"""

import re
from dataclasses import replace
from datetime import timedelta
from urllib.parse import quote

from sqlalchemy import text as sql

from ...food_knowledge import api as food
from ...household import api as household
from ...inventory import api as inventory
from ...kernel.clock import TW
from ...meal_planning import api as meal_planning
from ...notifications import api as notifications
from ...nutrition import api as nutrition
from ...pricing import api as pricing
from ...recipes import api as recipes
from ...shopping import api as shopping
from ..domain.nutrients import MEATS, NUTRIENT, aliases, asked_nutrients, choose, close, equal_names
from ..domain.routing import (PORTION, Route, CATEGORIES, PRONOUN, best_help, clean, find_day, find_window, known, known_names,
                              restore, VAGUE_WHO)

MAX_ITEMS = 20
SOON = 3  # 「快到期」的天數，和網站預設相同
PAGES = {"3": "首頁", "4": "我的冰箱", "5": "食材登記", "7": "我的廚具", "8": "智慧料理推薦", "12": "採買清單",
         "13": "賣場比價", "15": "健康專區", "16": "一週食譜規劃", "18": "效期通知中心", "19": "家庭成員管理",
         "20": "個人資料設定", "21": "料理日記"}
CAN_ASK = ("我可以回答這些問題，例如：\n・冰箱有什麼？我有雞蛋嗎？\n・有哪些快過期的食材？\n・還有什麼沒買？\n・這週三吃什麼？\n"
           "・高麗菜的熱量？\n・雞蛋哪裡便宜？\n・家人有誰過敏？\n・上次煮了什麼？\n・怎麼新增食材？\n也可以說想吃什麼，我會幫你找食譜。")
STORAGE = {"refrigerated": "冷藏", "frozen": "冷凍", "room_temperature": "常溫"}
DO_NOT_EAT = "過期的食材請不要食用"


def read_only(session):
    """從這裡開始，資料庫會拒絕這個交易的任何寫入。"""
    session.execute(sql("SET TRANSACTION READ ONLY"))


def link(page, label=None):
    return {"label": label or "打開" + PAGES.get(page.split("/")[0], "相關頁面"), "page": page}


def reply(tool, text, items=(), links=(), handoff=None):
    items = list(items)
    if len(items) > MAX_ITEMS:
        text += f"\n共 {len(items)} 筆，這裡只列出前 {MAX_ITEMS} 筆。"
    return {"tool": tool, "text": text, "items": items[:MAX_ITEMS], "links": list(links), "handoff": handoff}


def join(replies):
    """一句問兩件事：兩段答案接在一起，工具用第一段的；項目合計最多 20 筆，兩段都留得到。"""
    first, *rest = replies
    if not rest:
        return first
    second = rest[0]
    keep = max(MAX_ITEMS // 2, MAX_ITEMS - len(second["items"]))
    items = (first["items"][:keep] + second["items"])[:MAX_ITEMS]
    text = first["text"] + "\n\n" + second["text"]
    if len(items) < len(first["items"]) + len(second["items"]):
        text += f"\n兩個問題合計只列出 {MAX_ITEMS} 筆，完整內容請打開頁面看。"
    links = first["links"] + [x for x in second["links"] if x not in first["links"]]
    return {**first, "text": text, "items": items, "links": links}


GREET = {"hello": "你好！可以問我冰箱、採買、食譜，或網站怎麼用。", "thanks": "不客氣！還想知道什麼可以繼續問。", "bye": "再見！",
         "okay": "好的，還想知道什麼可以繼續問。"}


def day_label(day):
    return f"{day.month}/{day.day}（{'一二三四五六日'[day.weekday()]}）"


FIXABLE = ("inventory", "expiring", "shopping", "kitchenware", "nutrition", "prices")  # 家人與過敏只認原文


def answer(session, owner_id, route: Route, message, today, entries):
    if route.guessed:
        route = check_guess(session, route)
    elif route.tool in FIXABLE and route.subjects:
        route = fix_typos(session, owner_id, route, today)
    out = _answer(session, owner_id, route, message, today, entries)
    if route.guessed and route.subjects and route.tool != "household":  # 從錯字還原的名稱：先說出來，猜錯使用者看得到
        out["text"] = f"你是說「{'、'.join(route.subjects)}」嗎？\n" + out["text"]
    return out


def library_names(session):
    """食譜庫出現過的食材名稱：字表沒收、但真的有的東西（蠔油）不能當成錯字。"""
    return {food.norm(i.get("name") or "") for r in recipes.catalog_rows(session) for i in r.get("ingredients") or ()}


def check_guess(session, route):
    """AI 說是錯字（蠔油→奶油）：使用者打的字其實是食譜庫裡的食材，就照原字查，不改。"""
    library = library_names(session)
    if any(food.norm(t) in library for t in route.guessed):
        return replace(route, subjects=route.guessed, guessed=())
    return route


def fix_typos(session, owner_id, route, today):
    """規則選對了工具、名稱卻是錯字（高力菜）：用和 AI 路徑同一套檢查在本機還原。只在三個字以上、全部認得的名稱裡只差一字的剛好一個才改；
    冰箱或勾過的廚具不拿來決勝（店鍋不能因為勾了炒鍋就變成炒鍋），寧可少改。使用者自己登記成那個名字的，照登記的查。"""
    # 兩個字的只靠一個相同的字太弱（蠔油只和字表裡的「奶油」差一字），交給 AI 路徑；三個字以上才在本機改
    odd = [s for s in route.subjects if len(s) >= 3 and not known(s)]
    if not odd:
        return route
    if route.tool == "kitchenware":
        mine = household.owned_tool_names(session, owner_id)
    else:
        mine = [b.name for b in inventory.remaining_batches(session, owner_id, today=today)]
    registered = {food.norm(n) for n in mine} | library_names(session)  # 自己登記的、食譜庫有的都照原字查
    words = (*food.KITCHENWARE, *known_names())
    fixed = {s: name for s in odd if food.norm(s) not in registered and (name := restore(s, words))}
    if not fixed:
        return route
    return replace(route, subjects=tuple(fixed.get(s, s) for s in route.subjects), guessed=tuple(fixed))


def _answer(session, owner_id, route: Route, message, today, entries):
    if route.about in GREET:
        if route.about == "okay" and route.day_text == "recipes":
            return reply("help", "好的。想換菜或加條件可以直接說，例如「換一批」「不要辣」。")
        return reply("help", GREET[route.about])
    if route.about == "others":
        return reply("unknown", "我只能查你自己帳號的資料，看不到其他人的。")
    if route.about == "reminder":
        return reply("notifications", "我不能代為設定提醒，網站也沒有自訂提醒的功能。\n"
                     "食材快到期或過期時，會自動顯示在「效期通知中心」，要打開網站才看得到。", links=[link("18")])
    if route.change:
        page = route.page
        return reply(route.tool, f"我目前只能查詢，不能代為新增、修改或刪除資料。請到「{PAGES[page]}」操作。", links=[link(page)])
    handler = HANDLERS.get(route.tool)
    if handler:
        return handler(session, owner_id, route, message, today)
    if route.about == "self":
        entry = next((e for e in entries if e.id == "assistant"), None)
        return reply("help", "我只能查詢和帶路，不會更動你的資料。" + CAN_ASK, links=[link(entry.page)] if entry and entry.page else [])
    if route.tool == "help":
        return help_answer(route, message, entries)
    if route.tool == "recipes":
        return reply("recipes", "我來幫你找食譜。", links=[link("8")], handoff="recipes")
    return reply("unknown", "我不太確定你想問什麼。" + CAN_ASK)


def help_answer(route, message, entries):
    entry = next((e for e in entries if e.id == route.help_id), None) or best_help(clean(message), entries)[1]
    if entry:
        steps = "\n".join(f"{n}. {s}" for n, s in enumerate(entry.steps, 1))
        return reply("help", f"{entry.title}：\n{steps}", links=[link(entry.page)] if entry.page else [])
    if route.page:
        return reply("help", f"這題還沒有詳細說明，可以到「{PAGES[route.page]}」看看。", links=[link(route.page)])
    return reply("help", "找不到這題的說明。" + CAN_ASK)


# --- 冰箱 ---


def expiry_text(batch, today):
    if batch.expiry_date is None:
        return "沒有填有效日期"
    left = (batch.expiry_date - today).days
    said = f"已過期 {-left} 天" if left < 0 else "今天到期" if left == 0 else f"還有 {left} 天到期"
    return said + ("（估算）" if batch.expiry_source == "estimated" else "")


def stock_item(batch, today):
    where = STORAGE.get(batch.storage)
    return {"title": batch.name, "detail": (where + "・" if where else "") + expiry_text(batch, today),
            "page": f"6/{batch.id}"}


def expired(batch, today):
    return batch.expiry_date is not None and batch.expiry_date < today


def finder(term):
    """回傳判斷「名稱是不是 term」的函式；term 可以是大類（海鮮、青菜）或肉的種類（雞肉）。"""
    wanted = food.FOOD_CLASSES.get(term)
    if wanted:
        names = {food.canonical(n) for n in wanted}
        return lambda name: food.canonical(name) in names
    words = [term, term[0]] if term in ("雞肉", "豬肉", "牛肉", "羊肉") else [term]
    return lambda name: food.same_food(name, term) or any(food.mentions(name, w) for w in words)


def stock(session, owner_id, route, message, today):
    batches = inventory.remaining_batches(session, owner_id, today=today)
    if route.subjects:
        return named_stock(session, route, batches, message, today)
    if route.tool == "expiring":
        old = [b for b in batches if expired(b, today)]
        window = find_window(route.day_text, today)
        if window:
            start, end = window
            found = [b for b in batches if b.expiry_date and start <= b.expiry_date <= end]
            when = day_label(start) + (f"到 {day_label(end)}" if end != start else "")
            said = f"{when}到期的食材有 {len(found)} 項。" if found else f"沒有 {when}到期的食材。"
            other = [b for b in old if b not in found]
            if other:
                said += f"另外提醒：有 {len(other)} 項已經過期，{DO_NOT_EAT}。"
            return reply("expiring", said, [stock_item(b, today) for b in found], [link("4")])
        advice = "\n" + what_to_do("快到期的食材") if route.about != "expired" and any(w in message for w in WHAT_TO_DO) else ""
        if route.about == "expired":
            said = f"有 {len(old)} 項已經過期，{DO_NOT_EAT}。" if old else "沒有已經過期的食材。"
            if not old and CAN_EAT_WORDS.search(message):
                said += DO_NOT_EAT + "。"
            blank = sum(b.expiry_date is None for b in batches)
            if blank:
                said += f"還有 {blank} 項沒有填有效日期，無法判斷。"
            return reply("expiring", said + advice, [stock_item(b, today) for b in old], [link("4")])
        soon = [b for b in batches if b.expiry_date and 0 <= (b.expiry_date - today).days <= SOON]
        said = f"{SOON} 天內到期的食材有 {len(soon)} 項。" if soon else f"沒有 {SOON} 天內到期的食材。"
        if old:
            said += f"另外有 {len(old)} 項已經過期，{DO_NOT_EAT}。"
        unknown = sum(b.expiry_date is None for b in batches)
        if unknown:
            said += f"還有 {unknown} 項沒有填有效日期，無法判斷。"
        return reply("expiring", said + advice, [stock_item(b, today) for b in soon + old], [link("4/expiring", "打開即將到期食材")])
    kept = next((k for k, label in STORAGE.items() if label in message), None)  # 只問冷凍、冷藏或常溫
    if kept:
        batches = [b for b in batches if b.storage == kept]
        if not batches:
            return reply("inventory", f"沒有登記為{STORAGE[kept]}的食材。", links=[link("4")])
    if not batches:
        return reply("inventory", "冰箱目前沒有登記任何食材。", links=[link("5"), link("4")])
    old = sum(expired(b, today) for b in batches)
    said = f"你的冰箱目前登記了 {len(batches)} 項{STORAGE[kept] if kept else ''}食材，快到期的排在前面。" + (f"其中 {old} 項已經過期，{DO_NOT_EAT}。" if old else "")
    ordered = [b for b in batches if not expired(b, today)] + [b for b in batches if expired(b, today)]
    return reply("inventory", said, [stock_item(b, today) for b in ordered], [link("4")])


CAN_EAT_WORDS = re.compile(r"(?:能|可以)[吃喝]")
WHAT_TO_DO = ("怎麼辦", "怎麼處理", "如何處理")


def what_to_do(food_name):
    return f"還沒過期的可以盡早用掉，想找食譜可以說「{food_name}可以做什麼」；{DO_NOT_EAT}。"


def named_stock(session, route, batches, message, today):
    categories = food.category_names(session, {c for b in batches for c in b.category_ids})
    lines, items = [], {}
    for term in route.subjects:
        match = finder(term)
        found = [b for b in batches if match(b.name) or term in (categories.get(c) for c in b.category_ids)]
        good = [b for b in found if not expired(b, today)]
        old = [b for b in found if expired(b, today)]
        if good:
            first = good[0]  # 已依到期日排序
            shown = first.name if food.same_food(first.name, term) else f"{term}（{first.name}）"
            line = f"冰箱有登記{shown}，{expiry_text(first, today)}。"
            if len(good) > 1:
                line = f"冰箱有登記 {len(good)} 筆{term}，最快到期的是{first.name}，{expiry_text(first, today)}。"
            if old:
                line += f"另有 {len(old)} 筆已過期，{DO_NOT_EAT}。"
        elif old:
            line = f"登記的{term}都已經過期（{expiry_text(old[-1], today)}），{DO_NOT_EAT}。"
        else:
            line = f"冰箱沒有登記「{term}」。"
            if term in food.FOOD_CLASSES or term in CATEGORIES:
                line = f"冰箱裡找不到「{term}」類的食材。這是看名稱和登記的分類判斷的，可能有漏，可以到「我的冰箱」確認。"
        lines.append(line)
        items.update({b.id: stock_item(b, today) for b in good + old})
    asked = clean(message)
    if CAN_EAT_WORDS.search(asked):
        if "過期" in asked and DO_NOT_EAT not in "".join(lines):
            lines.append(DO_NOT_EAT + "。")
        if items:
            lines.append("日期只是參考，能不能吃請再看包裝和食材的實際狀況。")
    if any(w in asked for w in WHAT_TO_DO):
        lines.append(what_to_do(route.subjects[0]))
    if any(w in asked for w in ("幾顆", "幾個", "幾盒", "幾包", "幾瓶", "多少")) and items:
        lines.append("網站沒有記錄庫存數量。")
    return reply(route.tool, "\n".join(lines), items.values(), [link("4")])


# --- 採買、通知、廚具、家人 ---


def number(value):
    return f"{value:.10g}"


def shopping_answer(session, owner_id, route, message, today):
    everything = shopping.shopping_list(session, owner_id)
    rows = [r for r in everything if not r["checked"]]
    if route.subjects:
        lines, shown = [], {}
        for term in route.subjects:
            match = finder(term)
            found = [r for r in rows if match(r["name"])]
            if found:
                lines.append(f"待買清單有「{term}」，還沒標記買了。")
            else:
                done = any(match(r["name"]) for r in everything if r["checked"])
                home = any(match(b.name) for b in inventory.remaining_batches(session, owner_id, today=today))
                lines.append((f"「{term}」已經標記買了。" if done else f"待買清單沒有「{term}」。")
                             + (f"冰箱有登記{term}。" if home else f"冰箱也沒有登記{term}。" if not done else ""))
            shown.update({r["id"]: r for r in found})
        text, rows = "\n".join(lines), list(shown.values())
    else:
        text = f"還有 {len(rows)} 項沒買。" if rows else "採買清單沒有待買的東西。"
    items = [{"title": r["name"], "detail": f"{number(r['quantity'])} {r['unit']}", "page": "12"} for r in rows]
    return reply("shopping", text, items, [link("12")])


def notice_answer(session, owner_id, route, message, today):
    rows = [n for n in notifications.current(session, owner_id, today, SOON) if not n["read"]]
    text = f"有 {len(rows)} 則未讀的效期通知（{SOON} 天內到期或已過期）。" if rows else f"沒有未讀的效期通知（{SOON} 天內到期或已過期）。"
    items = [{"title": n["message"], "detail": "未讀", "page": f"6/{n['ingredient_id']}"} for n in rows]
    return reply("notifications", text, items, [link("18")])


def kitchen_answer(session, owner_id, route, message, today):
    owned = sorted(household.owned_tool_names(session, owner_id))
    if route.subjects:
        lines = []
        for term in route.subjects:
            has = any(food.norm(term) == food.norm(n) for n in owned)
            lines.append(f"有，你的廚具已勾選「{term}」。" if has else f"你的廚具沒有勾選「{term}」。")
        return reply("kitchenware", "\n".join(lines), links=[link("7")])
    text = f"你勾選了 {len(owned)} 種廚具。" if owned else "你還沒有勾選任何廚具。"
    return reply("kitchenware", text, [{"title": n, "detail": "已擁有", "page": "7"} for n in owned], [link("7")])


KINDS = (("allergens", "過敏", "allergen"), ("avoid_foods", "忌口", "avoid"), ("dislikes", "不喜歡", "dislike"))
NOT_SAFE = "這裡只列出登記過的資料，沒有登記不代表可以安心吃。"


def member_item(member):
    parts = [f"{label}：{'、'.join(member[key])}" for key, label, _ in KINDS if member[key]]
    return {"title": member["name"], "detail": "；".join(parts) or "沒有登記飲食限制", "page": "19"}


def blocks(member, term):
    """這位成員登記的哪些限制和 term 有關，例如問「蝦」時的「過敏：甲殼類」；比對方式和食譜篩選相同。"""
    term = {"牛": "牛肉", "豬": "豬肉", "雞": "雞肉", "羊": "羊肉"}.get(term, term)  # 「不吃牛」指牛肉，不是牛奶
    return [f"{label}：{name}" for key, label, kind in KINDS for name in member[key]
            if recipes.conflict([term], [{"kind": kind, "name": name}])]


def is_called(name, who, message):
    """登記的名字是不是使用者說的那個人；只在查資料時比對，名字不會送給 AI。"""
    if who:
        said, name = who.replace("姐", "姊"), name.replace("姐", "姊")
        return name in said or (said in name if len(said) > 1 else name == said * 2 or name == said)
    return name in message


def family_answer(session, owner_id, route, message, today):
    members = household.members_with_restrictions(session, owner_id)
    if route.about == "servings":
        text = f"預設的用餐人數是 {household.servings(session, owner_id)} 人；另外登記了 {len(members)} 位家庭成員。"
        return reply("household", text, links=[link("19")])
    if not members:
        return reply("household", "目前沒有登記家庭成員，所以也沒有過敏或忌口資料。", links=[link("19")])
    if route.who == VAGUE_WHO:  # 「那她可以吃那個嗎」：不猜是哪一位，請使用者說名字
        names = "、".join(m["name"] for m in members)
        return reply("household", f"不確定你問的是哪一位家人，請說出登記的名字。登記的成員有：{names}。\n{NOT_SAFE}", links=[link("19")])
    named, unsure = [m for m in members if is_called(m["name"], route.who, message)], ""
    if route.who in PRONOUN:  # 「她」是前面最近提到的登記家人；沒提過就全部列出來
        named = next((found for said in reversed(route.before) if (found := [m for m in members if is_called(m["name"], "", said)])), [])
        unsure = "" if named else f"不確定「{route.who}」是哪一位，所以列出所有登記的家人。\n"
    elif route.who and not named:
        names = "、".join(m["name"] for m in members)
        return reply("household", f"家庭成員裡找不到「{route.who}」，所以沒有資料可以查。登記的成員有：{names}。\n{NOT_SAFE}", links=[link("19")])
    if route.subjects:
        lines, first = [], []
        for term in route.subjects:
            found = [(m, blocks(m, term)) for m in named or members]
            found = [(m, why) for m, why in found if why]
            said = "、".join(f"{m['name']}（{'、'.join(why)}）" for m, why in found)
            nobody = "、".join(m["name"] for m in named) + "沒有登記" if named else "沒有人登記"
            lines.append(f"登記的限制和「{term}」有關的有：{said}。" if found else f"{nobody}和「{term}」有關的限制。")
            first += [m for m, _ in found if m not in first]
        shown = first + [m for m in named if m not in first]  # 沒問到、也無關的人不列
        return reply("household", unsure + "\n".join([*lines, NOT_SAFE]), map(member_item, shown), [link("19")])
    allergic = [m for m in members if m["allergens"]]
    about_allergy = "過敏" in message
    if named:
        text = f"這是{'、'.join(m['name'] for m in named)}登記的飲食限制。"
    elif about_allergy:
        text = (f"{len(members)} 位家庭成員中，有 {len(allergic)} 位登記了過敏。" if allergic
                else f"{len(members)} 位家庭成員都沒有登記過敏。")
    else:
        text = f"登記了 {len(members)} 位家庭成員。"
    shown = named or (allergic if about_allergy and allergic else members)
    return reply("household", unsure + text + "\n" + NOT_SAFE, map(member_item, shown), [link("19")])


# --- 週計畫、煮過的菜 ---


def plan_answer(session, owner_id, route, message, today):
    said = route.day_text or clean(message)
    day = find_day(said, today) if route.about != "budget" else None
    if day:
        plan = meal_planning.plan_covering(session, owner_id, day)
        meal = next((d for d in plan["days"] if d["date"] == day), None) if plan else None
        if meal is None:
            return reply("meal_plan", f"{day_label(day)}沒有排晚餐。想要推薦的話，可以說「推薦晚餐」。", links=[link("16")])
        page = f"16/{plan['id']}"
        return reply("meal_plan", f"{day_label(day)}的晚餐排了「{meal['title']}」。",
                     [{"title": meal["title"], "detail": day_label(day), "page": page}], [link(page)])
    next_week = any(w in said for w in ("下週", "下周", "下星期", "下禮拜", "下個"))
    monday = today - timedelta(days=today.weekday()) + timedelta(days=7 * next_week)
    plan = meal_planning.plan_covering(session, owner_id, monday)
    week = "下週" if next_week else "這週"
    if plan is None:
        return reply("meal_plan", f"{week}還沒有儲存晚餐計畫" + ("，所以沒有預算或花費可以看。" if route.about == "budget" else "。"), links=[link("16")])
    page = f"16/{plan['id']}"
    if route.about == "budget":
        return reply("meal_plan", f"{week}的晚餐計畫預估 {number(plan['estimated_total'])} 元，預算是 {number(plan['budget'])} 元。\n"
                     "這是存計畫時依網站報價算的，可能含示範價，不是實際花費。", links=[link(page)])
    items = [{"title": d["title"], "detail": day_label(d["date"]), "page": page} for d in plan["days"]]
    return reply("meal_plan", f"{week}的晚餐計畫：", items, [link(page)])


def history_answer(session, owner_id, route, message, today):
    total, rows = recipes.cooking_log(session, owner_id, MAX_ITEMS)
    if not rows:
        return reply("recipe_history", "還沒有完成料理的紀錄。", links=[link("21")])
    cooked = [(i, title, at.astimezone(TW).date()) for i, title, at in rows]
    text = f"最近一次是 {day_label(cooked[0][2])}煮的「{cooked[0][1]}」。"
    if total > len(rows):
        text += f"\n共 {total} 筆，這裡只列出最近 {len(rows)} 筆。"
    items = [{"title": title, "detail": day_label(day) + "完成", "page": f"10/{i}"} for i, title, day in cooked]
    return reply("recipe_history", text, items, [link("21")])


# --- 營養、價格 ---

NEAR = 5  # 每樣食材最多列幾筆相近的資料


def nutrition_page(term):
    return "15/" + quote(term, safe="")


def measure(value, key):
    return f"{number(round(value, 1))} {NUTRIENT[key][1]}"


def nutrition_title(row, term):
    """名稱裡看不出是什麼時補上俗名：去皮清肉(土雞)（俗名：去皮雞胸肉）。"""
    other = next((a for a in aliases(row) for n in equal_names(term) if n in a and n not in row["name"]), None)
    return f"{row['name']}（俗名：{other}）" if other else row["name"]


def amount(told, rows, key):
    """一種營養素的一句話；同一食材有好幾筆時說明筆數、範圍和舉例。沒有數值就說沒有，不當成 0。"""
    label = NUTRIENT[key][0]
    have = [r for r in rows if r["nutrients"][key] is not None]
    if not have:
        return f"{told}沒有{label}這項資料。"
    values = [r["nutrients"][key] for r in have]
    if len(rows) == 1:
        return f"{told}每 100 克{label}約 {measure(values[0], key)}。"
    low, high = (number(round(v, 1)) for v in (min(values), max(values)))
    some = f"，其中 {len(have)} 筆有{label}的數字" if len(have) < len(rows) else ""
    span = f"{low}～{high}" if low != high else low
    return (f"{told}每 100 克{label}：{span} {NUTRIENT[key][1]}（有 {len(rows)} 筆資料{some}，品種或取樣不同）。"
            f"以「{have[0]['name']}」為例是 {measure(have[0]['nutrients'][key], key)}。")


def nutrition_answer(session, owner_id, route, message, today):
    if not nutrition.imported(session):
        return reply("nutrition", "網站還沒有匯入營養資料，所以查不到。", links=[link("15")])
    note = "資料是每 100 克的含量，僅供參考，不是醫療或飲食建議；有疾病或特殊需求請問醫師或營養師。"
    if not route.subjects:
        return reply("nutrition", "請告訴我想查哪一種食材，例如「高麗菜的熱量」。\n" + note, links=[link("15")])
    asked = asked_nutrients(route.day_text or clean(message))
    lines, items = [], []
    portion, more = PORTION.search(clean(message)), False
    for term in route.subjects:
        same, near, used = choose(nutrition.search(session, equal_names(term)), term)
        shown = same or near
        if same:
            told = term if term in used else f"{term}（用「{'、'.join(used)}」的資料）"
            lines += [amount(told, same, key) for key in asked]
        elif near:
            lines.append(f"沒有名稱完全是「{term}」的資料，相近的有 {len(near)} 筆，請看清楚品項。")
            if term in MEATS:
                lines.append("不同部位的數字差很多，請說部位，例如「雞胸」「牛腱」。")
            elif close(near[0], equal_names(term)):
                lines += [amount(f"相近的「{nutrition_title(near[0], term)}」", near[:1], key) for key in asked]
        elif len(term) == 1:
            lines.append(f"「{term}」範圍太大，請說完整的名稱，例如「鮭魚」「糙米」。")
        else:
            lines.append(f"查不到「{term}」的營養資料。")
        more = more or len(shown) > NEAR
        for r in shown[:NEAR]:
            has = r["nutrients"]
            keys = [k for k in (*asked, *(k for k in NUTRIENT if k not in asked)) if k in asked or has[k] is not None]
            items.append({"title": r["name"] if same else nutrition_title(r, term), "page": nutrition_page(r["name"]),
                          "detail": "、".join(f"{NUTRIENT[k][0]} {measure(has[k], k)}" if has[k] is not None else f"沒有{NUTRIENT[k][0]}的資料"
                                             for k in keys)})
    if re.search(r"[高低多少](?:嗎|不)|很[高低多少]|太[高低多少]", clean(message)):
        lines.append("這裡只提供數字，不判斷高低。")
    if more:
        lines.append(f"每種食材下面最多列 {NEAR} 筆，其他請到「{PAGES['15']}」查。")
    if portion and items:
        lines.append(f"這是每 100 克的數字，不是「{portion[0]}」的；每份重量不同，要依實際重量換算。")
    return reply("nutrition", "\n".join([*lines, note]), items, [link("15")])


def price_answer(session, owner_id, route, message, today):
    if route.about == "source":
        return price_source(session)
    if not route.subjects:
        return reply("prices", "請告訴我想查哪一種食材，例如「雞蛋哪裡便宜」。", links=[link("13")])
    lines, items = [], []
    for term in route.subjects:
        offers = {}
        for name in food.group(term) | {term}:
            for o in pricing.get_offers(session, name):
                if o["availability"] != "out_of_stock" and o["currency"] == "TWD":
                    offers[tuple(map(str, o.values()))] = o
        offers = [o for o in offers.values() if food.mentions(o["product_name"], term) or food.same_food(o["product_name"], term)]
        offers = [o for o in offers if food.same_food(o["product_name"], term)] or offers
        real = [o for o in offers if o["source_type"] == "verified"]
        offers = real or offers  # 有來源的報價和示範價不混在一起比
        if not offers:
            lines.append(f"網站目前沒有「{term}」的報價。")
            continue
        offers.sort(key=lambda o: (o["unit"], o["price"] / o["package_quantity"], o["store"]))
        kind = "依有來源的報價" if real else "依示範價（不是真實售價）"
        cheapest = []
        units = dict.fromkeys(o["unit"] for o in offers)  # 單位不同（份、克）不能直接比，各自說最低的
        for unit in units:
            same = [o for o in offers if o["unit"] == unit]
            best = same[0]["price"] / same[0]["package_quantity"]
            stores = dict.fromkeys(o["store"] for o in same if abs(o["price"] / o["package_quantity"] - best) < 1e-9)
            cheapest.append((f"以「{unit}」計價的" if len(units) > 1 else "") + f"最低的是{'、'.join(stores)}")
        lines.append(f"{kind}，{term}換算單價{'；'.join(cheapest)}。")
        items += [price_item(o) for o in offers]
    if any("有來源" in x for x in lines):
        lines.append("價格是當時的紀錄，實際售價以賣場為準。")
    return reply("prices", "\n".join(lines), items, [link("13")])


def price_source(session):
    offers = pricing.get_offers(session)
    real = [o for o in offers if o["source_type"] == "verified"]
    demo = len(offers) - len(real)
    lines = [f"有 {demo} 筆是示範價，只供展示，不是真實售價。"] if demo else []
    if real:
        seen = max((o["observed_at"][:10] for o in real if o["observed_at"]), default="")
        lines.append(f"有 {len(real)} 筆是有來源的報價" + (f"，最近一次紀錄是 {seen}" if seen else "") + "，實際售價以賣場為準。")
    if not offers:
        lines.append("網站目前沒有報價資料。")
    lines.append("以上是網站存的報價；我查價格時會標示每筆是示範價還是有來源。")
    return reply("prices", "\n".join(lines), links=[link("13")])


def price_item(offer):
    size, unit = (100, f"100 {offer['unit']}") if offer["unit"] in ("克", "毫升", "g", "ml") else (1, offer["unit"])
    each = offer["price"] / offer["package_quantity"] * size
    source = "示範價"
    if offer["source_type"] == "verified":
        source = "有來源" + (f"，{offer['observed_at'][:10]} 紀錄" if offer["observed_at"] else "")
    return {"title": f"{offer['store']} {offer['product_name']}", "page": "13",
            "detail": f"{number(offer['price'])} 元／{number(offer['package_quantity'])} {offer['unit']}"
                      f"（每{unit}約 {number(round(each, 2))} 元）・{source}"}


HANDLERS = {"inventory": stock, "expiring": stock, "shopping": shopping_answer, "notifications": notice_answer,
            "kitchenware": kitchen_answer, "household": family_answer, "meal_plan": plan_answer,
            "recipe_history": history_answer, "nutrition": nutrition_answer, "prices": price_answer}
