"""API-036～039：真實 LLM 推薦、會員食譜、交易式完成與料理日記。"""
from fastapi import APIRouter, Query
from sqlalchemy import select,text
from pydantic import ValidationError
from .auth import ok
from .security import authorized,invalid,fail,now
from .ingredients import Member,Ident,owned,cat_map,serialize
from .inventory_rules import today_tw
from .models import (Ingredient,Kitchenware,UserKitchenware,FamilyMember,MemberFoodRestriction,
    Recommendation,Recipe,RecipeIngredient,RecipeStep,RecipeKitchenware,CookingHistory,RecipeCatalog)
from .recipe_schemas import RecipeRequest,CompleteRecipe
from .recipe_rules import (SYSTEM,PROMPT_VERSION,norm,conflict,validate_candidate,rank_recipes,completion_hash,missing_ingredients,usable_tools,kitchenware_note,
    catalog_recipes,CATALOG_MODEL,CATALOG_VERSION)
from . import ai_provider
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
           for r in s.scalars(select(Ingredient).where(Ingredient.user_id==uid,
               Ingredient.deleted_at.is_(None),Ingredient.stock_status=="remaining",
               Ingredient.expiry_date>=today).order_by(Ingredient.expiry_date,Ingredient.id))]
    tools=[{"id":r.id,"name":r.name} for r in s.scalars(select(Kitchenware)
           .where(Kitchenware.active.is_(True)).order_by(Kitchenware.id).with_for_update(read=True,of=Kitchenware))]
    owned_tool_ids=set(s.scalars(select(UserKitchenware.kitchenware_id).where(UserKitchenware.user_id==uid)))
    for key,rows in (("ingredient_ids",foods),("kitchenware_ids",tools)):
        if key in data and not set(data[key])<={r["id"] for r in rows}: invalid(key+" 包含不可使用項目")
    selected_foods=[r for r in foods if "ingredient_ids" not in data or r["id"] in data["ingredient_ids"]]
    return (selected_foods,tools,owned_tool_ids,restrictions_for(s,uid,data.get("member_ids")))

def save_recipe(s,uid,rec_id,recipe):
    row=Recipe(user_id=uid,recommendation_id=rec_id,**{k:recipe[k] for k in
        ("title","image_url","servings","minutes","difficulty","warnings")})
    s.add(row);s.flush()
    s.add_all([RecipeIngredient(user_id=uid,recipe_id=row.id,**i) for i in recipe["ingredients"]])
    s.add_all([RecipeStep(recipe_id=row.id,step_no=n,instruction=t) for n,t in enumerate(recipe["steps"],1)])
    s.add_all([RecipeKitchenware(recipe_id=row.id,kitchenware_id=i) for i in recipe["tool_ids"]])
    s.flush()
    # 與 GET /recipes/{id} 共用 details()，確保推薦與詳細回應欄位一致（含 missing_kitchenware）。
    return details(s,row)

@router.post("/recipes/recommendations",operation_id="post_recipes_recommendations")
def recommend(body:RecipeRequest,claims:Member):
    from datetime import timedelta
    data=body.model_dump(exclude_none=True)
    # 不再有「主要食材」：為相容仍接受此欄位，但完全忽略（不過濾、不排序、不傳給 AI、不記錄）。
    data.pop("primary_ingredient_id",None)
    if data.get("member_ids")==[]: data.pop("member_ids")
    today=today_tw()
    if not ai_provider.configured():
        return recommend_from_catalog(claims,data)
    with authorized(claims) as (s,u,_):
        foods,tools,owned_tool_ids,restrictions=snapshot(s,u.id,data,today)
    # 不持有資料庫交易等待外部模型。只傳必要的食材/廚具/限制，不傳人名或帳密。
    context={k:v for k,v in data.items() if not k.endswith("_ids")}
    context.update(ingredients=[{"name":r["name"],"expiring":r["expiry_date"]<=today+timedelta(days=3)} for r in foods],
                   selected_kitchenware_ids=data.get("kitchenware_ids") or [],
                   kitchenware=[{**r,"owned":r["id"] in owned_tool_ids} for r in tools],restrictions=restrictions)
    response,model=ai_provider.generate(SYSTEM,context)
    if set(response)!={"recipes"} or not isinstance(response["recipes"],list) or len(response["recipes"])>20:
        ai_provider.unavailable()
    # 重新取得憑證、庫存、限制及廚具狀態，避免模型等待期間資料已變更。
    with authorized(claims) as (s,u,_):
        today=today_tw()
        foods,tools,owned_tool_ids,restrictions=snapshot(s,u.id,data,today)
        valid=[];malformed=0
        for raw in response["recipes"]:
            try: recipe=validate_candidate(raw,data,foods,tools,restrictions)
            except (ValidationError,ValueError,OverflowError): malformed+=1;continue
            if recipe is not None: valid.append(recipe)
        if response["recipes"] and malformed==len(response["recipes"]): ai_provider.unavailable()
        return store(s,u.id,data,model,PROMPT_VERSION,finish(valid,data,foods,owned_tool_ids,today))

def finish(valid,data,foods,owned_tool_ids,today):
    """AI 與 catalog 共用：補缺廚具提醒，再依「食材 → 廚具」四組排序。"""
    selected=data.get("kitchenware_ids")
    valid=[kitchenware_note(r,owned_tool_ids,selected) for r in valid]
    return rank_recipes(valid,data,foods,today,usable_tools(owned_tool_ids,selected))

def store(s,uid,data,model,version,final):
    rec=Recommendation(user_id=uid,request_json=data,model=model,prompt_version=version,
                       status="success" if final else "empty")
    s.add(rec);s.flush()
    return ok([save_recipe(s,uid,rec.id,r) for r in final])

def recommend_from_catalog(claims,data):
    """AI 停用或缺少設定時，改由 recipe_catalog 推薦；驗證、排序與存檔都和 AI 路徑相同。"""
    with authorized(claims) as (s,u,_):
        today=today_tw()
        foods,tools,owned_tool_ids,restrictions=snapshot(s,u.id,data,today)
        rows=[{"title":r.title,"difficulty":r.difficulty,"minutes":r.minutes,"servings":r.servings,"ingredients":r.ingredients,
               "steps":r.steps,"required_kitchenware":r.required_kitchenware,"tags":r.tags}
              for r in s.scalars(select(RecipeCatalog).order_by(RecipeCatalog.id))]
        final=finish(catalog_recipes(rows,data,foods,tools,restrictions),data,foods,owned_tool_ids,today)
        return store(s,u.id,data,CATALOG_MODEL,CATALOG_VERSION,final)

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
    ingredients=[{"ingredient_id":r.ingredient_id,"name":r.name,"quantity":float(r.quantity),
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
    out={k:getattr(row,k) for k in ("id","title","image_url","servings","difficulty")}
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
            if new=="depleted": food.stock_status=new
            food.updated_at=now()  # 使用者剛確認過剩餘／用完，首頁「還有剩嗎？」重新計時
            s.execute(text("INSERT INTO ingredient_usage_logs(user_id,ingredient_id,cooking_id,before_status,after_status) VALUES (:uid,:iid,:cid,'remaining',:after)"),
                {"uid":u.id,"iid":food.id,"cid":cooking.id,"after":new})
        s.flush()
        cats=cat_map(s,u.id,[r.id for r in rows])
        for r in rows: s.refresh(r)
        result={"cooking_id":cooking.id,"updated_ingredients":[serialize(r,cats[r.id],today) for r in rows]}
        cooking.result_json=result
        return ok(result)
