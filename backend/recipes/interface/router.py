"""API-036～039：真實 LLM 推薦、會員食譜、交易式完成與料理日記。"""

from fastapi import APIRouter, Depends, Query
from collections import Counter
from ...kernel.envelope import ok
from ...kernel.errors import fail
from ...kernel.security import invalid
from ...identity.api import authorized
from ...kernel.deps import Member, Ident
from ...kernel.clock import today_tw
from .schemas import RecipeRequest, ChatRequest, CompleteRecipe, RecipeRatingInput
from ..domain.rules import completion_hash
from ..application.validation import catalog_recipes
from ...kernel.clock import Clock, get_clock
from ...integrations.llm.client import LLMClient, get_llm_client
from ..infrastructure.mealdb_source import RecipeSource, get_recipe_source
from ..infrastructure.web_recipes import WebSource, get_web_recipe_source
from ..infrastructure.library import save_web_recipes
from ..domain.taste import PreferenceReader
from ..application.preferences import get_preference_reader
from ..application import ideas, chat_turn
from ..infrastructure.dish_finder import get_dish_finder, get_idea_llm
from ..domain.taste import catalog_key
from ..infrastructure.rating_store import profile_for, rating_for, save_rating, key_for
from ..application.candidates import catalog_row, details, owned_recipe, save_recipe, snapshot
from ..infrastructure.repositories import SqlCatalogRepository, SqlRatingRepository, SqlRecipeRepository
from ..application.completion import complete_cooking
from ..application.recommend import general_external, request_data, run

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
    return ok(chat_turn.answer(body, claims, llm, clock, source, web, reader, finder, thinker))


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
