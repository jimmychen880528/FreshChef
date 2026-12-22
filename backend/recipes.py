"""API-036～039：真實 LLM 推薦、會員食譜、交易式完成與料理日記。"""
from fastapi import APIRouter, Depends, Query
from collections import Counter
from sqlalchemy import select, func
from pydantic import ValidationError
from .auth import ok
from .security import authorized,invalid,fail
from .ingredients import Member,Ident,owned,cat_map,serialize,remaining_batches,change_stock_status
from .inventory_rules import today_tw
from .models import (Kitchenware,UserKitchenware,FamilyMember,MemberFoodRestriction,
    Recommendation,Recipe,RecipeIngredient,RecipeStep,RecipeKitchenware,CookingHistory,RecipeCatalog,RecipeRating)
from .recipe_schemas import RecipeRequest,ChatRequest,CompleteRecipe,RecipeRatingInput
from .recipe_rules import (norm,conflict,rank_recipes,completion_hash,missing_ingredients,usable_tools,kitchenware_note,
    catalog_recipes,rank_group,by_group,CATALOG_MODEL,CATALOG_VERSION,TO_TASTE)
from .clock import Clock,get_clock
from .llm_client import LLMClient,get_llm_client
from .llm_rerank import choose,rule_reason,days_left,PROMPT_VERSION,RULE_MODEL
from .recipe_sources import RecipeSource,get_recipe_source,SOURCE
from .recipe_chat import CHAT_PROMPT_VERSION,parse,chooser,understood,matched,prefer
from .recipe_translate import translate,FAILED_NOTE
from .synonyms import canonical
from .preferences import catalog_key, annotate, features
from .rating_store import profile_for, rating_for, save_rating, key_for

router=APIRouter(prefix="/api/v1")

def restrictions_for(s,uid,member_ids=None):
    existing=set(s.scalars(select(FamilyMember.id).where(FamilyMember.user_id==uid)))
    if member_ids and not set(member_ids)<=existing: invalid("成員不存在或不可存取")
    q=select(MemberFoodRestriction).join(FamilyMember,FamilyMember.id==MemberFoodRestriction.member_id).where(FamilyMember.user_id==uid)
    if member_ids: q=q.where(MemberFoodRestriction.member_id.in_(member_ids))
    return [{"kind":r.kind,"name":r.name} for r in s.scalars(q.order_by(MemberFoodRestriction.id))]

def snapshot(s,uid,data,today):
    foods=[{"id":r.id,"name":r.name,"expiry_date":r.expiry_date}
           for r in remaining_batches(s,uid,include_expired=False,today=today)
           if r.expiry_date is not None]
    tools=[{"id":r.id,"name":r.name} for r in s.scalars(select(Kitchenware)
           .where(Kitchenware.active.is_(True)).order_by(Kitchenware.id).with_for_update(read=True,of=Kitchenware))]
    owned_tool_ids=set(s.scalars(select(UserKitchenware.kitchenware_id).where(UserKitchenware.user_id==uid)))
    for key,rows in (("ingredient_ids",foods),("kitchenware_ids",tools)):
        if key in data and not set(data[key])<={r["id"] for r in rows}: invalid(key+" 包含不可使用項目")
    selected_foods=[r for r in foods if "ingredient_ids" not in data or r["id"] in data["ingredient_ids"]]
    return (selected_foods,tools,owned_tool_ids,restrictions_for(s,uid,data.get("member_ids")))

def save_recipe(s,uid,rec_id,recipe):
    row=Recipe(user_id=uid,recommendation_id=rec_id,base_servings=recipe.get("base_servings"),preference_key=recipe.get("preference_key"),
        preference_features=recipe.get("preference_features"),**{k:recipe[k] for k in
        ("title","image_url","servings","minutes","difficulty","warnings")})
    s.add(row);s.flush()
    s.add_all([RecipeIngredient(user_id=uid,recipe_id=row.id,**i) for i in recipe["ingredients"]])
    s.add_all([RecipeStep(recipe_id=row.id,step_no=n,instruction=t) for n,t in enumerate(recipe["steps"],1)])
    s.add_all([RecipeKitchenware(recipe_id=row.id,kitchenware_id=i) for i in recipe["tool_ids"]])
    s.flush()
    # 與 GET /recipes/{id} 共用 details()，確保推薦與詳細回應欄位一致（含 missing_kitchenware）。
    return details(s,row)

# 先由程式挑出的候選數量上限；再交給 LLM 從中選 count 道。
CANDIDATE_LIMIT=12

def catalog_row(r):
    return {"title":r.title,"difficulty":r.difficulty,"minutes":r.minutes,"servings":r.servings,"ingredients":r.ingredients,
            "steps":r.steps,"required_kitchenware":r.required_kitchenware,"tags":r.tags,
            "catalog_source":r.source,"external_id":r.external_id,"cuisine_tag":r.cuisine_tag,"catalog_id":r.id}

def catalog_rows(s):
    return [catalog_row(r) for r in s.scalars(select(RecipeCatalog).order_by(RecipeCatalog.id))]


def candidates_for(s,uid,data,today,external_rows,wish=None):
    """程式篩候選：資料庫＋外部食譜 →（對話推薦時先依 wish 篩）→ 忌口／過敏／難度檢查 → 依「食材 → 廚具 → 即期」排序，
    取前 CANDIDATE_LIMIT 道。對話推薦：指名的菜不要求有庫存食材；同組內命中較多關鍵字與口味的排前面。"""
    foods,tools,owned_tool_ids,restrictions=snapshot(s,uid,data,today)
    rows=catalog_rows(s)+list(external_rows)
    if wish is not None: rows=chooser(wish)(rows)
    valid=catalog_recipes(rows,data,foods,tools,restrictions,require_stock=wish is None)
    profile=profile_for(s,uid)
    valid=[annotate(r,profile) for r in valid]
    order=None if wish is None else lambda r:prefer(r,wish)
    return finish(valid,{**data,"count":CANDIDATE_LIMIT},foods,owned_tool_ids,today,order),foods

def recipe_key(r):
    return r.get("preference_key") or (r.get("source"),r.get("source_url"),r.get("original_title",r["title"]))

def ranked_by(model):
    """回應的 ranked_by：本機 LLM 排序為 "ai"；沒設定、失敗而改用規則排序為 "rule"。"""
    return "rule" if model==RULE_MODEL else "ai"

def use_external(restrictions):
    """有任何飲食限制（過敏、忌口、不喜歡）時不查外部食譜，只用自家食譜資料庫：
    限制是自由輸入，英文食材名稱對不到中文（例：過敏「豬肉」擋不到 Bacon），英文關鍵字也只涵蓋 11 類過敏原。"""
    return not restrictions

def refresh(picks,fresh,left):
    """LLM／翻譯等待後：改用重新檢查的食譜（庫存、可用性、廚具提醒都是最新），只沿用翻譯；
    理由用最新庫存（left＝days_left）重新產生。已不在候選裡的菜（例如食材剛用完）直接略過。"""
    by_key={recipe_key(r):r for r in fresh}
    out=[]
    for r in picks:
        f=by_key.get(recipe_key(r))
        if f is None: continue
        extra=[FAILED_NOTE] if FAILED_NOTE in r["warnings"] else []
        out.append({**f,"title":r["title"],"steps":r["steps"],"warnings":[*f["warnings"],*extra],"reason":rule_reason(f,left),
                    **({"original_title":r["original_title"]} if "original_title" in r else {})})
    return by_group(out)   # 重新檢查後組別可能改變（例如食材剛用完），再照四組排一次

@router.post("/recipes/recommendations",operation_id="post_recipes_recommendations")
def recommend(body:RecipeRequest,claims:Member,
              llm:LLMClient|None=Depends(get_llm_client),
              clock:Clock=Depends(get_clock),
              source:RecipeSource|None=Depends(get_recipe_source)):
    """今日推薦：程式先挑候選 → 地端 LLM（Qwen）排順序 → 失敗時用程式分數排序。理由一律由程式產生。"""
    data=request_data(body)
    with authorized(claims) as (s,u,_):
        foods,_,_,restrictions=snapshot(s,u.id,data,clock.today())   # 先驗證 ID，並取得庫存名稱給外部搜尋
    items,_=run(claims,data,llm,clock,general_external(source,foods,restrictions))
    return ok(items)

def request_data(body,exclude=None):
    data=body.model_dump(exclude_none=True,exclude=exclude)
    # 不再有「主要食材」：為相容仍接受此欄位，但完全忽略（不過濾、不排序、不傳給 AI、不記錄）。
    data.pop("primary_ingredient_id",None)
    if data.get("member_ids")==[]: data.pop("member_ids")
    return data

def general_external(source,foods,restrictions):
    # 外部查詢與 LLM 都不在資料庫交易裡等待。外部只送食材名稱，不送任何使用者資料。
    return source.search([f["name"] for f in foods]) if source is not None and use_external(restrictions) else []

def run(claims,data,llm,clock,external,wish=None,version=PROMPT_VERSION,extra=lambda r:""):
    """候選 → LLM 排序 → 翻譯 → 重新檢查 → 存檔；回傳 (回應列, 模型名稱)。extra(r) 會接在理由後面（不存資料庫）。"""
    with authorized(claims) as (s,u,_):
        today=clock.today()
        candidates,foods=candidates_for(s,u.id,data,today,external,wish)
    picks,model=choose(llm,candidates,foods,today,data,data["count"])
    picks=[translate(llm,r) if r.get("needs_translation") else r for r in picks]
    # 重新取得憑證、庫存、限制，避免等待 LLM 期間資料已變更：只保留仍在候選裡的菜。
    with authorized(claims) as (s,u,_):
        today=clock.today()
        fresh,fresh_foods=candidates_for(s,u.id,data,today,external,wish)
        final=refresh(picks,fresh,days_left(fresh_foods,today))
        saved=store_rows(s,u.id,data,model,version if model!=RULE_MODEL else CATALOG_VERSION,final)
        return [{**row,"reason":r["reason"]+extra(r),"source":r.get("source"),"source_url":r.get("source_url"),
                 "ranked_by":ranked_by(model)} for row,r in zip(saved,final)],model

GATE_NOTE="家中有過敏／忌口設定，為了安全沒有搜尋外部食譜"

@router.post("/recipes/chat",operation_id="post_recipes_chat")
def chat(body:ChatRequest,claims:Member,
         llm:LLMClient|None=Depends(get_llm_client),
         clock:Clock=Depends(get_clock),
         source:RecipeSource|None=Depends(get_recipe_source)):
    """對話推薦：描述想煮什麼 → 本機 Qwen 解析成關鍵字 → 先找食譜庫，不夠且沒有任何飲食限制時再依菜名找 TheMealDB。
    回覆一律是食譜清單（Qwen 不回自由文字）；解析失敗或都找不到時改用一般推薦，並在 note 說明。"""
    data=request_data(body,exclude={"message","history"})   # 描述只給本機 Qwen，不存進資料庫
    with authorized(claims) as (s,u,_):
        foods,_,_,restrictions=snapshot(s,u.id,data,clock.today())
    def reply(items,model,said,note):
        return ok({"recipes":items,"understood":said,"note":note,"ranked_by":ranked_by(model)})
    wish=parse(llm,body.message,body.history)
    if wish is None:   # 連解析都失敗：一般推薦也不再等 LLM，橫幅與 note 一致顯示「依規則」
        return reply(*run(claims,data,None,clock,general_external(source,foods,restrictions)),"","AI 暫時無法使用，以下是一般推薦")
    said=understood(wish)
    with authorized(claims) as (s,u,_):
        hits,_=candidates_for(s,u.id,data,clock.today(),[],wish)
    external=[];blocked=False
    if len(hits)<data["count"] and wish.keywords_en and source is not None:
        if use_external(restrictions): external=source.search_names(wish.keywords_en)   # 1A：任何限制都不查外部
        else: blocked=True
    if external and not hits:
        with authorized(claims) as (s,u,_):
            hits,_=candidates_for(s,u.id,data,clock.today(),external,wish)
    if not hits:
        miss=f"找不到符合「{said}」的食譜，以下是一般推薦" if said else "找不到符合的食譜，以下是一般推薦"
        items,model=run(claims,data,llm,clock,general_external(source,foods,restrictions))
        return reply(items,model,said,f"{GATE_NOTE}；{miss}" if blocked else miss)
    def extra(r):
        words=[] if r.get("source")==SOURCE else matched(r,wish)
        return "；符合："+"、".join(words) if words else ""
    items,model=run(claims,data,llm,clock,external,wish,CHAT_PROMPT_VERSION,extra)
    n_ext=sum(r["source"]==SOURCE for r in items)
    note=(f"食譜庫不夠，另從外部食譜補 {n_ext} 道" if n_ext else GATE_NOTE if blocked
          else f"從你的食譜庫找到 {len(items)} 道")
    if wish.max_minutes is not None and any(r.get("minutes") is None for r in items): note+="；部分食譜未標示時間"
    return reply(items,model,said,note)

def finish(valid,data,foods,owned_tool_ids,today,prefer=None):
    """補缺廚具提醒，再依「食材 → 廚具」四組排序，取前 data["count"] 道。
    prefer(r) 有給時（對話推薦的排序鍵，小的在前），同組內依它排序；相同時維持規則順序。"""
    selected=data.get("kitchenware_ids")
    valid=[kitchenware_note(r,owned_tool_ids,selected) for r in valid]
    usable=usable_tools(owned_tool_ids,selected)
    # 標上組別，讓 LLM 重排後仍能依四組排序（llm_rerank.choose、refresh）。
    out=[{**r,"group":rank_group(r,usable)} for r in rank_recipes(valid,{**data,"count":len(valid)},foods,today,usable)]
    out=sorted(out,key=lambda r:(r["group"],prefer(r) if prefer else (),-r.get("preference_score",0)))
    return out[:data["count"]]

def store_rows(s,uid,data,model,version,final):
    rec=Recommendation(user_id=uid,request_json=data,model=model,prompt_version=version,
                       status="success" if final else "empty")
    s.add(rec);s.flush()
    return [save_recipe(s,uid,rec.id,r) for r in final]

def owned_recipe(s,uid,ident,lock=False):
    q=select(Recipe).where(Recipe.id==ident,Recipe.user_id==uid)
    r=s.scalar(q.with_for_update() if lock else q)
    if r is None: fail(404,"NOT_FOUND","食譜不存在或不可存取")
    return r

@router.get("/recipe-catalog",operation_id="get_recipe_catalog")
def catalog(claims:Member, cuisine: str|None = None, limit: int = Query(100, ge=1, le=200),
            offset: int = Query(0, ge=0), q: str|None = Query(None,max_length=80)):
    """讀取共用食譜並附上登入會員星等；支援分頁、菜名搜尋。"""
    with authorized(claims) as (s,u,_):
        stmt=select(RecipeCatalog).order_by(RecipeCatalog.id)
        if cuisine: stmt=stmt.where(RecipeCatalog.cuisine_tag==cuisine)
        if q:
            if "\x00" in q: invalid("q 不合法")
            stmt=stmt.where(func.strpos(func.lower(RecipeCatalog.title),q.lower())>0)
        profile=profile_for(s,u.id)
        rows=s.scalars(stmt.offset(offset).limit(limit))
        result=[]
        for r in rows:
            key=catalog_key({"source":r.source,"external_id":r.external_id})
            result.append({"id":r.id,"title":r.title,"cuisine_tag":r.cuisine_tag,"tags":r.tags,
                "ingredients":r.ingredients,"steps":r.steps,"source_text":r.source_text,
                "required_kitchenware":r.required_kitchenware,"servings":r.servings,"minutes":r.minutes,
                "difficulty":r.difficulty,"source":r.source,"source_url":r.source_url,"source_license":r.source_license,
                "preference_key":key,"rating":profile.stars.get(key)})
        return ok(result)

@router.put("/recipe-catalog/{id}/rating",operation_id="put_recipe_catalog_rating")
def rate_catalog(id:Ident,body:RecipeRatingInput,claims:Member):
    with authorized(claims) as (s,u,_):
        r=s.get(RecipeCatalog,id)
        if r is None: fail(404,"NOT_FOUND","食譜不存在")
        key=catalog_key({"source":r.source,"external_id":r.external_id})
        old=rating_for(s,u.id,key)
        if old:
            row=owned_recipe(s,u.id,old.recipe_id)
            return ok(save_rating(s,row,body.stars,[]))
        # 評價是個人口味，不代表已煮過；不修改庫存，也不受目前庫存/忌口篩選限制。
        foods,tools,_,_=snapshot(s,u.id,{},today_tw())
        raw=catalog_row(r)
        data={"servings":r.servings,"difficulty":"all","exclude_dislikes":False,"allow_missing":True}
        candidates=catalog_recipes([raw],data,foods,tools,[],require_stock=False)
        if not candidates: invalid("食譜內容不完整，無法保存評價快照")
        saved=save_recipe(s,u.id,None,candidates[0])
        row=owned_recipe(s,u.id,saved["id"])
        return ok(save_rating(s,row,body.stars,saved["ingredients"]))

def details(s,row):
    # 「適量」保存原始數字，但回應 quantity 為 null，畫面只顯示「適量」。
    ingredients=[{"ingredient_id":r.ingredient_id,"name":r.name,"quantity":None if r.unit==TO_TASTE else float(r.quantity),
                  "unit":r.unit,"available":r.available}
                 for r in s.scalars(select(RecipeIngredient).where(RecipeIngredient.user_id==row.user_id,
                    RecipeIngredient.recipe_id==row.id).order_by(RecipeIngredient.id))]
    steps=list(s.scalars(select(RecipeStep.instruction).where(RecipeStep.recipe_id==row.id).order_by(RecipeStep.step_no)))
    tool_rows=list(s.execute(select(Kitchenware.id,Kitchenware.name).join(RecipeKitchenware,RecipeKitchenware.kitchenware_id==Kitchenware.id)
                        .where(RecipeKitchenware.recipe_id==row.id).order_by(Kitchenware.id)))
    owned=set(s.scalars(select(UserKitchenware.kitchenware_id).where(UserKitchenware.user_id==row.user_id)))
    # 可用廚具＝擁有且在推薦時勾選（沒勾選＝擁有的全部）；推薦與詳細都用推薦當時的勾選，結果一致。
    request=s.scalar(select(Recommendation.request_json).where(Recommendation.id==row.recommendation_id)) if row.recommendation_id else None
    usable=usable_tools(owned,(request or {}).get("kitchenware_ids"))
    tools=[name for _,name in tool_rows]
    missing_tools=[name for ident,name in tool_rows if ident not in usable]
    out={k:getattr(row,k) for k in ("id","title","image_url","servings","base_servings","difficulty")}
    if row.minutes is not None: out["minutes"]=row.minutes
    key=key_for(row)
    rating=rating_for(s,row.user_id,key)
    return {**out,"preference_key":key,"rating":rating.stars if rating else None,"missing_ingredients":missing_ingredients(ingredients),"ingredients":ingredients,"steps":steps,"required_kitchenware":tools,
            "missing_kitchenware":missing_tools,"warnings":row.warnings or []}

# 固定路由必須先於 /recipes/{id}。
@router.get("/recipes/history",operation_id="get_recipes_history")
def history(claims:Member):
    with authorized(claims) as (s,u,_):
        # 評價料理按最新評價排序，每道一筆。已完成紀錄仍保留每次料理；
        # 與已評價的同一道菜重疊時，合併成一張日記卡並標示是否煮過。
        ratings=list(s.scalars(select(RecipeRating).where(RecipeRating.user_id==u.id)
                    .order_by(RecipeRating.updated_at.desc(),RecipeRating.preference_key)))
        completed=list(s.scalars(select(Recipe).join(CookingHistory,
            (CookingHistory.recipe_id==Recipe.id)&(CookingHistory.user_id==Recipe.user_id))
            .where(Recipe.user_id==u.id).order_by(CookingHistory.created_at.desc(),CookingHistory.id.desc())))
        cooked_counts=Counter(key_for(r) for r in completed)
        rated_keys={r.preference_key for r in ratings}
        result=[{**details(s,owned_recipe(s,u.id,r.recipe_id)),"cooked":r.preference_key in cooked_counts,"cooked_count":cooked_counts[r.preference_key]}
                for r in ratings]
        result.extend({**details(s,r),"cooked":True} for r in completed if key_for(r) not in rated_keys)
        return ok(result)

@router.put("/recipes/{id}/rating",operation_id="put_recipe_rating")
def rate_recipe(id:Ident,body:RecipeRatingInput,claims:Member):
    with authorized(claims) as (s,u,_):
        row=owned_recipe(s,u.id,id)
        return ok(save_rating(s,row,body.stars,details(s,row)["ingredients"]))

@router.get("/recipes/{id}",operation_id="get_recipes_id")
def detail(id:Ident,claims:Member):
    with authorized(claims) as (s,u,_): return ok(details(s,owned_recipe(s,u.id,id)))

@router.post("/recipes/{id}/complete",operation_id="post_recipes_id_complete")
def complete(id:Ident,body:CompleteRecipe,claims:Member):
    req=body.request_id;changes,h=completion_hash(body,id)
    with authorized(claims) as (s,u,_):
        old=s.scalar(select(CookingHistory).where(CookingHistory.user_id==u.id,CookingHistory.request_id==req).with_for_update())
        if old:
            if old.request_hash!=h: fail(409,"CONFLICT","request_id 已使用，內容不同")
            return ok(old.result_json)
        recipe=details(s,owned_recipe(s,u.id,id,True))
        restrictions=restrictions_for(s,u.id)
        names={canonical(r["name"]) for r in recipe["ingredients"]}
        if conflict([r["name"] for r in recipe["ingredients"]]+[recipe["title"],*recipe["steps"]],restrictions,{"allergen"}):
            invalid("食譜可能含家庭過敏食材，不能完成料理")
        today=today_tw();rows=[]
        # 全部檢查通過後才寫入，並依 ID 鎖定，任一失敗交易回滾。
        for ident in sorted(changes):
            food=owned(s,u.id,ident,True)
            if canonical(food.name) not in names or food.stock_status!="remaining" or food.expiry_date is None or food.expiry_date<today:
                invalid("食材不在食譜、已用完、已過期或效期未確認")
            if conflict([food.name],restrictions,{"allergen"}): invalid("含家庭過敏食材")
            rows.append(food)
        cooking=CookingHistory(user_id=u.id,recipe_id=id,request_id=req,request_hash=h,result_json={})
        s.add(cooking);s.flush()
        for food in rows:
            new=changes[food.id]
            change_stock_status(s,food,new,cooking_id=cooking.id,log_noop=True)
        s.flush()
        cats=cat_map(s,u.id,[r.id for r in rows])
        for r in rows: s.refresh(r)
        result={"cooking_id":cooking.id,"updated_ingredients":[serialize(r,cats[r.id],today) for r in rows]}
        cooking.result_json=result
        return ok(result)
