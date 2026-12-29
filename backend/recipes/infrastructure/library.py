"""食譜庫（recipe_catalog）的收錄規則，以及把上網找到的食譜存進食譜庫。

收錄規則（B-M4-1）：主要食材都在食材主檔 200 樣裡（調味料與蛋除外）、同菜名＋同主要食材只留一筆、菜系與廚具在固定清單內。
食譜庫是所有會員共用的：只存食譜本身與來源網址，不存是誰、因為什麼找到的；也不因為某位會員的忌口就不收。
"""

import hashlib, logging
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from ...kernel.db import transaction
from ...food_knowledge.api import names as master_names
from ...food_knowledge.api import recipe_problems
from .models import RecipeCatalog
from ..domain.rules import is_staple
from ...food_knowledge.api import norm, group, canonical
from .web_recipes import SOURCE as WEB_SOURCE

log = logging.getLogger("backend.recipes.infrastructure.library")  # name kept from before the module moved
WEB_LICENSE = "網路食譜，由 AI 整理；內容以來源網頁為準"


def main_ingredients(recipe) -> frozenset:
    """主要食材＝在 200 樣主檔裡的食材；調味料與蛋不算。"""
    return frozenset(i["name"] for i in recipe["ingredients"]) & master_names()


def outside_master(recipe) -> list[str]:
    """不在主檔、也不是調味料或蛋的食材；空的才可以收進食譜庫。"""
    return [i["name"] for i in recipe["ingredients"] if i["name"] not in master_names() and not is_staple(i["name"])]


def dish(recipe):
    """同名而且主要食材相同＝同一道。"""
    return recipe["title"], main_ingredients(recipe)


def master_name(name):
    """網頁的寫法 → 主檔的正式名稱（蔥 → 青蔥、番茄 → 牛番茄）。同義詞對到好幾樣（豬肉）時不猜，保留原名。"""
    if name in master_names() or is_staple(name):
        return name
    found = [m for m in master_names() if norm(m) in group(name)]
    found = [m for m in found if norm(m) == canonical(name)] or found  # 薑 → 老薑（這一組的標準名），不是嫩薑
    return found[0] if len(found) == 1 else name


def library_values(row):
    """網路食譜（web_recipes.to_row 的格式）→ recipe_catalog 欄位；不符合收錄規則回 None。"""
    ingredients = {}
    for i in row["ingredients"]:
        i = {**i, "name": master_name(i["name"])}
        ingredients.setdefault(i["name"], i)
    values = {
        "source": WEB_SOURCE,
        "external_id": hashlib.sha256((row["source_url"] + "\n" + row["title"]).encode()).hexdigest(),
        "source_url": row["source_url"],
        "source_license": WEB_LICENSE,
        "source_text": None,
        "ingredients": list(ingredients.values()),
        **{
            k: row[k]
            for k in (
                "title",
                "cuisine_tag",
                "tags",
                "steps",
                "required_kitchenware",
                "servings",
                "minutes",
                "difficulty",
            )
        },
    }
    if outside_master(values) or not main_ingredients(values) or recipe_problems(values):
        return None
    return values


def save_web_recipes(rows) -> int:
    """把上網找到、食譜庫沒有的食譜存起來，回傳新增幾道。存不進去只記錄，不影響這次推薦。"""
    try:
        new = {}
        for r in rows:
            v = library_values(r) if r.get("source") == WEB_SOURCE else None
            if v:
                new.setdefault(dish(v), v)
        if not new:
            return 0
        with transaction() as s:
            old = s.scalars(select(RecipeCatalog).where(RecipeCatalog.title.in_({t for t, _ in new})))
            for r in old:
                new.pop(
                    dish(
                        {
                            "title": r.title,
                            "ingredients": [{**i, "name": master_name(i["name"])} for i in r.ingredients],
                        }
                    ),
                    None,
                )
            if not new:
                return 0
            # 兩個人同時找到同一道：後到的略過，不會重複也不會報錯。
            done = s.execute(
                insert(RecipeCatalog)
                .values(list(new.values()))
                .on_conflict_do_nothing(index_elements=["source", "external_id"])
                .returning(RecipeCatalog.id)
            )
            return len(done.all())
    except Exception as e:
        log.warning("網路食譜存進食譜庫失敗：%s", type(e).__name__)
        return 0
