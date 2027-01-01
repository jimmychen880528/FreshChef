"""一句對話只讀一次食譜庫（candidates.one_catalog）；存了網路食譜後 forget_catalog 要重讀。不需要資料庫。"""
from backend.recipes.application import candidates as c


def fake_repo(monkeypatch, titles):
    reads = []

    class Repo:
        def __init__(self, s): pass

        def all(self):
            reads.append(1)
            return list(titles)

    monkeypatch.setattr(c, "SqlCatalogRepository", Repo)
    monkeypatch.setattr(c, "catalog_row", lambda r: {"title": r})
    return reads


def test_reads_every_time_outside_a_turn(monkeypatch):
    reads = fake_repo(monkeypatch, ["番茄炒蛋"])
    c.catalog_rows(None); c.catalog_rows(None)
    assert len(reads) == 2


def test_one_read_per_turn_and_callers_cannot_change_each_other(monkeypatch):
    titles = ["番茄炒蛋"]
    reads = fake_repo(monkeypatch, titles)
    with c.one_catalog():
        first = c.catalog_rows(None)
        first.append({"title": "外部食譜"})          # 呼叫端接上 external 不影響下一次
        assert c.catalog_rows(None) == [{"title": "番茄炒蛋"}] and len(reads) == 1
        titles.append("網路雞湯")                     # 中途存了網路食譜
        c.forget_catalog()
        assert [r["title"] for r in c.catalog_rows(None)] == ["番茄炒蛋", "網路雞湯"] and len(reads) == 2
    c.catalog_rows(None)
    assert len(reads) == 3                            # 離開範圍後照舊每次讀
    c.forget_catalog()                                # 範圍外呼叫不會出錯


def test_a_full_candidates_for_leaves_the_shared_recipes_untouched(monkeypatch):
    """一句對話裡的食譜 dict 是共用的：跑完完整的 candidates_for（篩選、驗證、排序、補菜）後，共用那份要和讀進來時一模一樣。"""
    import copy
    from datetime import date, timedelta
    from backend.recipes.application.chat import Wish
    today = date(2026, 12, 31)

    def recipe(n, title, *foods, tools=("炒鍋",), tags=()):
        return {"title": title, "difficulty": "easy", "minutes": 10, "servings": 2, "steps": ["切好。", "煮熟。"],
                "tags": list(tags), "required_kitchenware": list(tools), "catalog_source": "test", "external_id": str(n),
                "cuisine_tag": "台式", "catalog_id": n, "note": "測試",
                "ingredients": [{"name": f, "quantity": 1, "unit": "份"} for f in foods]}
    shared = [recipe(1, "番茄炒蛋", "番茄", "雞蛋", "鹽"), recipe(2, "花生拌菠菜", "菠菜", "花生", tags=("過敏原:花生",)),
              recipe(3, "蒜炒高麗菜", "高麗菜", "大蒜"), recipe(4, "牛肉麵", "牛肉", "麵條", tools=("湯鍋",)),
              recipe(5, "蛋花湯", "雞蛋", "蔥")]
    before = copy.deepcopy(shared)
    monkeypatch.setattr(c, "catalog_row", lambda r: r)   # 直接用上面這幾個 dict，才能檢查有沒有被就地改

    class Repo:
        def __init__(self, s): pass

        def all(self):
            return shared

    monkeypatch.setattr(c, "SqlCatalogRepository", Repo)
    foods = [{"id": 10, "name": "雞蛋", "expiry_date": today + timedelta(days=1)},
             {"id": 11, "name": "高麗菜", "expiry_date": today + timedelta(days=5)}]
    tools = [{"id": 1, "name": "炒鍋"}, {"id": 2, "name": "湯鍋"}]
    monkeypatch.setattr(c, "snapshot", lambda s, uid, data, day: (foods, tools, {1}, [{"kind": "allergen", "name": "花生"}]))
    monkeypatch.setattr(c, "preferences_for", lambda *a: None)
    data = {"servings": 4, "exclude_dislikes": True, "allow_missing": True, "prioritize_expiring": True,
            "low_oil_low_salt": False, "count": 3, "difficulty": "all", "ingredient_ids": [10], "diets": []}
    with c.one_catalog():
        general = c.candidates_for(None, 1, data, today, [])[0]
        chat = c.candidates_for(None, 1, data, today, [], Wish(keywords_zh=["蛋"]), lead={"蛋花湯"})[0]
        assert general and chat and "花生拌菠菜" not in {r["title"] for r in general + chat}   # 真的跑過篩選與過敏檢查
        assert c.catalog_rows(None)[0] is shared[0]                                            # 還是同一份
    assert shared == before
