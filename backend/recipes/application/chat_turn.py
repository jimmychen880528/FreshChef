"""POST /recipes/chat 的一句對話：聽懂 → 想菜 → 找菜 → 查原因 → 寫說明。

router 只負責取得相依物件並回傳 ok()；這裡依序做完每一步，回傳要給前端的 dict。
等 AI 或上網時不開資料庫交易（authorized 只包查資料庫的那幾行）。
"""

from ...identity.api import authorized
from ...kernel.clock import today_tw
from ...food_knowledge.api import diets
from ..domain.rules import is_staple, is_aromatic, usable_tools
from ..domain.taste import dish_key
from ..domain.chat_settings import UNSET, UNSET_NOTE, asks_settings, settings, describe
from ..infrastructure.mealdb_source import SOURCE
from ..infrastructure.web_recipes import fits, SOURCE as WEB_SOURCE
from ..infrastructure.library import save_web_recipes
from . import ideas
from .rerank import RULE_MODEL
from .chat import (
    ACK,
    CHAT_PROMPT_VERSION,
    DISH_FORMS,
    EXPIRING,
    FILLER,
    MORE,
    Wish,
    amounts,
    asked_stock,
    fix_typos,
    focus_note,
    allowed_protein,
    keep_cold,
    keep_time,
    missing_ok,
    one_pot,
    tools_only,
    mild,
    only_said,
    carry,
    hit,
    is_food,
    matched,
    parse,
    repair,
    rule_wish,
    stock_only,
    traditional,
    understood,
    without_amounts,
    without_stock_words,
)
from .candidates import (
    SEEN,
    candidates_for,
    catalog_rows,
    forget_catalog,
    held_back,
    main_blocked,
    one_catalog,
    priority_ids,
    ranked_by,
    snapshot,
    unknown_words,
    unseen,
    use_external,
)
from .recommend import general_external, request_data, run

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


def clean(t):
    """去掉「好」「謝謝」、庫存說法、道數人數和飲食限制，只留想吃什麼；什麼都不剩時回空字串。"""
    if ACK.match(t.strip()) or MORE.match(t.strip()):  # 「換一個」：照上一句找（不是新的描述）
        return ""
    t = without_stock_words(t)
    if t:
        t = without_amounts(t)
    rest = diets.without_words(t)
    return t if rest == t else rest.strip() if FILLER.sub("", rest) else ""


def answer(body, claims, llm, clock, source, web, reader, finder, thinker):
    """一句對話的完整回應（給 ok() 包裝的 dict）。一句話只讀一次食譜庫（one_catalog）。"""
    with one_catalog():
        return ChatTurn(body, claims, llm, clock, source, web, reader, finder, thinker).answer()


class ChatTurn:
    """一句對話的狀態。各步驟會更新 external、searched、counted、held_notes，最後由 reply 組成回應。"""

    def __init__(self, body, claims, llm, clock, source, web, reader, finder, thinker):
        self.body, self.claims, self.llm, self.clock = body, claims, llm, clock
        self.source, self.web, self.reader, self.finder, self.thinker = source, web, reader, finder, thinker
        # 描述只給 AI（先 Gemini、再本機 Qwen），不存進資料庫
        self.data = request_data(body, exclude={"message", "history", "diets"})
        self.applied = amounts(body.message)  # 「4人份」「5道」：這次照說的改，回傳給前端更新表單
        self.data.update(self.applied)
        # 飲食限制（清真、吃素、過敏…）：由程式篩（catalog_recipes），不當成菜名關鍵字；
        # data["diets"] 不存進資料庫（store_rows）。limits 和 data["diets"] 是同一個 list，後面會就地變嚴。
        self.limits, self.denied = diets.resolve(body.message, body.history, body.diets)
        self.data["diets"] = self.limits
        with authorized(claims) as (s, u, _):
            self.foods, tools, _, self.restrictions = snapshot(s, u.id, self.data, clock.today())
        self.now = settings(
            self.data,
            [f["name"] for f in self.foods if f["id"] in self.data.get("ingredient_ids", ())],
            [t["name"] for t in tools if t["id"] in (self.data.get("kitchenware_ids") or ())],
        )
        self.only = stock_only(body.message, body.history)
        if self.only:
            self.data["allow_missing"] = (
                False  # 說了「用冰箱有的食材」：這次只給食材齊全的菜，即使畫面勾著「允許缺少食材」
            )
        self.missing_ok = missing_ok(body.message, body.history)
        if self.missing_ok:
            self.data["allow_missing"] = True  # 「缺一點材料也可以」
        # 「只有電鍋」：這次只推薦需要的廚具都在這些裡面的菜（candidates_for 的 only_tools）；「不想洗太多鍋子」：一鍋到底的排前面
        self.tools = tools_only(body.message, body.history)
        if self.tools:
            self.data["only_tools"] = self.tools[1]
        self.one_pot = one_pot(body.message, body.history)
        if self.one_pot:
            self.data["one_pot"] = True
        self.expiring = bool(EXPIRING.search(traditional(body.message)))  # 「快過期的先用掉」：本來就先用快到期的
        self.typos = []  # 程式改掉的錯字 [(打的字, 改成的字)]：說明前面問「你是說…嗎？」
        self.counted = []  # 這次的話說要用的食材（使用者說的字）：這次以它們為主（優先食材）
        self.counted_stock = []  # 上面那些字選到的庫存品名，說明裡和說的字不同時括號補上
        self.hinted_avoid = []  # 規則自己加的不要（有小孩 → 不要辣）
        self.external = []
        self.held_notes = []  # 「另有 N 道因為家人的忌口…」這類句子，主食材被擋時改用 main_blocked 的說法
        self.searched = False
        self.wish = None
        self.message, self.history = "", []
        self.prefix = ""

    # ---- 流程 ----

    def answer(self):
        early = self.understand()
        if early is not None:
            return early
        said = self.said()
        if self.finder is not None and self.thinker is not None and self.llm is not None:
            if (answered := self.ideas_for()) is not None:
                return self.reply(answered[0], said, answered[1])
        return self.find(said)

    def understand(self):
        """聽懂這句話：問設定時直接回答；AI 不能用時改用關鍵字比對或一般推薦。回傳非 None 代表已經有回應。"""
        body, limits = self.body, self.limits
        answer = ([], RULE_MODEL, "off")
        if asks_settings(body.message):
            return self.reply(answer, SETTINGS_SAID, describe(self.now))  # 不必等 AI
        if UNSET.search(body.message):
            return self.reply(answer, SETTINGS_SAID, UNSET_NOTE)
        message, self.typos = fix_typos(clean(body.message))
        history = [fix_typos(h)[0] for h in map(clean, body.history) if h]
        talk = [*body.history, body.message]
        # 這句只有道數、人數、飲食限制或「用冰箱有的」，沒說想吃什麼（「想喝熱湯」→「推薦 10 道，4 人份」）：
        # 延續上一句想吃的，只改這些設定；吃素時上一句是葷的就不延續。
        thanks = False
        if not message and history and not (diets.meatless(limits) and diets.meaty(history[-1])):
            message = history.pop()
            thanks = bool(ACK.match(body.message.strip()))
        self.message, self.history = message, history
        wish = parse(self.llm, message, history, self.now) if message else Wish()
        if thanks and wish is not None:  # 「謝謝，找到了」：AI 重新解析上一句時新加的條件不用，照上一句說的
            wish = only_said(wish, body.history)
        self.wish = wish
        if wish is not None:
            diets.from_model(
                wish.diets, "\n".join([*body.history, body.message]), limits, self.denied
            )  # 程式認不出的說法才靠 AI，只會變嚴
        if wish is not None and asks_settings(body.message, wish.intent):
            return self.reply(answer, SETTINGS_SAID, describe(self.now))
        if (
            wish is not None and wish.intent == "settings"
        ):  # 不是在問設定，是模型判斷錯：照一般描述處理，不然會變成沒有條件
            self.wish = wish = repair(wish.model_copy(update={"intent": "recipe"}), message, body.history)
        if wish is None:
            # AI 沒設定或失敗：認得出食材就用關鍵字比對，否則一般推薦；都不再等 LLM，橫幅與 note 一致顯示「依規則」
            keyword = rule_wish(message)
            if keyword is not None:
                keyword = carry(keyword, message, history)
            elif (
                history
                and diets.without_words(body.message) != body.message
                and not (diets.meatless(limits) and diets.meaty(history[-1]))
            ):  # 「朋友對蝦過敏，他今天會來」：只多了飲食限制，照上一句想吃的找
                keyword = rule_wish(history[-1])
            if keyword is None and keep_time(Wish(), message, history).max_minutes:
                keyword = keep_time(Wish(), message, history)  # 「剩 15 分鐘」→「要熱的」：時間上限照樣要守住
            if keyword is None and mild(Wish(), talk) != Wish():
                keyword = Wish()  # 沒說想吃什麼、但有小孩：照一般推薦的範圍，只是不要辣（下面 mild 加上）
            if keyword is None:
                self.count_asked(Wish())
                return self.reply(
                    self.general(),
                    "、".join([*map(diets.label, diets.shown(limits)), *self.setting_labels(), *self.amount_words()]),
                    "AI 暫時無法使用，以下是一般推薦",
                )
            self.wish, self.llm, self.prefix = keyword, None, "AI 暫時無法使用，改用關鍵字比對；"
        before = self.wish
        self.wish = allowed_protein(
            keep_cold(mild(before, talk), body.message, body.history), self.message, limits
        )  # 有小孩就不要辣、不開火要延續、高蛋白照飲食限制：AI 和關鍵字比對都一樣
        self.hinted_avoid = [
            a for a in self.wish.avoid if a not in before.avoid
        ]  # 規則自己加的不要，判斷要不要請 AI 想菜時不算
        self.count_asked(self.wish)
        return None

    def said(self):
        """畫面上「AI 理解為」的文字。"""
        body = self.body
        words = understood(self.wish, "\n".join([*body.history, body.message]))
        return "、".join(
            filter(
                None,
                [
                    *map(diets.label, diets.shown(self.limits)),
                    words,
                    # 有小孩：程式自己加的不要辣也要讓使用者知道（已經寫出來的不重複）
                    *(["不要辣"] if "辣" in self.hinted_avoid and "不要辣" not in words.split("、") else []),
                    *self.setting_labels(),
                    *self.amount_words(),
                ],
            )
        )

    def setting_labels(self):
        """這次照說的改的設定：只用現有食材、可以缺少食材、只用電鍋、一鍋到底、先用快到期的食材。"""
        return [
            *["只用現有食材"] * self.only,
            *["可以缺少食材"] * self.missing_ok,
            *([f"只用{'、'.join(self.tools[0])}"] if self.tools else []),
            *["一鍋到底"] * self.one_pot,
            *["先用快到期的食材"] * self.expiring,
        ]

    def amount_words(self):
        """這句說的人數與道數（「5 人份」「3 道」），AI 不能用、走一般推薦時也要寫出來。"""
        applied = self.applied
        return [
            *([f"{applied['servings']} 人份"] if "servings" in applied else []),
            *([f"{applied['count']} 道"] if "count" in applied else []),
        ]

    def count_asked(self, wish):
        """這句話說要用的庫存（asked_stock）就是這次的優先食材，取代表單的勾選；沒說到任何庫存時沿用表單的勾選。
        全部庫存本來就算有，這裡只影響排序，不改表單（不回傳 ingredient_ids）。"""
        said = {}
        foods = self.foods
        asked = asked_stock(diets.without_words(self.body.message), foods, wish.keywords_zh, wish.avoid, said=said)
        if not asked:
            return
        self.data["ingredient_ids"] = asked
        chosen = [f for f in foods if f["id"] in asked]
        self.counted.extend(dict.fromkeys(said.get(f["id"], f["name"]) for f in chosen))
        self.counted_stock.extend(dict.fromkeys(f["name"] for f in chosen))

    def ideas_for(self):
        """食譜庫沒有寫使用者的說法時，請 AI 想菜再找相近的；不適用、失敗或找不到就回 None，照原本的流程走。"""
        claims, data, limits, wish, message, finder = (
            self.claims,
            self.data,
            self.limits,
            self.wish,
            self.message,
            self.finder,
        )
        with authorized(claims) as (s, u, _):
            said = wish.model_copy(update={"avoid": [a for a in wish.avoid if a not in self.hinted_avoid]})
            if not ideas.wanted(said, message, lambda words: unknown_words(s, [], Wish(keywords_zh=words[:5]))):
                return None
        thought = ideas.think(self.thinker, message, self.history)  # 等 AI 時不佔用資料庫交易
        if thought is None:
            return None
        if not thought.food and not said.avoid and not ideas.FOOD_TALK.search(message):
            if diets.without_words(self.body.message) != self.body.message:
                return None  # 「我弟吃素，但蛋跟牛奶可以」只說了飲食限制：照限制給一般推薦，不是拒答
            return ([], RULE_MODEL, "off"), "我只能幫你找食譜。可以說說想吃什麼，例如「想喝點熱的」「冰箱有雞蛋和番茄」"
        # 使用者說的不要一個都不能少（AI 欄位才限 5 個）：不經過 Wish 的檢查，也不截斷
        rest = Wish.model_construct(avoid=list(dict.fromkeys([*wish.avoid, *thought.avoid])), max_minutes=wish.max_minutes)
        with authorized(claims) as (s, u, _):
            # 先做完忌口、過敏、飲食限制等檢查，再從剩下的菜裡找相近的；看過的（換一批）不再列。
            rows = catalog_rows(s)
            allowed, _ = candidates_for(
                s, u.id, {**data, "count": len(rows)}, self.clock.today(), [], rest, self.reader, pad=False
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
            self.clock,
            [],
            rest,
            ideas.IDEAS_PROMPT_VERSION,
            lambda r: (
                ("；和你說的「" if thought.named else "；AI 想到「") + idea + ("」相近" if thought.named else "」")
                if (idea := by_dish[dish_key(r["title"])])
                else "；是你要的甜湯"
            ),
            self.reader,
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

    def hits_for(self, rows, **change):
        with authorized(self.claims) as (s, u, _):
            return candidates_for(s, u.id, {**self.data, **change}, self.clock.today(), rows, self.wish, self.reader)[0]

    def general(self):
        """一般推薦。已經依描述上網找過就不再找第二次，免得使用者等太久。"""
        wish = self.wish
        avoid = wish.avoid if wish is not None else ()
        # 想吃的找不到、改給一般推薦時，時間上限和不開火（只找涼拌）照樣要守住，不能只留不要的
        cold = wish is not None and any(w in ("涼拌", "沙拉") for w in (*wish.styles, *wish.keywords_zh))
        keep = avoid
        if wish is not None and (wish.max_minutes or cold):
            keep = Wish.model_construct(avoid=list(avoid), max_minutes=wish.max_minutes, keywords_zh=["涼拌", "沙拉"] * cold)
        more = general_external(
            self.claims, self.data, self.clock, self.source, None if self.searched else self.web, self.reader, avoid
        )
        result = run(
            self.claims,
            self.data,
            self.llm if wish is not None else None,
            self.clock,
            more,
            reader=self.reader,
            avoid=keep,
        )
        save_web_recipes([*self.external, *more])
        forget_catalog()  # 食譜庫可能多了剛存的菜：之後要重讀
        return result

    def find(self, said):
        """找菜：食譜庫 → TheMealDB（沒有任何限制時）→ 上網；再查沒列出的原因，寫說明。"""
        data, wish, limits, web = self.data, self.wish, self.limits, self.web
        prefix = self.prefix
        blocked = False
        lead = set()
        lacking = 0
        tools_needed = []
        hits = self.hits_for([])
        if unseen(hits) < data["count"] and wish.keywords_en and self.source is not None:
            if use_external(self.restrictions):
                self.external = list(self.source.search_names(wish.keywords_en))  # 1A：任何限制都不查 TheMealDB
            else:
                blocked = True
        if self.external:
            hits = self.hits_for(self.external)
        # 道數不夠，或有菜但沒有一道符合全部條件：上網找。
        wants = [*wish.keywords_zh, *(w for w in wish.styles if w not in VAGUE_STYLES)]

        def meets(r):
            return sum(hit(r, k) for k in wants)

        def top(rows):
            return max((meets(r) for r in rows if r["group"][0] != SEEN), default=0)

        best = top(hits)
        if hits and len(wants) > 1:  # 更符合的菜可能因為缺料排在候選名單以外：先在整個食譜庫找，有就不必上網
            wide = self.hits_for(self.external, count=len(hits) + 500)
            best = top(wide)
            if best:  # 先看符合幾項、再看庫存：「雞腿、烤的」要先列烤雞腿，不是食材齊全的咖哩雞
                lead = {dish_key(r["title"]) for r in wide if meets(r) == best}
        if wants and web is not None and (unseen(hits) < data["count"] or best < len(wants)):
            blocked = False  # 網路食譜是中文，忌口檢查得到，有飲食限制也能查
            none = [k for k in wants if not any(hit(r, k) for r in hits)]  # 食譜庫一道都沒有的條件
            found = web.search_dishes([*["素食"] * diets.meatless(limits), *search_words(wants, self.foods, data)][:3])
            self.searched = True
            if found:
                self.external += found
                hits = self.hits_for(self.external)
                lead = {dish_key(r["title"]) for r in found if meets(r) > best or any(hit(r, k) for k in none)} or lead
                if not any(r["source"] == WEB_SOURCE for r in hits) and not data["allow_missing"]:
                    lacking = sum(
                        r["source"] == WEB_SOURCE
                        for r in self.hits_for(self.external, allow_missing=True, count=len(self.external) + 2000)
                    )  # 不截斷：庫裡缺料的菜可能更多
                if not hits and not lacking:
                    tools_needed = unowned_tools(self.claims, data, [r for r in found if meets(r)])
        # 查原因：不夠道數、或有關鍵字一道都沒出現時，才去查（要多比對一次食譜庫）。
        absent = not all(any(hit(r, k) for r in hits) for k in [*wish.keywords_zh, *wish.styles])
        held = None
        unknown = []
        if absent or unseen(hits) < data["count"]:
            with authorized(self.claims) as (s, u, _):
                held = held_back(s, u.id, data, self.clock.today(), self.external, wish)
                if absent and prefix:
                    unknown = unknown_words(s, self.external, wish)
        why = f"家人的忌口或過敏（{'、'.join(held[1])}）" if held and held[1] else ""
        if not hits and why:
            self.held_notes.append(f"符合「{said}」的 {held[0]} 道都含有{why}，為了安全沒有列出")
            return self.reply(self.general(), said, f"{prefix}{self.held_notes[-1]}；以下是一般推薦")
        if not hits:
            miss = f"找不到符合「{said}」的食譜，以下是一般推薦" if said else "找不到符合的食譜，以下是一般推薦"
            if lacking:
                miss = f"上網找到 {lacking} 道，但都缺食材，勾選「允許推薦缺少的食材」就會列出；以下是一般推薦"
            elif tools_needed:
                miss = f"上網找到「{said}」的食譜，但需要你沒有（或沒勾選）的廚具：{'、'.join(tools_needed)}；以下是一般推薦"
            return self.reply(self.general(), said, prefix + (f"{GATE_NOTE}；{miss}" if blocked else miss))

        def extra(r):
            words = [] if r.get("source") == SOURCE else matched(r, wish)
            return "；符合：" + "、".join(words) if words else ""

        result = run(
            self.claims, data, self.llm, self.clock, self.external, wish, CHAT_PROMPT_VERSION, extra, self.reader, lead
        )
        items = result[0]
        kept = save_web_recipes(self.external)
        forget_catalog()  # 食譜庫可能多了剛存的菜：之後要重讀
        # 寫說明
        n_ext = sum(r["source"] == SOURCE for r in items)
        n_web = sum(r["source"] == WEB_SOURCE for r in items)
        more = [f"從外部食譜補 {n_ext} 道"] * bool(n_ext) + [
            f"由 AI 上網找到 {n_web} 道（已檢查忌口、廚具與菜系）"
        ] * bool(n_web)
        note = (
            "食譜庫不夠，另" + "、".join(more)
            if more
            else GATE_NOTE
            if blocked
            else f"從你的食譜庫找到 {len(items)} 道"
        )
        if len(items) < data["count"]:
            note += f"；符合的只有 {len(items)} 道，少於你選的 {data['count']} 道"
        if lacking:
            note += f"；另外上網找到 {lacking} 道，但都缺食材"
        if kept:
            note += f"；已把上網找到的 {kept} 道存進食譜庫"
        if why and held[2]:
            self.held_notes.append(f"「{'、'.join(held[2])}」的菜因為{why}沒有列出")
        elif why and len(items) < data["count"]:
            self.held_notes.append(f"另有 {held[0]} 道因為{why}沒有列出")
        note += "".join("；" + x for x in self.held_notes)
        if unknown:
            note += f"；食譜庫沒有標示「{'、'.join(unknown)}」，這個條件沒有套用"
        if data.get("exclude_titles") and not unseen(hits):
            note += "；符合的都看過了，從頭再列一次"
        if wish.max_minutes is not None and any(r.get("minutes") is None for r in items):
            note += "；部分食譜未標示時間"
        return self.reply(result, said, prefix + note)

    # ---- 回應 ----

    def reply(self, result, said, note):
        """組成回應：補上主食材被擋、以你說的為主、只列齊全的、飲食限制這幾段說明。"""
        data, limits = self.data, self.limits
        items, model, state = result
        blocked_main = None
        if said != SETTINGS_SAID and data.get("ingredient_ids"):
            prio = priority_ids(self.foods, data)
            n_main = sum(any(i["ingredient_id"] in prio for i in r["ingredients"]) for r in items)
            if n_main < data["count"]:
                with authorized(self.claims) as (s, u, _):
                    blocked_main = main_blocked(s, u.id, data, self.clock.today(), self.external)
        if blocked_main:
            names, gone, why = blocked_main
            for x in self.held_notes:
                note = note.replace("；" + x, "").replace(x, "")
            if n_main == 0:  # 用到主食材的菜一道都沒有：放在最前面說清楚，不再說「以你說的…為主」
                note = (
                    note.replace("；以下是一般推薦", "")
                    .replace("，以下是一般推薦", "")
                    .replace("以下是一般推薦", "")
                    .strip("；")
                )
                note = f"用到{names}的菜都因為{why}沒有列出，以下是其他推薦" + (f"；{note}" if note else "")
                self.counted.clear()
                self.counted_stock.clear()
            else:
                note += f"；用到{names}的另有 {gone} 道因為{why}沒有列出"
        if self.counted:
            focus = focus_note(self.counted, self.counted_stock)
            note = f"{note}；{focus}" if note else focus
        if said != SETTINGS_SAID and not data["allow_missing"]:
            if not items:
                note = note.replace("以下是一般推薦", "食材齊全的菜一道也沒有")
            elif len(items) < data["count"]:
                note += "；只列食材齊全的菜"
        if self.typos and said != SETTINGS_SAID:
            note = f"你是說「{'、'.join(name for _, name in self.typos)}」嗎？" + note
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
        return {
            "recipes": items,
            "understood": said,
            "note": note,
            "ranked_by": ranked_by(model),
            "preferences": state,
            "applied": self.applied,
            "diets": limits,
        }
