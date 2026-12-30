"""Strict validation of an AI-written recipe candidate (pydantic) against stock, kitchenware and restrictions."""

import hashlib
from pydantic import ValidationError
from ...food_knowledge.api import ALLERGEN_CATEGORIES, diets, is_low_oil_low_salt, norm, same_food, substitute
from ..domain.rules import (
    CATALOG_MODEL,
    scale_recipe,
    WARNING,
    catalog_candidate,
    conflict,
    is_pantry,
    is_staple,
    PANTRY_NOTE,
    oil_allergy_note,
)
from ..interface.schemas import Candidate


def validate_candidate(raw, data, foods, tools, restrictions):
    """嚴格驗證 AI 輸出；食材與廚具 ID、可用性及排序由伺服器決定。"""
    c = Candidate.model_validate(raw)
    tool_map = {r["id"]: r["name"] for r in tools}
    ids = c.kitchenware_ids
    # 缺廚具（沒有或未勾選）不再排除，改由 rank_recipes 排在後面並附提醒；只拒絕不存在或重複的 ID。
    if len(ids) != len(set(ids)) or not set(ids) <= tool_map.keys():
        return None
    rows = []
    pantry = []
    names = set()
    for i in c.ingredients:
        if norm(i.name) in names:
            raise ValueError("模型重複食材")
        names.add(norm(i.name))
        # 同義詞雙向：庫存「絞肉」可滿足食譜「豬肉」，反之亦然。foods 依效期排序，取最早到期的一筆。
        match = next((f for f in foods if same_food(f["name"], i.name)), None)
        # 沒有同一種的，才用可以代替的庫存（鮪魚罐頭代替鮪魚）：名稱保留食譜寫的（步驟才讀得通），
        # ingredient_id 是庫存那一批。
        sub = None if match else next((f for f in foods if substitute(f["name"], i.name)), None)
        staple = is_staple(i.name) or is_pantry(i.name)
        if not match and not sub and is_pantry(i.name):
            pantry.append(i.name)
        rows.append(
            dict(
                ingredient_id=(match or sub)["id"] if match or sub else None,
                name=match["name"] if match else i.name,
                quantity=float(i.quantity),
                unit=i.unit,
                available=match is not None or sub is not None or staple,
                **({"substitute": sub["name"]} if sub else {}),
            )
        )
    texts = [r["name"] for r in rows] + [c.title, *c.steps]
    if conflict(texts, restrictions, {"allergen"}):
        return None
    warnings = [
        WARNING,
        *c.warnings,
        *(f"可用{r['substitute']}代替{r['name']}，份量與味道請自行調整。" for r in rows if r.get("substitute")),
    ]
    if pantry:
        warnings.append(PANTRY_NOTE.format("、".join(pantry)))
    note = oil_allergy_note([r["name"] for r in rows], restrictions)
    if note:
        warnings.append(note)
    if conflict(texts, restrictions, {"avoid", "dislike"}):
        if data["exclude_dislikes"]:
            return None
        warnings.append("含登記忌口或不喜歡食材，請確認。")
    if data["difficulty"] != "all" and c.difficulty != data["difficulty"]:
        return None
    if not data["allow_missing"] and any(not r["available"] for r in rows):
        return None
    return dict(
        title=c.title,
        image_url=None,
        servings=data["servings"],
        minutes=c.minutes,
        difficulty=c.difficulty,
        ingredients=rows,
        steps=c.steps,
        required_kitchenware=[tool_map[i] for i in ids],
        warnings=warnings,
        tool_ids=ids,
    )


def catalog_recipes(rows, data, foods, tools, restrictions, require_stock=True):
    """AI 未設定時由食譜資料庫產生候選，沿用 validate_candidate 的全部規則。

    另外：至少一項食材要和庫存相符（require_stock；對話推薦指名的菜不要求，缺料照常標示）；catalog 標記的「過敏原:X」也視為過敏衝突；
    勾選 low_oil_low_salt 時只保留 health_rules 判定為少油少鹽的食譜（AI 路徑不受影響）。
    """
    from ..domain.taste import catalog_key, identity, features

    said = data.get("diets") or ()
    allergic, cannot = diets.limits(said)
    restrictions = [*restrictions, *allergic]
    out = []
    for row in rows:
        if data.get("low_oil_low_salt") and not is_low_oil_low_salt(row):
            continue
        # 對話裡說的飲食限制（清真、吃素、不能吃X…）：一般推薦與補滿道數的菜也要符合，和「排除忌口」開關無關。
        if said and not diets.suits(row, said):
            continue
        if cannot and conflict([row["title"], *(i["name"] for i in row["ingredients"]), *row["steps"]], cannot):
            continue
        try:
            recipe = validate_candidate(catalog_candidate(row, tools), data, foods, tools, restrictions)
        except (ValidationError, ValueError, OverflowError, KeyError, TypeError, AttributeError):
            continue
        if recipe is None:
            continue
        # 本機小模型整理的網路食譜可能漏寫食材：連網頁原文一起檢查，寧可多擋。
        maybe = [t.split(":", 1)[1] for t in row.get("tags") or [] if isinstance(t, str) and t.startswith("可能含:")]
        if conflict(
            [*maybe, *filter(None, [row.get("safety_text")])],
            restrictions,
            {"allergen", "avoid", "dislike"} if data["exclude_dislikes"] else {"allergen"},
        ):
            continue
        if require_stock and not any(i["ingredient_id"] is not None for i in recipe["ingredients"]):
            continue
        allergens = [
            t.split(":", 1)[1] for t in row.get("tags") or [] if isinstance(t, str) and t.startswith("過敏原:")
        ]
        # 類別標記（例：堅果類）也要擋到成員單選的品種（例：核桃）；外部英文食材翻不到中文時只靠這個。
        allergens += [v for a in allergens for v in ALLERGEN_CATEGORIES.get(a, ())]
        if conflict(allergens, restrictions, {"allergen"}):
            continue
        recipe["minutes"] = row["minutes"]
        recipe["eaters"] = diets.eaters(row, said) if said else ""
        # 外部來源（TheMealDB）的標記，給後續翻譯與回應使用；資料庫食譜沒有這些欄位。
        recipe["source"] = row.get("source") or CATALOG_MODEL
        recipe["source_url"] = row.get("source_url")
        recipe["needs_translation"] = bool(row.get("needs_translation"))
        if row.get("catalog_source") and row.get("external_id"):
            recipe["preference_key"] = catalog_key({"source": row["catalog_source"], "external_id": row["external_id"]})
        elif row.get("source") == "web_search" and row.get("source_url"):
            external_id = hashlib.sha256((row["source_url"] + "\n" + row["title"]).encode()).hexdigest()
            recipe["preference_key"] = catalog_key({"source": row["source"], "external_id": external_id})
        elif row.get("source"):
            recipe["preference_key"] = identity("external", row["source"], row.get("source_url") or row["title"])
        recipe["preference_features"] = features(row["ingredients"], row.get("cuisine_tag"))
        recipe["cuisine"] = row.get("cuisine_tag")  # 套用偏好（喜歡的菜系）用
        # 外部食譜（有 source）沒有可信的份量：base_servings 為 null，不換算。
        base = None if row.get("source") else row.get("servings")
        out.append(scale_recipe(recipe, base if isinstance(base, int) and base > 0 else None, data["servings"]))
    return out


# 依人數換算份量的取整規則（norm 後比對）。「適量」不換算，回應時數量為 null。
