"""One recommendation run (LLM or rules), request parsing, and the checks that finish a pick."""

from ...identity.api import authorized
from ...kernel.clock import today_tw
from ...household.api import restrictions_for  # noqa: F401  (also imported from here by older callers)
from ..domain.rules import is_staple, is_aromatic, usable_tools, CATALOG_VERSION
from ..application.rerank import choose, days_left, PROMPT_VERSION, RULE_MODEL
from ..infrastructure.web_recipes import fits
from ..application.chat import is_food, DISH_FORMS
from ..application.translate import translate
from ...food_knowledge.api import diets
from .candidates import (
    candidates_for,
    preference_state,
    preferences_for,
    priority_ids,
    ranked_by,
    refresh,
    snapshot,
    store_rows,
    unseen,
    use_external,
)


def request_data(body, exclude=None):
    data = body.model_dump(exclude_none=True, exclude=exclude)
    # 不再有「主要食材」：為相容仍接受此欄位，但完全忽略（不過濾、不排序、不傳給 AI、不記錄）。
    data.pop("primary_ingredient_id", None)
    if data.get("member_ids") == []:
        data.pop("member_ids")
    return data


def general_external(claims, data, clock, source, web, reader, avoid=()):
    """一般推薦的外部食譜列。外部查詢與 LLM 都不在資料庫交易裡等待；外部只送食材名稱，不送任何使用者資料。

    TheMealDB：沒有任何飲食限制時才查。網路食譜（A-M4-1）：食譜庫用得到庫存的菜不夠 count 道時才查；
    結果是繁體中文，和食譜庫走同一套忌口檢查，所以有飲食限制時也能用。查詢失敗回空清單，照樣用規則推薦。"""
    with authorized(claims) as (s, u, _):
        foods, _, _, restrictions = snapshot(s, u.id, data, clock.today())  # 先驗證 ID，並取得庫存名稱給外部搜尋
    prio = priority_ids(foods, data)
    names = [f["name"] for f in foods if f["id"] in prio] or [
        f["name"] for f in foods
    ]  # 有優先食材時用它們找，否則用全部庫存
    rows = list(source.search(names)) if source is not None and use_external(restrictions) else []
    if data.get("diets"):
        names = [n for n in names if diets.food_ok(n, data["diets"])]
    if web is not None and names:
        with authorized(claims) as (s, u, _):
            enough = (
                unseen(candidates_for(s, u.id, data, clock.today(), rows, reader=reader, pad=False, avoid=avoid)[0])
                >= data["count"]
            )
        if not enough:
            rows += web.search(names)
    return rows


def run(
    claims,
    data,
    llm,
    clock,
    external,
    wish=None,
    version=PROMPT_VERSION,
    extra=lambda r: "",
    reader=None,
    lead=(),
    avoid=(),
    only=None,
):
    """候選 → LLM 排序 → 翻譯 → 重新檢查 → 存檔；回傳 (回應列, 模型名稱, 偏好套用狀態)。extra(r) 會接在理由後面（不存資料庫）。"""
    with authorized(claims) as (s, u, _):
        today = clock.today()
        candidates, foods = candidates_for(
            s, u.id, data, today, external, wish, reader, lead=lead, avoid=avoid, only=only
        )
    picks, model = choose(llm, candidates, foods, today, data, data["count"])
    picks = [translate(llm, r) if r.get("needs_translation") else r for r in picks]
    # 重新取得憑證、庫存、限制，避免等待 LLM 期間資料已變更：只保留仍在候選裡的菜。
    with authorized(claims) as (s, u, _):
        today = clock.today()
        fresh, fresh_foods = candidates_for(
            s, u.id, data, today, external, wish, reader, lead=lead, avoid=avoid, only=only
        )
        final = refresh(picks, fresh, days_left(fresh_foods, today), data["count"])
        state = preference_state(data, preferences_for(s, u.id, data, reader))
        saved = store_rows(s, u.id, data, model, version if model != RULE_MODEL else CATALOG_VERSION, final)
        return (
            [
                {
                    **row,
                    "reason": r["reason"] + extra(r),
                    "source": r.get("source"),
                    "source_url": r.get("source_url"),
                    "ranked_by": ranked_by(model),
                    "cuisine": r.get("cuisine"),
                    "preferences": state,
                }
                for row, r in zip(saved, final)
            ],
            model,
            state,
        )


GATE_NOTE = "家中有過敏／忌口設定，為了安全沒有搜尋外部食譜"
SETTINGS_SAID = "你想知道目前的設定"
VAGUE_STYLES = ("簡單", "快速", "好吃", "家常", "方便", "美味")  # 太籠統，食譜不會寫；不為了它們上網找


def unowned_tools(claims, data, rows):
    """網路食譜全因廚具不夠而沒列出時，說明缺哪些；有一道廚具夠（是別的原因沒列出）就回空清單。"""
    with authorized(claims) as (s, u, _):
        _, tools, owned_ids, _ = snapshot(s, u.id, data, today_tw())
    usable = {t["name"] for t in tools if t["id"] in usable_tools(owned_ids, data.get("kitchenware_ids"))}
    if any(fits(r, usable) for r in rows):
        return []
    return sorted({t for r in rows for t in r["required_kitchenware"]} - usable)


def search_words(wants, foods, data):
    """上網找的詞（最多 3 個）。不允許缺料、又只說了食材或「湯」這類形式時，加上最快到期的庫存，比較找得到做得出來的菜。"""
    words = wants[:3]
    if not data["allow_missing"] and all(w in DISH_FORMS or is_food(w) for w in words):
        words += [
            n
            for n in dict.fromkeys(f["name"] for f in foods)
            if not is_staple(n) and not is_aromatic(n, "") and n not in words
        ][: 3 - len(words)]
    return words
