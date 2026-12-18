"""API-036～039：真實 LLM 推薦、會員食譜、交易式完成與料理日記。"""
from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from pydantic import ValidationError
from .auth import ok
from .security import authorized,invalid,fail
from .ingredients import Member,Ident,owned,cat_map,serialize,remaining_batches,change_stock_status
from .inventory_rules import today_tw
from .models import (Kitchenware,UserKitchenware,FamilyMember,MemberFoodRestriction,
    Recommendation,Recipe,RecipeIngredient,RecipeStep,RecipeKitchenware,CookingHistory,RecipeCatalog)
from .recipe_schemas import RecipeRequest,ChatRequest,CompleteRecipe
from .recipe_rules import (norm,conflict,rank_recipes,completion_hash,missing_ingredients,usable_tools,kitchenware_note,
    catalog_recipes,rank_group,by_group,stock_tier,CATALOG_MODEL,CATALOG_VERSION,TO_TASTE)
from .clock import Clock,get_clock
from .llm_client import LLMClient,get_llm_client
from .llm_rerank import choose,rule_reason,days_left,PROMPT_VERSION,RULE_MODEL
from .recipe_sources import RecipeSource,get_recipe_source,is_external
from .recipe_chat import CHAT_PROMPT_VERSION,Wish,parse,chooser,understood,matched,prefer,wants_stock
from .recipe_translate import translate,FAILED_NOTE
from .synonyms import canonical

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
    row=Recipe(user_id=uid,recommendation_id=rec_id,base_servings=recipe.get("base_servings"),**{k:recipe[k] for k in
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

def catalog_rows(s):
    return [{"title":r.title,"difficulty":r.difficulty,"minutes":r.minutes,"servings":r.servings,"ingredients":r.ingredients,
             "steps":r.steps,"required_kitchenware":r.required_kitchenware,"tags":r.tags}
            for r in s.scalars(select(RecipeCatalog).order_by(RecipeCatalog.id))]

def candidates_for(s,uid,data,today,external_rows,wish=None,pad=False):
    """程式篩候選：資料庫＋外部食譜 →（對話推薦時先依 wish 篩）→ 忌口／過敏／難度檢查 → 依「食材分級 → 廚具 → 即期」排序，
    取前 CANDIDATE_LIMIT 道。對話推薦：指名菜或食材時不要求有庫存食材（可能全部要買）；
    同組內命中較多關鍵字與口味的排前面。
    pad：指名的菜不滿 count 道時，用「至少用到一樣庫存」的食譜庫菜補滿（仍套用 avoid 與時間上限），
    補位的菜一律排在指名的菜後面（組別前面加 PAD_GROUP），並標 padding。"""
    foods,tools,owned_tool_ids,restrictions=snapshot(s,uid,data,today)
    rows=catalog_rows(s)+list(external_rows)
    if wish is not None:
        # 「用現有食材」時菜名關鍵字只影響同級排序（prefer），不篩選：實測對話先說「炒飯」再說「用冰箱有的食材」，
        # Qwen 合併歷史後留下「飯」，結果只剩名稱有飯的菜，食材齊全的菜全被篩掉。avoid 與時間上限照樣篩。
        rows=chooser(Wish(avoid=wish.avoid,max_minutes=wish.max_minutes) if wish.use_stock else wish)(rows)
    # 「全部要買」的菜只在使用者指名菜或食材（keywords_zh）時才放行；只說口味、時間或要用現有食材時，至少要用到一樣庫存。
    named=wish is not None and bool(wish.keywords_zh) and not wish.use_stock
    valid=catalog_recipes(rows,data,foods,tools,restrictions,require_stock=not named)
    order=None if wish is None else lambda r:prefer(r,wish)
    out=finish(valid,{**data,"count":CANDIDATE_LIMIT},foods,owned_tool_ids,today,order)
    if pad and named and len(out)<data["count"]:
        limits=chooser(Wish(avoid=wish.avoid,max_minutes=wish.max_minutes))   # 不比對關鍵字，只套 avoid 與時間
        more=finish(catalog_recipes(limits(catalog_rows(s)),data,foods,tools,restrictions),
                    {**data,"count":CANDIDATE_LIMIT},foods,owned_tool_ids,today)
        seen={recipe_key(r) for r in out}
        out+=[{**r,"group":(PAD_GROUP,*r["group"]),"padding":True} for r in more if recipe_key(r) not in seen][:CANDIDATE_LIMIT-len(out)]
    return out,foods

PAD_GROUP=9   # 比任何食材分級都大：補位的菜一定排在指名的菜後面
PAD_REASON="；額外推薦：用現有食材"

def recipe_key(r):
    return (r.get("source"),r.get("source_url"),r.get("original_title",r["title"]))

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
    return by_group(out)   # 重新檢查後組別可能改變（例如食材剛用完），再照分級排一次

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

def run(claims,data,llm,clock,external,wish=None,version=PROMPT_VERSION,extra=lambda r:"",pad=False):
    """候選 → LLM 排序 → 翻譯 → 重新檢查 → 存檔；回傳 (回應列, 模型名稱)。extra(r) 會接在理由後面（不存資料庫）。"""
    with authorized(claims) as (s,u,_):
        today=clock.today()
        candidates,foods=candidates_for(s,u.id,data,today,external,wish,pad)
    picks,model=choose(llm,candidates,foods,today,data,data["count"])
    picks=[translate(llm,r) if r.get("needs_translation") else r for r in picks]
    # 重新取得憑證、庫存、限制，避免等待 LLM 期間資料已變更：只保留仍在候選裡的菜。
    with authorized(claims) as (s,u,_):
        today=clock.today()
        fresh,fresh_foods=candidates_for(s,u.id,data,today,external,wish,pad)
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
    """對話推薦：描述想煮什麼 → 本機 Qwen 解析成關鍵字 → 先找食譜庫，不夠且沒有任何飲食限制時再依菜名找外部食譜（TheMealDB／網路食譜）。
    回覆一律是食譜清單（Qwen 不回自由文字）；解析失敗或都找不到時改用一般推薦，並在 note 說明。"""
    data=request_data(body,exclude={"message","history"})   # 描述只給本機 Qwen，不存進資料庫
    data["count"]=CHAT_COUNT   # 使用者要求：對話推薦每次都給 5 道（不夠才上網補）
    with authorized(claims) as (s,u,_):
        foods,_,_,restrictions=snapshot(s,u.id,data,clock.today())
    def reply(items,model,said,note):
        return ok({"recipes":items,"understood":said,"note":note,"ranked_by":ranked_by(model)})
    wish=parse(llm,body.message,body.history)
    if wish is None and wants_stock(Wish(),body.message): wish=Wish()   # Qwen 失敗但明說要用現有食材：照樣走現有食材流程
    if wish is None:   # 連解析都失敗：一般推薦也不再等 LLM，橫幅與 note 一致顯示「依規則」
        return reply(*run(claims,data,None,clock,general_external(source,foods,restrictions)),"","AI 暫時無法使用，以下是一般推薦")
    wish.use_stock=wants_stock(wish,body.message)
    said=understood(wish)
    if wish.use_stock:
        items,model,note=from_stock(claims,data,llm,clock,source,foods,restrictions,wish)
        return reply(items,model,said,note)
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
        if r.get("padding"): return PAD_REASON
        words=[] if is_external(r) else matched(r,wish)
        return "；符合："+"、".join(words) if words else ""
    # 指名的菜（食譜庫＋外部）不滿 5 道時，用現有食材能做的菜補滿（見 candidates_for 的 pad）
    items,model=run(claims,data,llm,clock,external,wish,CHAT_PROMPT_VERSION,extra,pad=True)
    n_ext=sum(is_external(r) for r in items)
    n_pad=sum(r["reason"].endswith(PAD_REASON) for r in items)
    note=(f"食譜庫不夠，另從外部食譜補 {n_ext} 道" if n_ext else GATE_NOTE if blocked
          else f"從你的食譜庫找到 {len(items)-n_pad} 道")
    if n_pad: note+=f"；符合的只有 {len(items)-n_pad} 道，另外補 {n_pad} 道用現有食材的推薦"
    if wish.max_minutes is not None and any(r.get("minutes") is None for r in items): note+="；部分食譜未標示時間"
    return reply(items,model,said,note)

CHAT_COUNT=5
# 食材分級（recipe_rules.stock_tier）的說明文字；0～2 級會出現在「用現有食材」的結果。
TIER_TEXT=("不用另外買","只需補買少量食材","需要補買較多食材","食材都要另外買")

def tier_note(items):
    """依最終結果統計各級道數，例如「3 道不用另外買、2 道只需補買少量食材（其中 2 道從網路找到）」。"""
    counts=[0]*len(TIER_TEXT)
    for r in items: counts[stock_tier(r)]+=1
    text="、".join(f"{n} 道{TIER_TEXT[i]}" for i,n in enumerate(counts) if n)
    web=sum(is_external(r) for r in items)
    return text+(f"（其中 {web} 道從網路找到）" if web else "")

def from_stock(claims,data,llm,clock,source,foods,restrictions,wish):
    """「用現有食材做菜」：只考慮至少用到一樣庫存的菜，依食材分級排序（全部有庫存 → 至少一半 → 不到一半）。
    先用食譜庫；食譜庫裡「至少一半食材有庫存」的菜湊不滿 count 道時，才用庫存食材上網找來補（有飲食限制時不上網）。
    同一級裡食譜庫優先。回傳 (回應列, 模型名稱, note)。"""
    if not foods: return [],RULE_MODEL,"目前沒有可用的庫存食材（要已確認效期且未過期），請先到食材管理新增"
    with authorized(claims) as (s,u,_):
        own,_=candidates_for(s,u.id,data,clock.today(),[],wish)
    good=sum(r["group"][0]<=1 for r in own)
    external=[];gate=""
    if good<data["count"]:
        if not use_external(restrictions): gate=f"；{GATE_NOTE}"
        elif source is not None: external=source.search([f["name"] for f in foods])
    extra=lambda r:"；符合："+"、".join(matched(r,wish)) if not is_external(r) and matched(r,wish) else ""
    items,model=run(claims,data,llm,clock,external,wish,CHAT_PROMPT_VERSION,extra)
    if not items:
        return items,model,"找不到能用現有食材做的菜（若沒勾「允許推薦缺少的食材」，可以勾選後再試）"+gate
    return items,model,"用現有食材："+tier_note(items)+gate

def finish(valid,data,foods,owned_tool_ids,today,prefer=None):
    """補缺廚具提醒，再依「食材分級 → 廚具」排序，取前 data["count"] 道。
    prefer(r) 有給時（對話推薦的排序鍵，小的在前），同組內依它排序；相同時維持規則順序。"""
    selected=data.get("kitchenware_ids")
    valid=[kitchenware_note(r,owned_tool_ids,selected) for r in valid]
    usable=usable_tools(owned_tool_ids,selected)
    # 標上組別，讓 LLM 重排後仍能依分級排序（llm_rerank.choose、refresh）。
    out=[{**r,"group":rank_group(r,usable)} for r in rank_recipes(valid,{**data,"count":len(valid)},foods,today,usable)]
    if prefer is not None: out=sorted(out,key=lambda r:(r["group"],prefer(r)))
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
def catalog(claims:Member, cuisine: str|None = None, limit: int = Query(100, ge=1, le=200)):
    """讀取不綁定會員的匯入食譜，供推薦器與練習頁使用。"""
    with authorized(claims) as (s,_,_):
        q=select(RecipeCatalog).order_by(RecipeCatalog.id)
        if cuisine: q=q.where(RecipeCatalog.cuisine_tag==cuisine)
        rows=s.scalars(q.limit(limit))
        return ok([{"id":r.id,"title":r.title,"cuisine_tag":r.cuisine_tag,"tags":r.tags,
                    "ingredients":r.ingredients,"steps":r.steps,"source_text":r.source_text,
                    "required_kitchenware":r.required_kitchenware,
                    "servings":r.servings,"minutes":r.minutes,"difficulty":r.difficulty,
                    "source":r.source,"source_url":r.source_url,"source_license":r.source_license} for r in rows])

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
    return {**out,"missing_ingredients":missing_ingredients(ingredients),"ingredients":ingredients,"steps":steps,"required_kitchenware":tools,
            "missing_kitchenware":missing_tools,"warnings":row.warnings or []}

# 固定路由必須先於 /recipes/{id}。
@router.get("/recipes/history",operation_id="get_recipes_history")
def history(claims:Member):
    with authorized(claims) as (s,u,_):
        rows=s.scalars(select(Recipe).join(CookingHistory,
            (CookingHistory.recipe_id==Recipe.id)&(CookingHistory.user_id==Recipe.user_id))
            .where(Recipe.user_id==u.id).order_by(CookingHistory.created_at.desc(),CookingHistory.id.desc()))
        result=[];cache={}
        for r in rows:
            if r.id not in cache: cache[r.id]=details(s,r)
            result.append(cache[r.id])
        return ok(result)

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
