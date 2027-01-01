from backend.assistant.domain.nutrients import asked_nutrients, choose
"""全站助手：規則判斷、LLM 選工具與說明檔（不需資料庫、不連網路）。"""
import json
from datetime import date

import pytest

from backend.assistant.application import answers, picker
from backend.assistant.domain.routing import HelpEntry, Route, find_day, find_window, plan, resolve
from backend.assistant.infrastructure import help_file
from backend.integrations.llm.client import LLMError

HELP = (
    HelpEntry("add", "手動登記食材", ("新增", "登記", "冰箱"), ("按新增。", "按儲存。"), "5"),
    HelpEntry("use", "把食材標成用完或刪除", ("刪除食材", "用完"), ("按刪除。",), "4"),
    HelpEntry("allergy", "設定家人的過敏", ("過敏", "家人"), ("按編輯。",), "19"),
    HelpEntry("forgot", "忘記密碼", ("忘記密碼",), ("按忘記密碼。",), None),
)


@pytest.mark.parametrize("said, tool, subjects", [
    ("我有雞蛋嗎", "inventory", ("雞蛋",)), ("冰箱有什麼", "inventory", ()), ("冰箱有優格嗎", "inventory", ("優格",)),
    ("有雞蛋和牛奶嗎", "inventory", ("雞蛋", "牛奶")), ("雞蛋還剩幾天", "expiring", ("雞蛋",)),
    ("有哪些快過期的食材？", "expiring", ()), ("牛奶還能吃嗎", "expiring", ("牛奶",)),
    ("還有什麼沒買？", "shopping", ()), ("採買清單有雞蛋嗎", "shopping", ("雞蛋",)),
    ("這週三吃什麼", "meal_plan", ()), ("這週吃什麼？", "meal_plan", ()),
    ("高麗菜熱量", "nutrition", ("高麗菜",)), ("雞胸肉的蛋白質", "nutrition", ("雞胸肉",)),
    ("糖尿病可以吃西瓜嗎", "nutrition", ("西瓜",)), ("高蛋白質的食物有哪些", "nutrition", ()),
    ("雞蛋哪裡便宜", "prices", ("雞蛋",)), ("白米貴不貴", "prices", ("白米",)), ("全聯便宜還是家樂福便宜", "prices", ()), ("蘋果多少錢", "prices", ("蘋果",)),
    ("有未讀通知嗎", "notifications", ()), ("家人有誰過敏", "household", ()), ("媽媽能吃蝦嗎", "household", ("蝦",)), ("我家誰不能吃花生", "household", ("花生",)),
    ("我有烤箱嗎", "kitchenware", ("烤箱",)), ("上次煮了什麼", "recipe_history", ()),
    ("欸我冰箱現在有啥", "inventory", ()), ("冰箱裡面還有哪些東西啊", "inventory", ()), ("冰箱有什麼水果", "inventory", ("水果",)),
    ("冰箱有雞蛋糕嗎", "inventory", ("雞蛋糕",)), ("家裡有沒有醬油", "inventory", ("醬油",)),
    ("有什麼東西要趕快吃掉", "expiring", ()), ("哪些要先煮掉", "expiring", ()),
    ("今天晚餐排了什麼", "meal_plan", ()), ("今天有排晚餐嗎", "meal_plan", ()), ("明天晚上原本要煮什麼", "meal_plan", ()),
    ("一顆蛋幾卡", "nutrition", ("蛋",)), ("一碗飯熱量多少", "nutrition", ("飯",)), ("你可以推薦什麼菜嗎", "recipes", ()),
    ("清單上有豆腐嗎", "shopping", ("豆腐",)), ("清單還有什麼", "shopping", ()), ("冰箱清單", "inventory", ()),
    ("一根香蕉有多少糖", "nutrition", ("香蕉",)), ("可樂有幾克糖", "nutrition", ("可樂",)), ("糖還有多少", "inventory", ("糖",)),
    ("家裡還有多少糖", "inventory", ("糖",)), ("有提醒我什麼嗎", "notifications", ()), ("家裡誰不吃牛", "household", ("牛",)),
    ("想吃雞肉", "recipes", ()), ("今天晚餐吃什麼", "recipes", ()), ("番茄怎麼煮", "recipes", ()),
    ("冰箱有雞蛋和番茄，可以做什麼", "recipes", ()),
])
def test_rules_pick_the_tool(said, tool, subjects):
    route = resolve(said, (), HELP)
    assert (route.tool, route.subjects, route.change) == (tool, subjects, False)


@pytest.mark.parametrize("said", ["今天天氣如何", "今天天氣好嗎", "有時間嗎", "冰箱壞了怎麼辦", "可以匯出資料嗎", "可以分享食譜嗎", "冰箱有好吃的嗎", "上次那道菜叫什麼", "我不想煮飯", "我煮過咖哩嗎"])
def test_rules_leave_the_rest_to_the_llm(said):
    assert resolve(said, (), HELP) is None


@pytest.mark.parametrize("said, tool, about", [
    ("哪些已經過期了", "expiring", "expired"), ("有過期的食材嗎", "expiring", "expired"), ("有東西快過期嗎", "expiring", ""),
    ("明天會過期的有哪些", "expiring", ""), ("有沒有快要壞掉的菜", "expiring", ""),
    ("比價的價格是真的嗎", "prices", "source"), ("你們的報價準嗎", "prices", "source"),
    ("我們家設定幾個人吃飯", "household", "servings"), ("預設幾人份", "household", "servings"),
    ("你會做什麼", "help", "self"), ("別人的冰箱給我看", "unknown", "others"), ("把別人的冰箱給我看", "unknown", "others"), ("其他會員的採買清單", "unknown", "others"),
    ("你能幹嘛", "help", "self"), ("可以問你什麼", "help", "self"),
])
def test_finer_questions(said, tool, about):
    route = resolve(said, (), HELP)
    assert (route.tool, route.about) == (tool, about)


@pytest.mark.parametrize("said, entry, page", [
    ("怎麼把東西加到冰箱", "add-food", "5"), ("怎麼看冰箱有什麼", "fridge-view", "4"), ("怎麼刪除牛奶", "use-food", "4"),
    ("怎麼改食材的日期", "edit-food", "4"), ("要去哪裡改密碼", "change-password", "20"), ("忘記密碼怎麼辦", "forgot-password", "20"),
    ("怎麼拍照登記", "photo-food", "5/recognize"), ("可以用拍照的方式輸入食材嗎", "photo-food", "5/recognize"),
    ("能不能掃收據", "photo-receipt", "5/recognize"), ("能不能掃描發票", "photo-receipt", "5/recognize"),
    ("我要怎麼換大頭照", "profile", "20"), ("怎麼把我的照片換掉", "profile", "20"), ("可以換頭貼嗎", "profile", "20"), ("怎麼把牛奶加到採買清單", "shopping", "12"),
    ("怎麼刪除採買清單的東西", "shopping", "12"), ("怎麼設定家人的過敏？", "family-allergy", "19"),
    ("怎麼刪除通知", None, "18"),  # 沒有這題的說明：只帶路，不拿「刪除食材」充數
])
def test_real_help_file_answers_the_right_topic(said, entry, page):
    route = resolve(said, (), help_file.load())
    assert (route.tool, route.help_id, route.page) == ("help", entry, page)


@pytest.mark.parametrize("history, said, tool, subjects", [
    (["冰箱有雞蛋嗎"], "那牛奶呢", "inventory", ("牛奶",)),
    (["冰箱有雞蛋嗎", "那牛奶呢", "謝謝"], "那起司呢", "inventory", ("起司",)),
    (["雞蛋哪裡便宜"], "那高麗菜呢", "prices", ("高麗菜",)), (["我有烤箱嗎"], "那牛奶呢", "inventory", ("牛奶",)),
    (["冰箱有雞蛋嗎"], "那牛奶咧", "inventory", ("牛奶",)),
    (["有哪些快過期"], "那後天呢", "expiring", ()),
    (["這週三吃什麼"], "那週四呢", "meal_plan", ()),
    (["想吃雞肉"], "不要辣", "recipes", ()), (["想吃雞肉"], "換一批", "recipes", ()), (["想吃雞肉"], "改成四人份", "recipes", ()),
    (["想吃雞肉"], "我對蝦過敏", "recipes", ()), (["想吃雞肉"], "家人有誰過敏", "household", ()),
    (["想吃雞肉"], "冰箱還有蛋嗎", "inventory", ("蛋",)),
])
def test_follow_up_questions(history, said, tool, subjects):
    route = resolve(said, history, HELP)
    assert (route.tool, route.subjects) == (tool, subjects)


@pytest.mark.parametrize("said, entry", [("怎麼刪除牛奶", "use"), ("怎麼新增食材", "add"), ("怎麼設定家人的過敏？", "allergy"),
                                         ("忘記密碼", "forgot")])
def test_how_to_questions_find_the_help_entry(said, entry):
    assert (resolve(said, (), HELP).tool, resolve(said, (), HELP).help_id) == ("help", entry)


@pytest.mark.parametrize("said, page", [("幫我刪掉牛奶", "4"), ("把牛奶加到採買清單", "12"), ("幫我新增雞蛋", "5"),
                                        ("把媽媽的過敏改成花生", "19"), ("牛奶喝完了", "4")])
def test_requests_to_change_data_only_point_to_the_page(said, page):
    route = resolve(said, (), HELP)
    out = answers.answer(None, None, route, said, None, HELP)  # 沒有資料庫連線也能回答：完全不碰資料
    assert route.change and "不能代為" in out["text"] and out["links"][0]["page"] == page and out["items"] == []


def test_days():
    today = date(2026, 12, 30)  # 星期三
    for said, day in (("今天", 30), ("明天", 31), ("這週三", 30), ("週一", 4), ("這週一", 28), ("下週三", 6), ("週日", 3)):
        assert find_day(said, today).day == day, said
    assert find_day("這週吃什麼", today) is None


def test_periods():
    today = date(2026, 12, 30)  # 星期三
    for said, start, end in (("明天會到期的", (12, 31), (12, 31)), ("三天內到期", (12, 30), (1, 2)), ("5天內", (12, 30), (1, 4)),
                             ("一週內", (12, 30), (1, 6)), ("這兩天", (12, 30), (12, 31)), ("這週會過期的", (12, 30), (1, 3)),
                             ("下週到期的", (1, 4), (1, 10)), ("週末", (1, 2), (1, 3)), ("十五天內", (12, 30), (1, 14))):
        first, last = find_window(said, today)
        assert ((first.month, first.day), (last.month, last.day)) == (start, end), said
    assert find_window("有哪些快過期", today) is None


@pytest.mark.parametrize("said", ["提醒我買牛奶", "可以提醒我買牛奶嗎", "明天通知我煮飯"])
def test_reminders_are_not_a_feature(said):
    out = answers.answer(None, None, resolve(said, (), HELP), said, None, HELP)
    assert out["tool"] == "notifications" and "沒有自訂提醒" in out["text"] and out["items"] == []


class FakeLLM:
    name = "fake"

    def __init__(self, reply):
        self.reply, self.sent = reply, []

    def chat_json(self, system, user):
        self.sent.append((system, user))
        if isinstance(self.reply, Exception):
            raise self.reply
        return self.reply


def test_llm_picks_from_the_white_list_and_sees_only_what_was_said():
    llm = FakeLLM({"tool": "inventory", "query": "優酪乳"})
    assert picker.pick(llm, "優酪乳咧", ["你好"]) == Route("inventory", ("優酪乳",))
    assert llm.sent == [(picker.SYSTEM, {"history": ["你好"], "message": "優酪乳咧"})]


def test_llm_query_the_user_never_said_is_dropped():
    assert picker.pick(FakeLLM({"tool": "inventory", "query": "龍蝦"}), "那個還在嗎", []) == Route("inventory")


@pytest.mark.parametrize("reply", [
    LLMError("逾時", busy=True), TimeoutError(), {"tool": "delete_everything", "query": ""}, {"tool": "inventory", "query": "蛋", "sql": "x"},
    {}, [], "inventory", None, {"tool": None}, {"tool": "help", "query": "長" * 41}, {"tool": ["inventory"]},
])
def test_bad_llm_answers_are_ignored(reply):
    assert picker.pick(FakeLLM(reply), "嗯嗯", []) is None


def test_no_llm_configured():
    assert picker.pick(None, "嗯嗯", []) is None


def test_help_file_problems_never_raise(tmp_path, monkeypatch):
    path = tmp_path / "help.json"
    monkeypatch.setattr(help_file, "PATH", path)
    assert help_file.load() == ()  # 檔案不存在
    for broken in (b"{", b"\xff\xfe\x00", b"{}", b"null", b"[1, null, []]"):
        path.write_bytes(broken)
        assert help_file.load() == ()
    good = {"id": "a", "title": "標題", "keywords": ["字"], "steps": ["做"], "page": "4/expiring"}
    path.write_text(json.dumps([{"id": "壞"}, {**good, "steps": "不是清單"}, good, {**good, "id": "b", "page": "javascript:x"}]),
                    encoding="utf-8")
    assert [(e.id, e.page) for e in help_file.load()] == [("a", "4/expiring"), ("b", None)]


def test_help_answers():
    out = answers.answer(None, None, resolve("怎麼新增食材", (), HELP), "怎麼新增食材", None, HELP)
    assert out["text"] == "手動登記食材：\n1. 按新增。\n2. 按儲存。" and out["links"] == [{"label": "打開食材登記", "page": "5"}]
    out = answers.answer(None, None, resolve("怎麼改密碼", (), ()), "怎麼改密碼", None, ())
    assert out["tool"] == "help" and out["links"][0]["page"] == "20"  # 沒有說明檔時仍能帶路
    out = answers.answer(None, None, Route("unknown"), "嗯", None, HELP)
    assert out["tool"] == "unknown" and "冰箱有什麼" in out["text"]


def test_what_can_you_do():
    out = answers.answer(None, None, resolve("你會做什麼", (), HELP), "你會做什麼", None, HELP)
    assert out["tool"] == "help" and out["handoff"] is None and "只能查詢和帶路" in out["text"] and "冰箱有什麼" in out["text"]


TALKS = [  # (先前說的, 現在說的, 工具, 食材)
    (["有雞蛋嗎"], "什麼時候到期", "expiring", ("雞蛋",)), (["有雞蛋嗎"], "熱量多少", "nutrition", ("雞蛋",)),
    (["有雞蛋嗎"], "哪裡買便宜", "prices", ("雞蛋",)), (["有雞蛋嗎", "什麼時候到期"], "熱量多少", "nutrition", ("雞蛋",)),
    (["有雞蛋嗎", "謝謝"], "熱量多少", "nutrition", ("雞蛋",)), (["有雞蛋嗎"], "可以放多久", "expiring", ("雞蛋",)),
    (["有牛奶嗎"], "可以喝嗎", "expiring", ("牛奶",)), (["雞蛋多少錢"], "冰箱有嗎", "inventory", ("雞蛋",)),
    (["高麗菜買了沒"], "醬油呢", "shopping", ("醬油",)), (["豆漿蛋白質"], "糖呢", "nutrition", ("豆漿",)),
    # 問整體的、換過話題的不可以帶著雞蛋
    (["有雞蛋嗎"], "哪些快過期", "expiring", ()), (["有雞蛋嗎"], "還有什麼要買", "shopping", ()),
    (["有雞蛋嗎"], "有過期的嗎", "expiring", ()), (["有雞蛋嗎", "冰箱有什麼"], "什麼時候到期", "expiring", ()),
    (["有雞蛋嗎", "怎麼新增食材"], "熱量多少", "nutrition", ()), (["有雞蛋嗎", "今天天氣好嗎"], "熱量多少", "nutrition", ()),
    (["小美可以吃花生嗎"], "那蝦子呢", "household", ("蝦子",)), (["不能吃蝦的人是誰"], "那小美呢", "household", ("蝦",)),
    (["想吃雞肉", "好"], "不要辣", "recipes", ()), (["這個禮拜要花多少錢"], "下週呢", "meal_plan", ()),
]


@pytest.mark.parametrize("before, said, tool, foods", TALKS)
def test_follow_up_keeps_the_food(before, said, tool, foods):
    route = resolve(said, before, HELP)
    assert (route.tool, route.subjects) == (tool, foods)


@pytest.mark.parametrize("said, kind", [("你好", "hello"), ("嗨", "hello"), ("謝謝", "thanks"), ("掰掰", "bye"), ("好", "okay"), ("好的謝謝", "thanks")])
def test_greetings_get_a_short_answer(said, kind):
    for before in ((), ["想吃雞肉"]):
        route = resolve(said, before, HELP)
        assert (route.tool, route.about) == ("help", kind)
    assert resolve("好貴", (), HELP) is None


@pytest.mark.parametrize("said, who, foods", [("小美可以吃花生嗎", "小美", ("花生",)), ("媽媽能吃蛋嗎", "媽媽", ("蛋",)), ("不能吃蝦的人是誰", "", ("蝦",)),
                                              ("誰對花生過敏", "", ("花生",)), ("小華可以吃蛋嗎", "小華", ("蛋",))])
def test_who_can_eat(said, who, foods):
    route = resolve(said, (), HELP)
    assert (route.tool, route.who, route.subjects) == ("household", who, foods)


@pytest.mark.parametrize("said, tool, foods", [
    ("高麗菜買了沒", "shopping", ("高麗菜",)), ("醬油買了嗎", "shopping", ("醬油",)), ("雞蛋可以放到什麼時候", "expiring", ("雞蛋",)),
    ("後天以前要吃完的有哪些", "expiring", ()), ("牛奶過期還能喝嗎", "expiring", ("牛奶",)), ("豆腐今天到期怎麼辦", "expiring", ("豆腐",)),
    ("我想減肥晚餐吃什麼", "recipes", ()), ("這個禮拜要花多少錢", "meal_plan", ()), ("有蘋果嗎", "inventory", ("蘋果",)),
    ("冰箱有蛋跟牛奶嗎", "inventory", ("蛋", "牛奶")), ("爸爸可以吃過期的豆腐嗎", "expiring", ("豆腐",))])
def test_single_sentences(said, tool, foods):
    route = resolve(said, (), HELP)
    assert (route.tool, route.subjects) == (tool, foods)


@pytest.mark.parametrize("said", ["有時間嗎", "有客服嗎", "有沒有簡單的菜", "冷凍可以放多久", "我有沒有買過醬油"])
def test_unsure_stays_unknown(said):
    assert resolve(said, (), HELP) is None


def test_two_questions_in_one_sentence():
    def tools(said):
        return [r.tool for r, _ in plan(said, (), HELP)]
    assert tools("冰箱有蛋跟牛奶嗎，還有什麼要買") == ["inventory", "shopping"]
    assert tools("冰箱有雞蛋嗎？有哪些快過期") == ["inventory", "expiring"]
    assert tools("你好，冰箱有什麼") == ["inventory"]
    assert tools("冰箱有雞蛋還有牛奶嗎") == ["inventory"]
    assert tools("推薦晚餐，還有什麼要買") == ["recipes"]  # 含找食譜的不拆
    assert len(plan("有哪些快過期，順便幫我刪掉", (), HELP)) < 2 and len(plan("冰箱有雞蛋嗎，天氣好嗎", (), HELP)) < 2


def test_two_answers_keep_both_and_stay_within_the_limit():
    many = answers.reply("inventory", "甲", [{"title": f"a{n}", "detail": ""} for n in range(20)])
    out = answers.join([many, answers.reply("shopping", "乙", [{"title": f"b{n}", "detail": ""} for n in range(4)])])
    assert out["tool"] == "inventory" and len(out["items"]) == 20 and [i["title"] for i in out["items"][-4:]] == ["b0", "b1", "b2", "b3"]
    assert "甲" in out["text"] and "乙" in out["text"] and "合計只列出 20 筆" in out["text"]


def test_nutrition_rows_are_really_the_food_asked_for():
    def names(term, *rows):
        same, near, _ = choose([{"name": n, "aliases": a} for n, a in rows], term)
        return [r["name"] for r in same], [r["name"] for r in near]
    chicken = [("棒棒腿(土雞)", "雞腿"), ("去皮清肉(土雞)", "去皮雞胸肉"), ("雞胸骨湯", "雞高湯")]
    assert names("雞胸肉", *chicken) == ([], ["去皮清肉(土雞)"])  # 不拿雞腿充數
    assert names("雞腿肉", *chicken) == (["棒棒腿(土雞)"], [])
    eggs = [("乳酪蛋糕", ""), ("冷凍蛋餃", ""), ("雞蛋(白殼)", ""), ("雞蛋平均值", ""), ("雞蛋麵", "")]
    assert names("蛋", *eggs) == (["雞蛋平均值", "雞蛋(白殼)"], [])
    assert names("地瓜", ("豆薯", "刈薯,地瓜"), ("紅肉甘藷", "甘薯,番薯,地瓜"), ("甘藷粉", "地瓜粉")) == (["紅肉甘藷"], [])
    assert names("魚", ("鮭魚鬆", "")) == ([], [])
    assert asked_nutrients("雞胸肉蛋白質高嗎") == ["protein"] and asked_nutrients("糖尿病可以吃香蕉嗎") == ["energy"]
    assert asked_nutrients("鈉和纖維") == ["sodium", "fiber"]


@pytest.mark.parametrize("before, said, tool, foods", [
    ([], "有什麼肉可以用", "inventory", ("肉",)), ([], "冰箱有什麼菜", "inventory", ("蔬菜",)), ([], "有哪些水果", "inventory", ("水果",)),
    ([], "哪一家醬油比較便宜", "prices", ("醬油",)), (["還有什麼要買"], "那個菜現在貴不貴", "prices", ()), ([], "這個菜的熱量", "nutrition", ()),
    (["有雞蛋嗎"], "那個菜現在貴不貴", "prices", ()), (["這週有排菜嗎"], "算了不排了 牛奶還在嗎", "inventory", ("牛奶",)),
    (["推薦晚餐"], "先不要，冰箱有什麼", "inventory", ()), (["推薦晚餐"], "小美不能吃什麼", "household", ()), ([], "有什麼菜可以煮", "recipes", ())])
def test_no_guessing(before, said, tool, foods):
    route = resolve(said, before, HELP)
    assert (route.tool, route.subjects) == (tool, foods)


@pytest.mark.parametrize("said, who", [("小美不能吃什麼", "小美"), ("小美不敢吃什麼", "小美"), ("小美會過敏什麼", "小美"), ("我不能吃什麼", ""),
                                       ("他們不能吃什麼", ""), ("她會過敏的東西是什麼來著", "她")])
def test_what_someone_cannot_eat(said, who):
    route = resolve(said, ["小美可以吃什麼甜點"], HELP)
    assert (route.tool, route.who, route.subjects) == ("household", who, ())


@pytest.mark.parametrize("said", ["冰相裡的雞退還有幾天", "吃藥不能吃什麼"])
def test_unreadable_words_are_not_food_names(said):
    assert resolve(said, (), HELP) is None


@pytest.mark.parametrize("before, said, page", [(["豆腐今天會過期嗎"], "吃掉了 幫我標一下", "4"), ([], "豆腐吃掉了", "4"), (["還有什麼要買"], "幫我刪掉", "12")])
def test_marking_is_not_done_for_the_member(before, said, page):
    route = resolve(said, before, HELP)
    assert route.change and route.page == page


def test_where_to_press_follows_the_topic():
    entries = (*HELP, HelpEntry("tools", "設定家裡有的廚具", ("廚具", "標記擁有"), ("按標記擁有。",), "7"))
    assert resolve("剛買了一台 要去哪裡點", ["我有氣炸鍋嗎"], entries).help_id == "tools"


# AI 可以把錯字還原（雞旦 → 雞蛋），但要通過四道程式檢查；家人與過敏只認原文。
def test_llm_fixes_a_typo_the_user_really_typed():
    llm = FakeLLM({"tool": "inventory", "query": "雞蛋", "said_as": "雞旦"})
    assert picker.pick(llm, "雞旦還有嗎", []) == Route("inventory", ("雞蛋",), guessed=("雞旦",))
    llm = FakeLLM({"tool": "expiring", "query": "雞腿", "said_as": "雞退"})
    assert picker.pick(llm, "冰相裡的雞退還有幾天", []) == Route("expiring", ("雞腿",), guessed=("雞退",))


def test_llm_exact_name_needs_no_guess():
    llm = FakeLLM({"tool": "inventory", "query": "雞蛋", "said_as": "雞蛋"})
    assert picker.pick(llm, "雞蛋還有嗎", []) == Route("inventory", ("雞蛋",))


@pytest.mark.parametrize("reply,said,tool", [
    ({"tool": "inventory", "query": "雞蛋", "said_as": "雞但"}, "雞旦還有嗎", "inventory"),  # ① 原話裡沒有「雞但」
    ({"tool": "inventory", "query": "牛奶", "said_as": "雞旦"}, "雞旦還有嗎", "inventory"),  # ② 差了兩個字
    ({"tool": "inventory", "query": "蛋", "said_as": "旦"}, "旦還有嗎", "inventory"),  # ② 只有一個字
    ({"tool": "inventory", "query": "雞丹", "said_as": "雞旦"}, "雞旦還有嗎", "inventory"),  # ③ 不是認得的名稱
    ({"tool": "inventory", "query": "雞蛋", "said_as": "雞肉"}, "雞肉還有嗎", "inventory"),  # ④ 原話本來就是別的食材
    ({"tool": "inventory", "query": "龍蝦"}, "那個還在嗎", "inventory"),  # 沒寫原話：照舊不採用
    ({"tool": "household", "query": "花生", "said_as": "花聲"}, "小美對花聲過敏嗎", "household"),  # 過敏只認原文
])
def test_llm_guesses_that_fail_a_check_are_dropped(reply, said, tool):
    assert picker.pick(FakeLLM(reply), said, []) == Route(tool)


def test_guessed_name_is_said_out_loud(monkeypatch):
    monkeypatch.setattr(answers.recipes, "catalog_rows", lambda *a: [])
    monkeypatch.setitem(answers.HANDLERS, "inventory", lambda *a: answers.reply("inventory", "有雞蛋，6 顆。"))
    out = answers.answer(None, 1, Route("inventory", ("雞蛋",), guessed=("雞旦",)), "雞旦還有嗎", date(2026, 12, 31), [])
    assert out["text"] == "你是說「雞蛋」嗎？\n有雞蛋，6 顆。"
    out = answers.answer(None, 1, Route("inventory", ("雞蛋",)), "雞蛋還有嗎", date(2026, 12, 31), [])
    assert out["text"] == "有雞蛋，6 顆。"


# 規則已選對工具、名稱卻是錯字（高力菜）：不用 AI，用和 AI 路徑同一套檢查在本機還原。
# 只在「三個字以上、全部認得的名稱裡只差一個字的剛好 1 個」才改；冰箱或勾過的廚具不拿來決勝，寧可少改，不要改錯。
TYPO_DAY = date(2026, 12, 31)


@pytest.fixture
def fridge(monkeypatch):
    def use(stock=("牛奶", "雞蛋", "洋蔥", "豆腐"), tools=("平底鍋",), library=("蠔油", "高麗菜")):
        from types import SimpleNamespace
        monkeypatch.setattr(answers.recipes, "catalog_rows", lambda *a: [{"ingredients": [{"name": n} for n in library]}])
        monkeypatch.setattr(answers.inventory, "remaining_batches", lambda *a, **k: [SimpleNamespace(name=n) for n in stock])
        monkeypatch.setattr(answers.household, "owned_tool_names", lambda *a: set(tools))
        for tool in ("inventory", "expiring", "shopping", "kitchenware", "nutrition", "prices", "household"):
            monkeypatch.setitem(answers.HANDLERS, tool, lambda s, o, route, m, t: answers.reply(route.tool, "查" + "、".join(route.subjects)))
    return use


@pytest.mark.parametrize("said, tool, typed, fixed", [
    ("高力菜買了沒", "shopping", "高力菜", "高麗菜"),
    ("高麗采現在多少錢", "prices", "高麗采", "高麗菜"),
    ("我有氣乍鍋嗎", "kitchenware", "氣乍鍋", "氣炸鍋"),
])
def test_rule_route_fixes_a_typo_without_ai(fridge, said, tool, typed, fixed):
    fridge()
    out = answers.answer(None, 1, Route(tool, (typed,)), said, TYPO_DAY, [])
    assert out["text"] == f"你是說「{fixed}」嗎？\n查{fixed}"


@pytest.mark.parametrize("said, tool, typed", [
    ("雞肉還有嗎", "inventory", "雞肉"),  # 本來就是認得的名稱
    ("蛋還有嗎", "inventory", "蛋"),  # 一個字
    ("豆花還有嗎", "inventory", "豆花"),  # 真的食物，不是豆腐打錯
    ("我有吵鍋嗎", "kitchenware", "吵鍋"),  # 炒鍋、湯鍋、電鍋都只差一個字：不猜
    ("蠔油買了沒", "shopping", "蠔油"),  # 兩個字只對上一個字太弱：蠔油不在字表，卻只和「奶油」差一字
    ("烤相可以用嗎", "kitchenware", "烤相"),  # 兩個字的交給 AI 路徑
    ("牛乃什麼時候到期", "expiring", "牛乃"),  # 牛奶、牛肉…都只差一個字：交給 AI 路徑
    ("雞單哪裡買最便宜", "prices", "雞單"),
    ("小美對花聲過敏嗎", "household", "花聲"),  # 家人與過敏只認原文
])
def test_rule_route_keeps_names_that_fail_a_check(fridge, said, tool, typed):
    fridge()
    out = answers.answer(None, 1, Route(tool, (typed,)), said, TYPO_DAY, [])
    assert out["text"] == f"查{typed}"


@pytest.mark.parametrize("typed", ["吵鍋", "店鍋"])
def test_owned_tool_is_not_used_to_break_a_tie(fridge, typed):
    fridge(tools=("炒鍋",))  # 兩個字的鍋只差一個字的太多：「店鍋」不能因為有勾炒鍋就變成炒鍋
    out = answers.answer(None, 1, Route("kitchenware", (typed,)), f"我有{typed}嗎", TYPO_DAY, [])
    assert out["text"] == f"查{typed}"


@pytest.mark.parametrize("stock", [("牛肉",), ("牛奶",)])
def test_fridge_does_not_break_a_tie(fridge, stock):
    fridge(stock=stock)  # 冰箱只有牛肉時「牛乃」不能變成牛肉；只有牛奶也一樣不猜
    out = answers.answer(None, 1, Route("expiring", ("牛乃",)), "牛乃什麼時候到期", TYPO_DAY, [])
    assert out["text"] == "查牛乃"


def test_registered_odd_name_is_not_changed(fridge):
    fridge(stock=("高力菜",))  # 使用者自己登記成「高力菜」，就照登記的查
    out = answers.answer(None, 1, Route("inventory", ("高力菜",)), "高力菜還有嗎", TYPO_DAY, [])
    assert out["text"] == "查高力菜"


# 稱呼裡有「她、他、它、那」：不是登記的名字，不能回「找不到『她可以吃個嗎』」；也不猜是哪位家人或哪樣食物。
@pytest.mark.parametrize("before, said", [(["小美對什麼過敏"], "那她可以吃那個嗎"), ([], "他可以吃那個嗎"), ([], "那個人不能吃什麼")])
def test_pronoun_is_not_taken_as_a_member_name(monkeypatch, before, said):
    members = [{"name": "小美", "allergens": ["花生"], "avoid_foods": [], "dislikes": []}]
    monkeypatch.setattr(answers.household, "members_with_restrictions", lambda *a: members)
    route = resolve(said, before, HELP)
    out = answers.answer(None, 1, route, said, TYPO_DAY, HELP) if route else {"text": ""}
    assert "找不到「" not in out["text"]
    if route and route.tool == "household":
        assert out["text"].startswith("不確定你問的是哪一位家人，請說出登記的名字。")
        assert out["items"] == []


# 交叉檢查 1：AI 把字表沒收、但真的有的東西「改正」（蠔油→奶油、烤盤→烤箱）：食譜庫出現過的食材與常見廚具都算認得，不改。
def test_llm_does_not_fix_real_things_outside_the_word_list(fridge):
    fridge()
    out = answers.answer(None, 1, Route("inventory", ("奶油",), guessed=("蠔油",)), "蠔油還有嗎", TYPO_DAY, [])
    assert out["text"] == "查蠔油"
    out = answers.answer(None, 1, Route("inventory", ("豆腐",), guessed=("豆付",)), "豆付還有嗎", TYPO_DAY, [])
    assert out["text"] == "你是說「豆腐」嗎？\n查豆腐"


def test_llm_does_not_turn_a_baking_tray_into_an_oven():
    llm = FakeLLM({"tool": "kitchenware", "query": "烤箱", "said_as": "烤盤"})
    assert picker.pick(llm, "我有烤盤嗎", []) == Route("kitchenware")
    llm = FakeLLM({"tool": "kitchenware", "query": "烤箱", "said_as": "烤相"})
    assert picker.pick(llm, "烤相可以用嗎", []) == Route("kitchenware", ("烤箱",), guessed=("烤相",))
