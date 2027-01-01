"""Which recipes can be offered right now: stock, catalog rows, restrictions, taste, and the picks that survive."""

from contextlib import contextmanager
from contextvars import ContextVar
from ...kernel.errors import fail
from ...kernel.security import invalid
from ...inventory import api as inventory
from ...household import api as household
from ..domain.recipe import IngredientLine, Recommendation, SavedRecipe
from ..infrastructure.repositories import SqlCatalogRepository, SqlRecipeRepository
from ...household.api import restrictions_for  # noqa: F401  (also imported from here by older callers)
from ..domain.rules import (
    rank_recipes,
    missing_ingredients,
    usable_tools,
    kitchenware_note,
    rank_group,
    by_group,
    spread,
    TO_TASTE,
    catalog_note,
)
from ..application.validation import catalog_recipes
from ..application.rerank import rule_reason, RULE_MODEL
from ..infrastructure.web_recipes import fits, SOURCE as WEB_SOURCE, NOTE as WEB_NOTE
from ..domain.taste import dish_key
from ..application.chat import chooser, prefer, hit, Wish
from ..application.translate import FAILED_NOTE
from ...food_knowledge.api import canonical, diets
from ..infrastructure.rating_store import rating_for


def stock_pool(s, uid, today):
    """推薦可用的庫存批次（有剩、沒過期、有到期日），依到期日排序；勾選食材時只能從這裡選。"""
    return [
        {"id": r.id, "name": r.name, "expiry_date": r.expiry_date}
        for r in inventory.remaining_batches(s, uid, include_expired=False, today=today)
        if r.expiry_date is not None
    ]


def priority_foods(foods, data):
    """這次的主食材：批次 id → 哪一種食材（標準名）。勾選的（或對話裡說的）食材，同一種食材的其他批次也算
    （食譜會連到最早到期的那一批）。沒有勾選時是空的。"""
    ids = set(data.get("ingredient_ids") or ())
    keys = {canonical(f["name"]) for f in foods if f["id"] in ids}
    return {f["id"]: canonical(f["name"]) for f in foods if f["id"] in ids or canonical(f["name"]) in keys}


def priority_ids(foods, data):
    return set(priority_foods(foods, data))


def snapshot(s, uid, data, today):
    foods = stock_pool(s, uid, today)
    tools = household.active_tools(s)
    owned_tool_ids = household.owned_tool_ids(s, uid)
    for key, rows in (("ingredient_ids", foods), ("kitchenware_ids", tools)):
        if key in data and not set(data[key]) <= {r["id"] for r in rows}:
            invalid(key + " 包含不可使用項目")
    # 可用庫存全部都算有；ingredient_ids 只是「這次想優先用的」（priority_ids），不再限制只能用勾選的。
    return (foods, tools, owned_tool_ids, restrictions_for(s, uid, data.get("member_ids")))


def save_recipe(s, uid, rec_id, recipe):
    lines = [
        IngredientLine(i["name"], i["quantity"], i["unit"], i["available"], i.get("ingredient_id"))
        for i in recipe["ingredients"]
    ]
    saved = SqlRecipeRepository(s).add(
        SavedRecipe(
            uid,
            recipe["title"],
            recipe["servings"],
            recipe["difficulty"],
            lines,
            list(recipe["steps"]),
            list(recipe["tool_ids"]),
            image_url=recipe["image_url"],
            base_servings=recipe.get("base_servings"),
            minutes=recipe["minutes"],
            warnings=recipe["warnings"],
            preference_key=recipe.get("preference_key"),
            preference_features=recipe.get("preference_features"),
            recommendation_id=rec_id,
        )
    )
    # 與 GET /recipes/{id} 共用 details()，確保推薦與詳細回應欄位一致（含 missing_kitchenware）。
    return details(s, saved)


# 先由程式挑出的候選數量下限；再交給 LLM 從中選 count 道。要的道數多時，候選至少比道數多 5 道，AI 才有得選。
CANDIDATE_LIMIT = 12


def candidate_limit(count):
    return max(CANDIDATE_LIMIT, count + 5)


PAD_NOTE = "庫存能做的不夠多，補上這道湊滿道數"
SEEN = 2  # group 第一個值：False 一般、True 補足道數、SEEN 已經看過（換一批時排最後）
SEEN_NOTE = "沒看過的不夠了，這道剛才推薦過"


def unseen(rows):
    return sum(r["group"][0] != SEEN for r in rows)


SAVED_SOURCE = "web_library"  # 回應的 source：食譜庫裡的網路食譜（這次沒有上網）


def catalog_row(r):
    return {
        "title": r.title,
        "difficulty": r.difficulty,
        "minutes": r.minutes,
        "servings": r.servings,
        "ingredients": r.ingredients,
        "steps": r.steps,
        "required_kitchenware": r.required_kitchenware,
        "tags": r.tags,
        "catalog_source": r.source,
        "external_id": r.external_id,
        "cuisine_tag": r.cuisine_tag,
        "catalog_id": r.id,
        **(
            {"source": SAVED_SOURCE, "source_url": r.source_url, "note": WEB_NOTE}
            if r.source == WEB_SOURCE
            else {"note": catalog_note(r.source, r.source_license, r.tags)}
        ),
    }


_SHARED_CATALOG = ContextVar("shared_catalog", default=None)


@contextmanager
def one_catalog():
    """範圍內（一句對話）只讀一次食譜庫，之後的 catalog_rows 都用同一份。

    每次回傳新的 list，呼叫端照舊另外接上這次的 external，不會混進共用的那份。
    中途把網路食譜存進食譜庫後要呼叫 forget_catalog()，下一次才會重讀，結果和每次都讀一樣。"""
    token = _SHARED_CATALOG.set([])
    try:
        yield
    finally:
        _SHARED_CATALOG.reset(token)


def forget_catalog():
    box = _SHARED_CATALOG.get()
    if box is not None:
        box.clear()


def catalog_rows(s):
    """食譜庫的每道菜（catalog_row 的格式）。外層 list 每次都是新的，可以接上 external；
    但在 one_catalog() 範圍內，裡面每道菜的 dict（和 ingredients、steps 這些 list）是同一句對話共用的，不可就地修改，要改請複製一份。"""
    box = _SHARED_CATALOG.get()
    if box:
        return list(box[0])
    rows = [catalog_row(r) for r in SqlCatalogRepository(s).all()]
    if box is not None:
        box.append(rows)
    return list(rows)


def candidates_for(s, uid, data, today, external_rows, wish=None, reader=None, pad=True, lead=(), avoid=(), only=None):
    """程式篩候選：資料庫＋外部食譜 →（對話推薦時先依 wish 篩）→ 忌口／過敏／難度檢查 → 套用偏好（開關有開才做）
    → 依「偏好 → 食材 → 廚具 → 即期」排序，取前 candidate_limit 道。

    對話推薦：指名的菜不要求有庫存食材；同組內命中較多關鍵字與口味的排前面。
    一般推薦：用得到庫存的菜不到 count 道、又允許缺料時，補「沒有庫存食材」的菜（pad），排在最後並在理由註明（B-M4-2）。
    換一批（exclude_titles）：看過的菜排到最後，沒看過的不夠時才會再出現。
    lead：比其他候選更符合描述的菜（dish_key）；排在最前面，不然缺料時會被食材齊全、但不符合的菜擠掉。
    only：只從這些菜（dish_key）裡挑；忌口、過敏等檢查照樣全部要過。
    avoid：不要的字；或一個 Wish（對話改用一般推薦時：不要的字、時間上限、只找涼拌），只拿來篩，不影響排序。"""
    seen = {dish_key(t) for t in data.get("exclude_titles") or ()}
    foods, tools, owned_tool_ids, restrictions = snapshot(s, uid, data, today)
    usable = {t["name"] for t in tools if t["id"] in usable_tools(owned_tool_ids, data.get("kitchenware_ids"))}
    # 網路食譜一定要做得出來：需要的廚具都在可用廚具裡（完全沒設定廚具時不篩）。
    rows = catalog_rows(s) + [r for r in external_rows if r.get("source") != WEB_SOURCE or fits(r, usable)]
    if data.get("only_tools") is not None:  # 對話說「只有電鍋」：需要的廚具都要在裡面（沒標廚具的菜照舊）
        rows = [r for r in rows if set(r.get("required_kitchenware") or ()) <= set(data["only_tools"])]
    if only is not None:
        rows = [r for r in rows if dish_key(r["title"]) in only]
    if wish is not None:
        rows = chooser(wish)(rows)
    if avoid:
        # 找不到想吃的、改用一般推薦時，「不要牛肉」仍然有效；avoid 是 Wish 時，時間上限與只找涼拌也一樣有效
        rows = chooser(avoid if isinstance(avoid, Wish) else Wish.model_construct(avoid=list(avoid)))(rows)
    prefs = preferences_for(s, uid, data, reader)
    by = wish if wish is not None else avoid if isinstance(avoid, Wish) else None  # 有時間上限時，有標時間的排前面
    order = None if by is None else lambda r: prefer(r, by)
    if data.get("one_pot"):  # 「不想洗太多鍋子」：只用一樣廚具的菜排前面（同一組內）
        order = lambda r, then=order: (len(r.get("required_kitchenware") or ()) > 1, *(then(r) if then else ()))
    prio = priority_foods(foods, data)

    def pick(require_stock):
        valid = catalog_recipes(rows, data, foods, tools, restrictions, require_stock=require_stock)
        # 勾選（或對話裡說）的是這次的主食材：priority＝用到幾種主食材。
        # 用到的菜全部排在其他菜前面（finish 組別鍵第二個值），
        # 同一組裡用到越多種的越前面（組別鍵在四組之後）。
        if prio:
            valid = [
                {
                    **r,
                    "priority": len({prio[i["ingredient_id"]] for i in r["ingredients"] if i["ingredient_id"] in prio}),
                }
                for r in valid
            ]
        if prefs is not None:
            valid = [prefs.decorate(r) for r in valid if not prefs.hidden(r)]
        return finish(valid, {**data, "count": len(valid)}, foods, owned_tool_ids, today, order, prefs)

    out = pick(wish is None)
    if prio:
        # 用到主食材的菜不夠 count 道時，其他菜才補在最後，並在理由說明。
        n = sum(r["priority"] > 0 for r in out)
        if n < data["count"]:
            main = "、".join(dict.fromkeys(f["name"] for f in foods if f["id"] in set(data["ingredient_ids"])))
            note = f"用到{main}的只有 {n} 道，其餘為其他推薦" if n else f"沒有用到{main}的菜，這是其他推薦"
            out = [r if r["priority"] else {**r, "notes": [*r.get("notes", ()), note]} for r in out]
    if lead:
        out = by_group([{**r, "group": (False, dish_key(r["title"]) not in lead, *r["group"][1:])} for r in out])
    if (
        wish is None
        and pad
        and sum(dish_key(r["title"]) not in seen for r in out) < data["count"]
        and data["allow_missing"]
    ):
        have = {dish_key(r["title"]) for r in out}
        out += [
            {**r, "group": (True, *r["group"][1:]), "notes": [*r.get("notes", ()), PAD_NOTE]}
            for r in pick(False)
            if dish_key(r["title"]) not in have
        ]
    shared = diets.SHARED in (data.get("diets") or ())
    if shared and out and only is None:
        # 說了「其他人想吃雞肉」時，符合的可能全是葷的：另外補吃素的人能吃的（反過來也一樣）。
        rows = catalog_rows(s)
        if wish is not None and wish.avoid:
            rows = chooser(Wish.model_construct(avoid=list(wish.avoid)))(rows)  # 不重新檢查：程式加的不要（小孩 → 辣）可能超過 5 個
        lacking = {"veg", "meat"} - {r["eaters"] for r in out}
        have = {dish_key(r["title"]) for r in out}
        out += (
            [r for r in pick(False) if r["eaters"] in lacking and dish_key(r["title"]) not in have] if lacking else []
        )
    if seen:
        again = [r for r in out if dish_key(r["title"]) in seen]
        out = [r for r in out if dish_key(r["title"]) not in seen]
        out += [{**r, "group": (SEEN, *r["group"][1:]), "notes": [*r.get("notes", ()), SEEN_NOTE]} for r in again]
    if shared:
        out = both_kinds(out, data["count"], diets.veg_label(data["diets"]))
    return out[: candidate_limit(data["count"])], foods


def both_kinds(rows, count, veg_label):
    """有人吃素、其他人要吃葷：素的占一半（單數時多一道，因為大家都能吃），其餘是葷的；不夠時互相補。每道標示誰能吃。"""
    veg = [r for r in rows if r["eaters"] == "veg"][: (count + 1) // 2]
    meat = [r for r in rows if r["eaters"] == "meat"][: count - len(veg)]
    chosen = {id(r) for r in (*veg, *meat)}
    chosen |= {id(r) for r in [r for r in rows if id(r) not in chosen][: count - len(chosen)]}
    return [
        {**r, "notes": [veg_label if r["eaters"] == "veg" else "吃素的人不能吃", *r.get("notes", ())]}
        for r in rows
        if id(r) in chosen
    ]


def needed_restrictions(gone, lost, restrictions, titles):
    """擋掉 gone 這些菜「需要」的限制：每次挑能說明最多道還沒說明的那一個（同分取設定的先後），直到每道都說明了；照設定的先後回傳。
    例：不喜歡豆腐已經擋掉全部豆腐菜，就不再列出也擋到其中幾道的花生、牛肉。titles(rows,limits)＝只套用 limits 時留下的菜名。"""
    blocks = [(r, gone - titles(lost, [r])) for r in restrictions]
    left = set(gone)
    out = []
    while left:
        r, hit = max(blocks, key=lambda b: len(b[1] & left))
        if not hit & left:
            break  # 剩下的要多個限制一起才擋得掉（單一限制都擋不掉）：不再細分
        out.append(r)
        left -= hit
    return [r for r in restrictions if r in out]  # 照設定的先後列出


def held_back(s, uid, data, today, external_rows, wish):
    """符合描述、但因為忌口或過敏沒有列出的菜：(道數, 是哪幾項忌口, 完全被擋掉的關鍵字)；沒有就回 None。只用來說明原因，不回傳菜。"""
    foods, tools, _, restrictions = snapshot(s, uid, data, today)
    if not restrictions:
        return None
    rows = chooser(wish)(catalog_rows(s) + list(external_rows))

    def titles(rows, limits):
        return {r["title"] for r in catalog_recipes(rows, data, foods, tools, limits, require_stock=False)}

    allowed = titles(rows, restrictions)
    gone = titles(rows, []) - allowed
    if not gone:
        return None
    lost = [r for r in rows if r["title"] in gone]
    kept = [r for r in rows if r["title"] in allowed]
    names = [r["name"] for r in needed_restrictions(gone, lost, restrictions, titles)]
    words = [k for k in wish.keywords_zh if any(hit(r, k) for r in lost) and not any(hit(r, k) for r in kept)]
    return len(gone), list(dict.fromkeys(names)), words


RESTRICTION_WORDS = {"dislike": "不喜歡{}", "avoid": "忌口{}", "allergen": "對{}過敏"}


def main_blocked(s, uid, data, today, external_rows):
    """這次的主食材（對話說的或表單勾的）有菜、但被家人的忌口／過敏擋掉的：(主食材名稱, 被擋的道數, 原因)；沒有就回 None。
    原因只說「家人不喜歡豆腐」這類（不說是哪位家人），依擋掉這些菜的限制組成。只用來說明，不回傳菜。"""
    foods, tools, _, restrictions = snapshot(s, uid, data, today)
    prio = priority_foods(foods, data)
    if not prio or not restrictions:
        return None
    rows = catalog_rows(s) + list(external_rows)

    def titles(rows, limits):
        return {
            r["title"]
            for r in catalog_recipes(rows, data, foods, tools, limits, require_stock=False)
            if any(i["ingredient_id"] in prio for i in r["ingredients"])
        }

    gone = titles(rows, []) - titles(rows, restrictions)
    if not gone:
        return None
    lost = [r for r in rows if r["title"] in gone]
    by = [(r["kind"], r["name"]) for r in needed_restrictions(gone, lost, restrictions, titles)]
    why = "、".join(RESTRICTION_WORDS.get(k, "忌口{}").format(n) for k, n in dict.fromkeys(by))
    ids = set(data.get("ingredient_ids") or ())
    return (
        "、".join(dict.fromkeys(f["name"] for f in foods if f["id"] in ids)),
        len(gone),
        f"家人{why}（忌口／過敏設定）",
    )


def unknown_words(s, external_rows, wish):
    """描述裡食譜庫完全沒有的說法（例：麵、清淡）：要告訴使用者這個條件沒有套用。"""
    rows = catalog_rows(s) + list(external_rows)
    return [k for k in [*wish.keywords_zh, *wish.styles] if not any(hit(r, k) for r in rows)]


def preferences_for(s, uid, data, reader):
    """開關沒開（或沒有提供偏好的模組）回 None：完全不套用。"""
    return reader.load(s, uid) if reader is not None and data.get("apply_preferences") else None


def preference_state(data, prefs):
    """給畫面說明用："off" 沒開、"applied" 有套用、"no_data" 有開但還沒有評分或喜歡的菜系。"""
    if not data.get("apply_preferences"):
        return "off"
    return "no_data" if prefs is None or prefs.empty else "applied"


def recipe_key(r):
    return r.get("preference_key") or (r.get("source"), r.get("source_url"), r.get("original_title", r["title"]))


def ranked_by(model):
    """回應的 ranked_by：LLM 排序為 "ai"；沒設定、失敗而改用規則排序為 "rule"。"""
    return "rule" if model == RULE_MODEL else "ai"


def use_external(restrictions):
    """有任何飲食限制（過敏、忌口、不喜歡）時不查外部食譜，只用自家食譜資料庫：
    限制是自由輸入，英文食材名稱對不到中文（例：過敏「豬肉」擋不到 Bacon），英文關鍵字也只涵蓋 11 類過敏原。"""
    return not restrictions


def refresh(picks, fresh, left, count=0):
    """LLM／翻譯等待後：改用重新檢查的食譜（庫存、可用性、廚具提醒都是最新），只沿用翻譯；
    理由用最新庫存（left＝days_left）重新產生。已不在候選裡的菜（例如食材剛用完）直接略過，
    因此少於 count 道時，從最新候選依規則順序補足（還沒翻譯的外部食譜不補）。"""
    by_key = {recipe_key(r): r for r in fresh}
    out = []
    for r in picks:
        f = by_key.get(recipe_key(r))
        if f is None:
            continue
        extra = [FAILED_NOTE] if FAILED_NOTE in r["warnings"] else []
        out.append(
            {
                **f,
                "title": r["title"],
                "steps": r["steps"],
                "warnings": [*f["warnings"], *extra],
                "reason": rule_reason(f, left),
                **({"original_title": r["original_title"]} if "original_title" in r else {}),
            }
        )
    chosen = {dish_key(r["title"]) for r in out} | {dish_key(r.get("original_title", r["title"])) for r in out}
    spare = [r for r in fresh if dish_key(r["title"]) not in chosen and not r.get("needs_translation")]
    out += [{**r, "reason": rule_reason(r, left)} for r in spare[: max(0, count - len(out))]]
    return by_group(out)  # 重新檢查後組別可能改變（例如食材剛用完），再照四組排一次


def details(s, row):
    # 「適量」保存原始數字，但回應 quantity 為 null，畫面只顯示「適量」。
    ingredients = [
        {
            "ingredient_id": r.ingredient_id,
            "name": r.name,
            "quantity": None if r.unit == TO_TASTE else float(r.quantity),
            "unit": r.unit,
            "available": r.available,
        }
        for r in row.ingredients
    ]
    tool_rows = household.tool_names(s, row.tool_ids)
    owned = household.owned_tool_ids(s, row.owner_id)
    # 可用廚具＝擁有且在推薦時勾選（沒勾選＝擁有的全部）；推薦與詳細都用推薦當時的勾選，結果一致。
    request = SqlRecipeRepository(s).request_of(row.recommendation_id) if row.recommendation_id else None
    usable = usable_tools(owned, (request or {}).get("kitchenware_ids"))
    tools = [name for _, name in tool_rows]
    missing_tools = [name for ident, name in tool_rows if ident not in usable]
    out = {k: getattr(row, k) for k in ("id", "title", "image_url", "servings", "base_servings", "difficulty")}
    if row.minutes is not None:
        out["minutes"] = row.minutes
    key = row.key
    rating = rating_for(s, row.owner_id, key)
    return {
        **out,
        "preference_key": key,
        "rating": rating.stars if rating else None,
        "missing_ingredients": missing_ingredients(ingredients),
        "ingredients": ingredients,
        "steps": list(row.steps),
        "required_kitchenware": tools,
        "missing_kitchenware": missing_tools,
        "warnings": row.warnings or [],
    }


# 固定路由必須先於 /recipes/{id}。


def finish(valid, data, foods, owned_tool_ids, today, prefer=None, prefs=None):
    """補缺廚具提醒，再依「偏好 → 食材 → 廚具」排序，同名的菜只留最前面一道，取前 data["count"] 道。
    prefer(r) 有給時（對話推薦的排序鍵，小的在前），同組內依它排序；相同時維持規則順序。
    prefs 有給時（套用偏好），4–5 星與喜歡的菜系排在四組之前。"""
    selected = data.get("kitchenware_ids")
    valid = [kitchenware_note(r, owned_tool_ids, selected) for r in valid]
    usable = usable_tools(owned_tool_ids, selected)
    # 標上組別，讓 LLM 重排後仍能依組別排序（llm_rerank.choose、refresh）。
    # 第一個值留給「補足道數」的菜（candidates_for）。
    has_scores = prefs is None and any("preference_score" in v for v in valid)

    def tagged(r):
        liked = prefs.rank(r) if prefs is not None else ()
        score = (-r.get("preference_score", 0),) if has_scores else ()
        why = prefs.reason(r) if prefs is not None else ""
        # 第二個值：沒用到這次主食材（priority 為 False）的排在用到的後面；沒有主食材時全部 False，排序照舊。
        prio = r.get("priority")  # None＝這次沒有主食材
        return {
            **r,
            "group": (False, prio == 0, *liked, *rank_group(r, usable), -(prio or 0), *score),
            **({"notes": [why]} if why else {}),
        }

    out = [tagged(r) for r in rank_recipes(valid, {**data, "count": len(valid)}, foods, today, usable)]
    if prefer is None:
        out = by_group(out)
    else:
        out = sorted(out, key=lambda r: (r["group"], prefer(r)))
    seen = set()
    unique = []
    for r in out:
        key = dish_key(r["title"])
        if key not in seen:
            seen.add(key)
            unique.append(r)
    # 對話推薦只在「一樣符合」的菜之間分散（想喝湯時不要整批都是雞湯），不影響符合程度的先後。
    unique = spread(unique) if prefer is None else spread(unique, tier=lambda r: (r["group"], prefer(r)))
    return unique[: data["count"]]


def store_rows(s, uid, data, model, version, final):
    rec = SqlRecipeRepository(s).add_recommendation(Recommendation.of(uid, data, model, version, final))
    return [save_recipe(s, uid, rec.id, r) for r in final]


def owned_recipe(s, uid, ident, lock=False):
    r = SqlRecipeRepository(s).get(uid, ident, lock=lock)
    if r is None:
        fail(404, "NOT_FOUND", "食譜不存在或不可存取")
    return r
