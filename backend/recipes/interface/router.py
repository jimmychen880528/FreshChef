"""API-036～039：真實 LLM 推薦、會員食譜、交易式完成與料理日記。"""

from fastapi import APIRouter, Depends, Query
from collections import Counter
from ...kernel.envelope import ok
from ...kernel.errors import fail
from ...kernel.security import invalid
from ...identity.api import authorized
from ...kernel.deps import Member, Ident
from ...kernel.clock import today_tw
from ...household.api import restrictions_for  # noqa: F401  (also imported from here by older callers)
from .schemas import RecipeRequest, ChatRequest, CompleteRecipe, RecipeRatingInput
from ..domain.rules import completion_hash
from ..application.validation import catalog_recipes
from ...kernel.clock import Clock, get_clock
from ...integrations.llm.client import LLMClient, get_llm_client
from ..application.rerank import RULE_MODEL
from ..infrastructure.mealdb_source import RecipeSource, get_recipe_source, SOURCE
from ..infrastructure.web_recipes import WebSource, get_web_recipe_source, SOURCE as WEB_SOURCE
from ..infrastructure.library import save_web_recipes
from ..domain.taste import PreferenceReader, dish_key
from ..application.preferences import get_preference_reader
from ..application import ideas
from ..infrastructure.dish_finder import get_dish_finder, get_idea_llm
from ..domain.chat_settings import UNSET, UNSET_NOTE, asks_settings, settings, describe
from ..application.chat import (
    CHAT_PROMPT_VERSION,
    ACK,
    carry,
    parse,
    rule_wish,
    understood,
    matched,
    hit,
    repair,
    Wish,
    stock_only,
    without_stock_words,
    amounts,
    without_amounts,
    asked_stock,
    FILLER,
)
from ...food_knowledge.api import diets
from ..domain.taste import catalog_key
from ..infrastructure.rating_store import profile_for, rating_for, save_rating, key_for
from ..application.candidates import (
    SEEN,
    candidates_for,
    catalog_row,
    catalog_rows,
    details,
    held_back,
    main_blocked,
    owned_recipe,
    priority_ids,
    ranked_by,
    save_recipe,
    snapshot,
    unknown_words,
    unseen,
    use_external,
)
from ..infrastructure.repositories import SqlCatalogRepository, SqlRatingRepository, SqlRecipeRepository
from ..application.completion import complete_cooking
from ..application.recommend import (
    GATE_NOTE,
    SETTINGS_SAID,
    VAGUE_STYLES,
    general_external,
    request_data,
    run,
    search_words,
    unowned_tools,
)

router = APIRouter(prefix="/api/v1")


@router.post("/recipes/recommendations", operation_id="post_recipes_recommendations")
def recommend(
    body: RecipeRequest,
    claims: Member,
    llm: LLMClient | None = Depends(get_llm_client),
    clock: Clock = Depends(get_clock),
    source: RecipeSource | None = Depends(get_recipe_source),
    web: WebSource | None = Depends(get_web_recipe_source),
    reader: PreferenceReader = Depends(get_preference_reader),
):
    """今日推薦：程式先挑候選 → 不夠時 AI 上網找 → LLM（先 Gemini、再本機 Qwen）排順序 → 失敗時用程式分數排序。理由一律由程式產生。"""
    data = request_data(body)
    external = general_external(claims, data, clock, source, web, reader)
    items, _, _ = run(claims, data, llm, clock, external, reader=reader)
    save_web_recipes(external)  # 上網找到的存進食譜庫，下次可以直接推薦
    return ok(items)


@router.post("/recipes/chat", operation_id="post_recipes_chat")
def chat(
    body: ChatRequest,
    claims: Member,
    llm: LLMClient | None = Depends(get_llm_client),
    clock: Clock = Depends(get_clock),
    source: RecipeSource | None = Depends(get_recipe_source),
    web: WebSource | None = Depends(get_web_recipe_source),
    reader: PreferenceReader = Depends(get_preference_reader),
    finder: ideas.DishFinder | None = Depends(get_dish_finder),
    thinker: LLMClient | None = Depends(get_idea_llm),
):
    """對話推薦：描述想煮什麼 → AI（先 Gemini、再本機 Qwen）解析成關鍵字 → 先找食譜庫，不夠且沒有任何飲食限制時再依菜名找 TheMealDB，
    還是不夠就 AI 上網找（檢查通過才列出）。問「我現在勾了什麼」時由程式回答目前設定，不推薦食譜。
    回覆的文字一律由程式組成（Qwen 不回自由文字）；解析失敗時改用關鍵字比對或一般推薦，並在 note 說明。"""
    data = request_data(
        body, exclude={"message", "history", "diets"}
    )  # 描述只給 AI（先 Gemini、再本機 Qwen），不存進資料庫
    applied = amounts(body.message)  # 「4人份」「5道」：這次照說的改，回傳給前端更新表單
    data.update(applied)
    # 飲食限制（清真、吃素、過敏…）：由程式篩（catalog_recipes），不當成菜名關鍵字；
    # data["diets"] 不存進資料庫（store_rows）。
    limits, denied = diets.resolve(body.message, body.history, body.diets)
    data["diets"] = limits
    with authorized(claims) as (s, u, _):
        foods, tools, _, restrictions = snapshot(s, u.id, data, clock.today())
    now = settings(
        data,
        [f["name"] for f in foods if f["id"] in data.get("ingredient_ids", ())],
        [t["name"] for t in tools if t["id"] in (data.get("kitchenware_ids") or ())],
    )
    only = stock_only(body.message, body.history)
    if only:
        data["allow_missing"] = False  # 說了「用冰箱有的食材」：這次只給食材齊全的菜，即使畫面勾著「允許缺少食材」
    counted = []  # 這次的話說要用的庫存名稱：這次以它們為主（優先食材）
    external = []
    held_notes = []  # held_notes：「另有 N 道因為家人的忌口…」這類句子，主食材被擋時改用 main_blocked 的說法

    def reply(result, said, note):
        items, model, state = result
        blocked_main = None
        if said != SETTINGS_SAID and data.get("ingredient_ids"):
            prio = priority_ids(foods, data)
            n_main = sum(any(i["ingredient_id"] in prio for i in r["ingredients"]) for r in items)
            if n_main < data["count"]:
                with authorized(claims) as (s, u, _):
                    blocked_main = main_blocked(s, u.id, data, clock.today(), external)
        if blocked_main:
            names, gone, why = blocked_main
            for x in held_notes:
                note = note.replace("；" + x, "").replace(x, "")
            if n_main == 0:  # 用到主食材的菜一道都沒有：放在最前面說清楚，不再說「以你說的…為主」
                note = (
                    note.replace("；以下是一般推薦", "")
                    .replace("，以下是一般推薦", "")
                    .replace("以下是一般推薦", "")
                    .strip("；")
                )
                note = f"用到{names}的菜都因為{why}沒有列出，以下是其他推薦" + (f"；{note}" if note else "")
                counted.clear()
            else:
                note += f"；用到{names}的另有 {gone} 道因為{why}沒有列出"
        if counted:
            note = f"{note}；以你說的{'、'.join(counted)}為主" if note else f"以你說的{'、'.join(counted)}為主"
        if said != SETTINGS_SAID and not data["allow_missing"]:
            if not items:
                note = note.replace("以下是一般推薦", "食材齊全的菜一道也沒有")
            elif len(items) < data["count"]:
                note += "；只列食材齊全的菜"
        if limits and said == SETTINGS_SAID:
            note += f"對話裡說的飲食限制：{'、'.join(map(diets.label, diets.shown(limits)))}。"
        elif limits:
            if not items:
                note = note.replace("以下是一般推薦", "也沒有其他符合飲食限制的菜")
            note += f"；{diets.note(limits)}"
            if diets.SHARED in limits and items:
                n_veg = sum(diets.veg_label(limits) in r["reason"] for r in items)
                if n_veg in (0, len(items)):
                    note += "；這次沒有找到" + ("葷的菜" if n_veg else "吃素的人能吃的菜")
        return ok(
            {
                "recipes": items,
                "understood": said,
                "note": note,
                "ranked_by": ranked_by(model),
                "preferences": state,
                "applied": applied,
                "diets": limits,
            }
        )

    def general():
        # 已經依描述上網找過就不再找第二次，免得使用者等太久。
        avoid = wish.avoid if wish is not None else ()
        more = general_external(claims, data, clock, source, None if searched else web, reader, avoid)
        result = run(claims, data, llm if wish is not None else None, clock, more, reader=reader, avoid=avoid)
        save_web_recipes([*external, *more])
        return result

    def hits_for(rows, **change):
        with authorized(claims) as (s, u, _):
            return candidates_for(s, u.id, {**data, **change}, clock.today(), rows, wish, reader)[0]

    def ideas_for():
        """食譜庫沒有寫使用者的說法時，請 AI 想菜再找相近的；不適用、失敗或找不到就回 None，照原本的流程走。"""
        with authorized(claims) as (s, u, _):
            if not ideas.wanted(wish, message, lambda words: unknown_words(s, [], Wish(keywords_zh=words[:5]))):
                return None
        thought = ideas.think(thinker, message, history)  # 等 AI 時不佔用資料庫交易
        if thought is None:
            return None
        if not thought.food and not wish.avoid and not ideas.FOOD_TALK.search(message):
            return ([], RULE_MODEL, "off"), "我只能幫你找食譜。可以說說想吃什麼，例如「想喝點熱的」「冰箱有雞蛋和番茄」"
        rest = Wish(avoid=[*wish.avoid, *thought.avoid][:5], max_minutes=wish.max_minutes)
        with authorized(claims) as (s, u, _):
            # 先做完忌口、過敏、飲食限制等檢查，再從剩下的菜裡找相近的；看過的（換一批）不再列。
            rows = catalog_rows(s)
            allowed, _ = candidates_for(
                s, u.id, {**data, "count": len(rows)}, clock.today(), [], rest, reader, pad=False
            )
            safe = {dish_key(r["title"]) for r in allowed if r["group"][0] != SEEN}
            rows = [r for r in rows if dish_key(r["title"]) in safe]
            if thought.named:
                found = ideas.closest(wish.keywords_zh, rows, data["count"], finder)
            elif diets.SHARED in limits:  # 葷素各挑一半
                half = (data["count"] + 1) // 2
                kinds = {k: [r for r in rows if diets.eaters(r, limits) == k] for k in ("veg", "meat")}
                found = ideas.pick(thought, kinds["veg"], half, finder)
                found += ideas.pick(thought, kinds["meat"], data["count"] - len(found), finder)
                if len({diets.eaters(r, limits) for r in rows if r["title"] in {f.title for f in found}}) < 2:
                    return None  # 只想得到葷的或素的：照原本的流程，兩種都會有
            else:
                found = ideas.pick(thought, rows, data["count"], finder)
        if not found:
            return None
        by_dish = {dish_key(f.title): f.idea for f in found}
        result = run(
            claims,
            data,
            None,  # 菜已經依需求挑好，不用再請 AI 排序
            clock,
            [],
            rest,
            ideas.IDEAS_PROMPT_VERSION,
            lambda r: (
                ("；和你說的「" if thought.named else "；AI 想到「") + idea + ("」相近" if thought.named else "」")
                if (idea := by_dish[dish_key(r["title"])])
                else "；是你要的甜湯"
            ),
            reader,
            only=set(by_dish),
        )
        if not result[0]:
            return None
        thoughts = "、".join(dict.fromkeys(f.idea for f in found if f.idea) or thought.dishes)
        note = f"AI 依你說的情況，想到{thoughts}，從你的食譜庫找到 {len(result[0])} 道相近的菜"
        if thought.named:
            note = f"食譜庫沒有「{thoughts}」，找到名字相近的 {len(result[0])} 道"
        if len(result[0]) < data["count"]:
            note += f"，少於你選的 {data['count']} 道"
        if wish.max_minutes is not None and any(r.get("minutes") is None for r in result[0]):
            note += "；部分食譜未標示時間"
        return result, note

    def count_asked(wish):
        """這句話說要用的庫存（asked_stock）就是這次的優先食材，取代表單的勾選；沒說到任何庫存時沿用表單的勾選。
        全部庫存本來就算有，這裡只影響排序，不改表單（不回傳 ingredient_ids）。"""
        via = {}
        asked = asked_stock(diets.without_words(body.message), foods, wish.keywords_zh, wish.avoid, via)
        if not asked:
            return
        data["ingredient_ids"] = asked
        counted.extend(
            dict.fromkeys(
                f["name"] + (f"（代替{via[f['id']]}）" if f["id"] in via else "") for f in foods if f["id"] in asked
            )
        )

    external = []
    searched = False
    answer = ([], RULE_MODEL, "off")
    if asks_settings(body.message):
        return reply(answer, SETTINGS_SAID, describe(now))  # 不必等 AI

    if UNSET.search(body.message):
        return reply(answer, SETTINGS_SAID, UNSET_NOTE)

    def clean(t):
        if ACK.match(t.strip()):
            return ""
        t = without_stock_words(t)
        if t:
            t = without_amounts(t)
        rest = diets.without_words(t)
        return t if rest == t else rest.strip() if FILLER.sub("", rest) else ""

    message = clean(body.message)
    history = [h for h in map(clean, body.history) if h]
    # 這句只有道數、人數、飲食限制或「用冰箱有的」，沒說想吃什麼（「想喝熱湯」→「推薦 10 道，4 人份」）：
    # 延續上一句想吃的，只改這些設定；吃素時上一句是葷的就不延續。
    if not message and history and not (diets.meatless(limits) and diets.meaty(history[-1])):
        message = history.pop()
    wish = parse(llm, message, history, now) if message else Wish()
    if wish is not None:
        diets.from_model(
            wish.diets, "\n".join([*body.history, body.message]), limits, denied
        )  # 程式認不出的說法才靠 AI，只會變嚴
    if wish is not None and asks_settings(body.message, wish.intent):
        return reply(answer, SETTINGS_SAID, describe(now))
    if wish is not None and wish.intent == "settings":  # 不是在問設定，是模型判斷錯：照一般描述處理，不然會變成沒有條件
        wish = repair(wish.model_copy(update={"intent": "recipe"}), message, body.history)
    prefix = ""
    if (
        wish is None
    ):  # AI 沒設定或失敗：認得出食材就用關鍵字比對，否則一般推薦；都不再等 LLM，橫幅與 note 一致顯示「依規則」
        keyword = rule_wish(message)
        if keyword is not None:
            keyword = carry(keyword, message, history)
        elif (
            history
            and diets.without_words(body.message) != body.message
            and not (diets.meatless(limits) and diets.meaty(history[-1]))
        ):  # 「朋友對蝦過敏，他今天會來」：只多了飲食限制，照上一句想吃的找
            keyword = rule_wish(history[-1])
        if keyword is None:
            count_asked(Wish())
            return reply(general(), "、".join(map(diets.label, diets.shown(limits))), "AI 暫時無法使用，以下是一般推薦")
        wish, llm, prefix = keyword, None, "AI 暫時無法使用，改用關鍵字比對；"
    count_asked(wish)
    said = "、".join(
        filter(
            None,
            [
                *map(diets.label, diets.shown(limits)),
                understood(wish, "\n".join([*body.history, body.message])),
                "只用現有食材" * only,
                *([f"{applied['servings']} 人份"] if "servings" in applied else []),
                *([f"{applied['count']} 道"] if "count" in applied else []),
            ],
        )
    )
    if finder is not None and thinker is not None and llm is not None:
        if (answered := ideas_for()) is not None:
            return reply(answered[0], said, answered[1])
    blocked = False
    lead = set()
    lacking = 0
    tools_needed = []
    hits = hits_for([])
    if unseen(hits) < data["count"] and wish.keywords_en and source is not None:
        if use_external(restrictions):
            external = list(source.search_names(wish.keywords_en))  # 1A：任何限制都不查 TheMealDB
        else:
            blocked = True
    if external:
        hits = hits_for(external)
    # 道數不夠，或有菜但沒有一道符合全部條件：上網找。
    wants = [*wish.keywords_zh, *(w for w in wish.styles if w not in VAGUE_STYLES)]
    meets = lambda r: sum(hit(r, k) for k in wants)

    def top(rows):
        return max((meets(r) for r in rows if r["group"][0] != SEEN), default=0)

    best = top(hits)
    if hits and len(wants) > 1:  # 更符合的菜可能因為缺料排在候選名單以外：先在整個食譜庫找，有就不必上網
        wide = hits_for(external, count=len(hits) + 500)
        best = top(wide)
        if best:  # 先看符合幾項、再看庫存：「雞腿、烤的」要先列烤雞腿，不是食材齊全的咖哩雞
            lead = {dish_key(r["title"]) for r in wide if meets(r) == best}
    if wants and web is not None and (unseen(hits) < data["count"] or best < len(wants)):
        blocked = False  # 網路食譜是中文，忌口檢查得到，有飲食限制也能查
        none = [k for k in wants if not any(hit(r, k) for r in hits)]  # 食譜庫一道都沒有的條件
        found = web.search_dishes([*["素食"] * diets.meatless(limits), *search_words(wants, foods, data)][:3])
        searched = True
        if found:
            external += found
            hits = hits_for(external)
            lead = {dish_key(r["title"]) for r in found if meets(r) > best or any(hit(r, k) for k in none)} or lead
            if not any(r["source"] == WEB_SOURCE for r in hits) and not data["allow_missing"]:
                lacking = sum(
                    r["source"] == WEB_SOURCE
                    for r in hits_for(external, allow_missing=True, count=len(external) + 2000)
                )  # 不截斷：庫裡缺料的菜可能更多
            if not hits and not lacking:
                tools_needed = unowned_tools(claims, data, [r for r in found if meets(r)])
    # 不夠道數、或有關鍵字一道都沒出現時，才去查原因（要多比對一次食譜庫）。
    absent = not all(any(hit(r, k) for r in hits) for k in [*wish.keywords_zh, *wish.styles])
    held = None
    unknown = []
    if absent or unseen(hits) < data["count"]:
        with authorized(claims) as (s, u, _):
            held = held_back(s, u.id, data, clock.today(), external, wish)
            if absent and prefix:
                unknown = unknown_words(s, external, wish)
    why = f"家人的忌口或過敏（{'、'.join(held[1])}）" if held and held[1] else ""
    if not hits and why:
        held_notes.append(f"符合「{said}」的 {held[0]} 道都含有{why}，為了安全沒有列出")
        return reply(general(), said, f"{prefix}{held_notes[-1]}；以下是一般推薦")
    if not hits:
        miss = f"找不到符合「{said}」的食譜，以下是一般推薦" if said else "找不到符合的食譜，以下是一般推薦"
        if lacking:
            miss = f"上網找到 {lacking} 道，但都缺食材，勾選「允許推薦缺少的食材」就會列出；以下是一般推薦"
        elif tools_needed:
            miss = (
                f"上網找到「{said}」的食譜，但需要你沒有（或沒勾選）的廚具：{'、'.join(tools_needed)}；以下是一般推薦"
            )
        return reply(general(), said, prefix + (f"{GATE_NOTE}；{miss}" if blocked else miss))

    def extra(r):
        words = [] if r.get("source") == SOURCE else matched(r, wish)
        return "；符合：" + "、".join(words) if words else ""

    result = run(claims, data, llm, clock, external, wish, CHAT_PROMPT_VERSION, extra, reader, lead)
    items = result[0]
    kept = save_web_recipes(external)
    n_ext = sum(r["source"] == SOURCE for r in items)
    n_web = sum(r["source"] == WEB_SOURCE for r in items)
    more = [f"從外部食譜補 {n_ext} 道"] * bool(n_ext) + [f"由 AI 上網找到 {n_web} 道（已檢查忌口、廚具與菜系）"] * bool(
        n_web
    )
    note = "食譜庫不夠，另" + "、".join(more) if more else GATE_NOTE if blocked else f"從你的食譜庫找到 {len(items)} 道"
    if len(items) < data["count"]:
        note += f"；符合的只有 {len(items)} 道，少於你選的 {data['count']} 道"
    if lacking:
        note += f"；另外上網找到 {lacking} 道，但都缺食材"
    if kept:
        note += f"；已把上網找到的 {kept} 道存進食譜庫"
    if why and held[2]:
        held_notes.append(f"「{'、'.join(held[2])}」的菜因為{why}沒有列出")
    elif why and len(items) < data["count"]:
        held_notes.append(f"另有 {held[0]} 道因為{why}沒有列出")
    note += "".join("；" + x for x in held_notes)
    if unknown:
        note += f"；食譜庫沒有標示「{'、'.join(unknown)}」，這個條件沒有套用"
    if data.get("exclude_titles") and not unseen(hits):
        note += "；符合的都看過了，從頭再列一次"
    if wish.max_minutes is not None and any(r.get("minutes") is None for r in items):
        note += "；部分食譜未標示時間"
    return reply(result, said, prefix + note)


@router.get("/recipe-catalog", operation_id="get_recipe_catalog")
def catalog(
    claims: Member,
    cuisine: str | None = None,
    limit: int = Query(100, ge=1, le=1000),
    offset: int = Query(0, ge=0),
    q: str | None = Query(None, max_length=80),
):
    """讀取共用食譜並附上登入會員星等；支援分頁、菜名搜尋。"""
    with authorized(claims) as (s, u, _):
        if q and "\x00" in q:
            invalid("q 不合法")
        profile = profile_for(s, u.id)
        rows = SqlCatalogRepository(s).page(cuisine=cuisine, query=q, offset=offset, limit=limit)
        result = []
        for r in rows:
            key = catalog_key({"source": r.source, "external_id": r.external_id})
            result.append(
                {
                    "id": r.id,
                    "title": r.title,
                    "cuisine_tag": r.cuisine_tag,
                    "tags": r.tags,
                    "ingredients": r.ingredients,
                    "steps": r.steps,
                    "source_text": r.source_text,
                    "required_kitchenware": r.required_kitchenware,
                    "servings": r.servings,
                    "minutes": r.minutes,
                    "difficulty": r.difficulty,
                    "source": r.source,
                    "source_url": r.source_url,
                    "source_license": r.source_license,
                    "preference_key": key,
                    "rating": profile.stars.get(key),
                }
            )
        return ok(result)


@router.put("/recipe-catalog/{id}/rating", operation_id="put_recipe_catalog_rating")
def rate_catalog(id: Ident, body: RecipeRatingInput, claims: Member):
    with authorized(claims) as (s, u, _):
        r = SqlCatalogRepository(s).get(id)
        if r is None:
            fail(404, "NOT_FOUND", "食譜不存在")
        key = catalog_key({"source": r.source, "external_id": r.external_id})
        old = rating_for(s, u.id, key)
        if old:
            row = owned_recipe(s, u.id, old.recipe_id)
            return ok(save_rating(s, row, body.stars, []))
        # 評價是個人口味，不代表已煮過；不修改庫存，也不受目前庫存/忌口篩選限制。
        foods, tools, _, _ = snapshot(s, u.id, {}, today_tw())
        raw = catalog_row(r)
        data = {"servings": r.servings, "difficulty": "all", "exclude_dislikes": False, "allow_missing": True}
        candidates = catalog_recipes([raw], data, foods, tools, [], require_stock=False)
        if not candidates:
            invalid("食譜內容不完整，無法保存評價快照")
        saved = save_recipe(s, u.id, None, candidates[0])
        row = owned_recipe(s, u.id, saved["id"])
        return ok(save_rating(s, row, body.stars, saved["ingredients"]))


@router.get("/recipes/history", operation_id="get_recipes_history")
def history(claims: Member):
    with authorized(claims) as (s, u, _):
        # 評價料理按最新評價排序，每道一筆。已完成紀錄仍保留每次料理；
        # 與已評價的同一道菜重疊時，合併成一張日記卡並標示是否煮過。
        ratings = SqlRatingRepository(s).latest_first(u.id)
        completed = SqlRecipeRepository(s).cooked(u.id)
        cooked_counts = Counter(key_for(r) for r in completed)
        rated_keys = {r.preference_key for r in ratings}
        result = [
            {
                **details(s, owned_recipe(s, u.id, r.recipe_id)),
                "cooked": r.preference_key in cooked_counts,
                "cooked_count": cooked_counts[r.preference_key],
            }
            for r in ratings
        ]
        result.extend({**details(s, r), "cooked": True} for r in completed if key_for(r) not in rated_keys)
        return ok(result)


@router.put("/recipes/{id}/rating", operation_id="put_recipe_rating")
def rate_recipe(id: Ident, body: RecipeRatingInput, claims: Member):
    with authorized(claims) as (s, u, _):
        row = owned_recipe(s, u.id, id)
        return ok(save_rating(s, row, body.stars, details(s, row)["ingredients"]))


@router.get("/recipes/{id}", operation_id="get_recipes_id")
def detail(id: Ident, claims: Member):
    with authorized(claims) as (s, u, _):
        return ok(details(s, owned_recipe(s, u.id, id)))


@router.post("/recipes/{id}/complete", operation_id="post_recipes_id_complete")
def complete(id: Ident, body: CompleteRecipe, claims: Member):
    changes, h = completion_hash(body, id)
    with authorized(claims) as (s, u, _):
        return ok(complete_cooking(s, u.id, id, body.request_id, h, changes))
