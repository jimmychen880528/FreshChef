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
from .recipe_rules import (is_staple,is_aromatic,norm,conflict,rank_recipes,completion_hash,missing_ingredients,usable_tools,kitchenware_note,
    catalog_recipes,rank_group,by_group,spread,CATALOG_MODEL,CATALOG_VERSION,TO_TASTE,catalog_note)
from .clock import Clock,get_clock
from .llm_client import LLMClient,get_llm_client
from .llm_rerank import choose,rule_reason,days_left,PROMPT_VERSION,RULE_MODEL
from .recipe_sources import RecipeSource,get_recipe_source,SOURCE
from .web_recipes import WebSource,get_web_recipe_source,fits,SOURCE as WEB_SOURCE,NOTE as WEB_NOTE
from .recipe_library import save_web_recipes
from .preferences import PreferenceReader,get_preference_reader,dish_key
from .chat_settings import asks_settings,settings,describe
from .recipe_chat import CHAT_PROMPT_VERSION,parse,rule_wish,chooser,understood,matched,prefer,hit,is_food,repair,Wish,DISH_FORMS,stock_only,without_stock_words,amounts,without_amounts,asked_stock,FILLER
from .recipe_translate import translate,FAILED_NOTE
from .synonyms import canonical,same_food,substitute
from . import diets
from .preferences import catalog_key, annotate, features
from .rating_store import profile_for, rating_for, save_rating, key_for

router=APIRouter(prefix="/api/v1")

def restrictions_for(s,uid,member_ids=None):
    existing=set(s.scalars(select(FamilyMember.id).where(FamilyMember.user_id==uid)))
    if member_ids and not set(member_ids)<=existing: invalid("成員不存在或不可存取")
    q=select(MemberFoodRestriction).join(FamilyMember,FamilyMember.id==MemberFoodRestriction.member_id).where(FamilyMember.user_id==uid)
    if member_ids: q=q.where(MemberFoodRestriction.member_id.in_(member_ids))
    return [{"kind":r.kind,"name":r.name} for r in s.scalars(q.order_by(MemberFoodRestriction.id))]

def stock_pool(s,uid,today):
    """推薦可用的庫存批次（有剩、沒過期、有到期日），依到期日排序；勾選食材時只能從這裡選。"""
    return [{"id":r.id,"name":r.name,"expiry_date":r.expiry_date}
            for r in remaining_batches(s,uid,include_expired=False,today=today)
            if r.expiry_date is not None]

def priority_foods(foods,data):
    """這次的主食材：批次 id → 哪一種食材（標準名）。勾選的（或對話裡說的）食材，同一種食材的其他批次也算
    （食譜會連到最早到期的那一批）。沒有勾選時是空的。"""
    ids=set(data.get("ingredient_ids") or ())
    keys={canonical(f["name"]) for f in foods if f["id"] in ids}
    return {f["id"]:canonical(f["name"]) for f in foods if f["id"] in ids or canonical(f["name"]) in keys}

def priority_ids(foods,data):
    return set(priority_foods(foods,data))

def snapshot(s,uid,data,today):
    foods=stock_pool(s,uid,today)
    tools=[{"id":r.id,"name":r.name} for r in s.scalars(select(Kitchenware)
           .where(Kitchenware.active.is_(True)).order_by(Kitchenware.id).with_for_update(read=True,of=Kitchenware))]
    owned_tool_ids=set(s.scalars(select(UserKitchenware.kitchenware_id).where(UserKitchenware.user_id==uid)))
    for key,rows in (("ingredient_ids",foods),("kitchenware_ids",tools)):
        if key in data and not set(data[key])<={r["id"] for r in rows}: invalid(key+" 包含不可使用項目")
    # 可用庫存全部都算有；ingredient_ids 只是「這次想優先用的」（priority_ids），不再限制只能用勾選的。
    return (foods,tools,owned_tool_ids,restrictions_for(s,uid,data.get("member_ids")))

INGREDIENT_COLUMNS=("ingredient_id","name","quantity","unit","available")   # 其他鍵（substitute）只在理由用

def save_recipe(s,uid,rec_id,recipe):
    row=Recipe(user_id=uid,recommendation_id=rec_id,base_servings=recipe.get("base_servings"),preference_key=recipe.get("preference_key"),
        preference_features=recipe.get("preference_features"),**{k:recipe[k] for k in
        ("title","image_url","servings","minutes","difficulty","warnings")})
    s.add(row);s.flush()
    s.add_all([RecipeIngredient(user_id=uid,recipe_id=row.id,**{k:i[k] for k in INGREDIENT_COLUMNS})
               for i in recipe["ingredients"]])
    s.add_all([RecipeStep(recipe_id=row.id,step_no=n,instruction=t) for n,t in enumerate(recipe["steps"],1)])
    s.add_all([RecipeKitchenware(recipe_id=row.id,kitchenware_id=i) for i in recipe["tool_ids"]])
    s.flush()
    # 與 GET /recipes/{id} 共用 details()，確保推薦與詳細回應欄位一致（含 missing_kitchenware）。
    return details(s,row)

# 先由程式挑出的候選數量下限；再交給 LLM 從中選 count 道。要的道數多時，候選至少比道數多 5 道，AI 才有得選。
CANDIDATE_LIMIT=12
def candidate_limit(count): return max(CANDIDATE_LIMIT,count+5)
PAD_NOTE="庫存能做的不夠多，補上這道湊滿道數"
SEEN=2   # group 第一個值：False 一般、True 補足道數、SEEN 已經看過（換一批時排最後）
SEEN_NOTE="沒看過的不夠了，這道剛才推薦過"
def unseen(rows): return sum(r["group"][0]!=SEEN for r in rows)

SAVED_SOURCE="web_library"   # 回應的 source：食譜庫裡的網路食譜（這次沒有上網）

def catalog_row(r):
    return {"title":r.title,"difficulty":r.difficulty,"minutes":r.minutes,"servings":r.servings,"ingredients":r.ingredients,
            "steps":r.steps,"required_kitchenware":r.required_kitchenware,"tags":r.tags,
            "catalog_source":r.source,"external_id":r.external_id,"cuisine_tag":r.cuisine_tag,"catalog_id":r.id,
            **({"source":SAVED_SOURCE,"source_url":r.source_url,"note":WEB_NOTE} if r.source==WEB_SOURCE else
                {"note":catalog_note(r.source,r.source_license,r.tags)})}

def catalog_rows(s):
    return [catalog_row(r) for r in s.scalars(select(RecipeCatalog).order_by(RecipeCatalog.id))]


def candidates_for(s,uid,data,today,external_rows,wish=None,reader=None,pad=True,lead=(),avoid=()):
    """程式篩候選：資料庫＋外部食譜 →（對話推薦時先依 wish 篩）→ 忌口／過敏／難度檢查 → 套用偏好（開關有開才做）
    → 依「偏好 → 食材 → 廚具 → 即期」排序，取前 candidate_limit 道。

    對話推薦：指名的菜不要求有庫存食材；同組內命中較多關鍵字與口味的排前面。
    一般推薦：用得到庫存的菜不到 count 道、又允許缺料時，補「沒有庫存食材」的菜（pad），排在最後並在理由註明（B-M4-2）。
    換一批（exclude_titles）：看過的菜排到最後，沒看過的不夠時才會再出現。
    lead：比其他候選更符合描述的菜（dish_key）；排在最前面，不然缺料時會被食材齊全、但不符合的菜擠掉。"""
    seen={dish_key(t) for t in data.get("exclude_titles") or ()}
    foods,tools,owned_tool_ids,restrictions=snapshot(s,uid,data,today)
    usable={t["name"] for t in tools if t["id"] in usable_tools(owned_tool_ids,data.get("kitchenware_ids"))}
    # 網路食譜一定要做得出來：需要的廚具都在可用廚具裡（完全沒設定廚具時不篩）。
    rows=catalog_rows(s)+[r for r in external_rows if r.get("source")!=WEB_SOURCE or fits(r,usable)]
    if wish is not None: rows=chooser(wish)(rows)
    if avoid: rows=chooser(Wish(avoid=list(avoid)))(rows)   # 找不到想吃的、改用一般推薦時，「不要牛肉」仍然有效
    prefs=preferences_for(s,uid,data,reader)
    order=None if wish is None else lambda r:prefer(r,wish)
    prio=priority_foods(foods,data)
    def pick(require_stock):
        valid=catalog_recipes(rows,data,foods,tools,restrictions,require_stock=require_stock)
        # 勾選（或對話裡說）的是這次的主食材：priority＝用到幾種主食材。用到的菜全部排在其他菜前面（finish 組別鍵第二個值），
        # 同一組裡用到越多種的越前面（組別鍵在四組之後）。
        if prio: valid=[{**r,"priority":len({prio[i["ingredient_id"]] for i in r["ingredients"] if i["ingredient_id"] in prio})} for r in valid]
        if prefs is not None: valid=[prefs.decorate(r) for r in valid if not prefs.hidden(r)]
        return finish(valid,{**data,"count":len(valid)},foods,owned_tool_ids,today,order,prefs)
    out=pick(wish is None)
    if prio:
        # 用到主食材的菜不夠 count 道時，其他菜才補在最後，並在理由說明。
        n=sum(r["priority"]>0 for r in out)
        if n<data["count"]:
            main="、".join(dict.fromkeys(f['name'] for f in foods if f['id'] in set(data['ingredient_ids'])))
            note=f"用到{main}的只有 {n} 道，其餘為其他推薦" if n else f"沒有用到{main}的菜，這是其他推薦"
            out=[r if r["priority"] else {**r,"notes":[*r.get("notes",()),note]} for r in out]
    if lead: out=by_group([{**r,"group":(False,dish_key(r["title"]) not in lead,*r["group"][1:])} for r in out])
    if wish is None and pad and sum(dish_key(r["title"]) not in seen for r in out)<data["count"] and data["allow_missing"]:
        have={dish_key(r["title"]) for r in out}
        out+=[{**r,"group":(True,*r["group"][1:]),"notes":[*r.get("notes",()),PAD_NOTE]}
              for r in pick(False) if dish_key(r["title"]) not in have]
    if seen:
        again=[r for r in out if dish_key(r["title"]) in seen]
        out=[r for r in out if dish_key(r["title"]) not in seen]
        out+=[{**r,"group":(SEEN,*r["group"][1:]),"notes":[*r.get("notes",()),SEEN_NOTE]} for r in again]
    return out[:candidate_limit(data["count"])],foods

def needed_restrictions(gone,lost,restrictions,titles):
    """擋掉 gone 這些菜「需要」的限制：每次挑能說明最多道還沒說明的那一個（同分取設定的先後），直到每道都說明了；照設定的先後回傳。
    例：不喜歡豆腐已經擋掉全部豆腐菜，就不再列出也擋到其中幾道的花生、牛肉。titles(rows,limits)＝只套用 limits 時留下的菜名。"""
    blocks=[(r,gone-titles(lost,[r])) for r in restrictions]
    left=set(gone);out=[]
    while left:
        r,hit=max(blocks,key=lambda b:len(b[1]&left))
        if not hit&left: break   # 剩下的要多個限制一起才擋得掉（單一限制都擋不掉）：不再細分
        out.append(r);left-=hit
    return [r for r in restrictions if r in out]   # 照設定的先後列出

def held_back(s,uid,data,today,external_rows,wish):
    """符合描述、但因為忌口或過敏沒有列出的菜：(道數, 是哪幾項忌口, 完全被擋掉的關鍵字)；沒有就回 None。只用來說明原因，不回傳菜。"""
    foods,tools,_,restrictions=snapshot(s,uid,data,today)
    if not restrictions: return None
    rows=chooser(wish)(catalog_rows(s)+list(external_rows))
    def titles(rows,limits):
        return {r["title"] for r in catalog_recipes(rows,data,foods,tools,limits,require_stock=False)}
    allowed=titles(rows,restrictions);gone=titles(rows,[])-allowed
    if not gone: return None
    lost=[r for r in rows if r["title"] in gone];kept=[r for r in rows if r["title"] in allowed]
    names=[r["name"] for r in needed_restrictions(gone,lost,restrictions,titles)]
    words=[k for k in wish.keywords_zh if any(hit(r,k) for r in lost) and not any(hit(r,k) for r in kept)]
    return len(gone),list(dict.fromkeys(names)),words

RESTRICTION_WORDS={"dislike":"不喜歡{}","avoid":"忌口{}","allergen":"對{}過敏"}

def main_blocked(s,uid,data,today,external_rows):
    """這次的主食材（對話說的或表單勾的）有菜、但被家人的忌口／過敏擋掉的：(主食材名稱, 被擋的道數, 原因)；沒有就回 None。
    原因只說「家人不喜歡豆腐」這類（不說是哪位家人），依擋掉這些菜的限制組成。只用來說明，不回傳菜。"""
    foods,tools,_,restrictions=snapshot(s,uid,data,today)
    prio=priority_foods(foods,data)
    if not prio or not restrictions: return None
    rows=catalog_rows(s)+list(external_rows)
    def titles(rows,limits):
        return {r["title"] for r in catalog_recipes(rows,data,foods,tools,limits,require_stock=False)
                if any(i["ingredient_id"] in prio for i in r["ingredients"])}
    gone=titles(rows,[])-titles(rows,restrictions)
    if not gone: return None
    lost=[r for r in rows if r["title"] in gone]
    by=[(r["kind"],r["name"]) for r in needed_restrictions(gone,lost,restrictions,titles)]
    why="、".join(RESTRICTION_WORDS.get(k,"忌口{}").format(n) for k,n in dict.fromkeys(by))
    ids=set(data.get("ingredient_ids") or ())
    return "、".join(dict.fromkeys(f["name"] for f in foods if f["id"] in ids)),len(gone),f"家人{why}（忌口／過敏設定）"

def unknown_words(s,external_rows,wish):
    """描述裡食譜庫完全沒有的說法（例：麵、清淡）：要告訴使用者這個條件沒有套用。"""
    rows=catalog_rows(s)+list(external_rows)
    return [k for k in [*wish.keywords_zh,*wish.styles] if not any(hit(r,k) for r in rows)]

def preferences_for(s,uid,data,reader):
    """開關沒開（或沒有提供偏好的模組）回 None：完全不套用。"""
    return reader.load(s,uid) if reader is not None and data.get("apply_preferences") else None

def preference_state(data,prefs):
    """給畫面說明用："off" 沒開、"applied" 有套用、"no_data" 有開但還沒有評分或喜歡的菜系。"""
    if not data.get("apply_preferences"): return "off"
    return "no_data" if prefs is None or prefs.empty else "applied"

def recipe_key(r):
    return r.get("preference_key") or (r.get("source"),r.get("source_url"),r.get("original_title",r["title"]))

def ranked_by(model):
    """回應的 ranked_by：LLM 排序為 "ai"；沒設定、失敗而改用規則排序為 "rule"。"""
    return "rule" if model==RULE_MODEL else "ai"

def use_external(restrictions):
    """有任何飲食限制（過敏、忌口、不喜歡）時不查外部食譜，只用自家食譜資料庫：
    限制是自由輸入，英文食材名稱對不到中文（例：過敏「豬肉」擋不到 Bacon），英文關鍵字也只涵蓋 11 類過敏原。"""
    return not restrictions

def refresh(picks,fresh,left,count=0):
    """LLM／翻譯等待後：改用重新檢查的食譜（庫存、可用性、廚具提醒都是最新），只沿用翻譯；
    理由用最新庫存（left＝days_left）重新產生。已不在候選裡的菜（例如食材剛用完）直接略過，
    因此少於 count 道時，從最新候選依規則順序補足（還沒翻譯的外部食譜不補）。"""
    by_key={recipe_key(r):r for r in fresh}
    out=[]
    for r in picks:
        f=by_key.get(recipe_key(r))
        if f is None: continue
        extra=[FAILED_NOTE] if FAILED_NOTE in r["warnings"] else []
        out.append({**f,"title":r["title"],"steps":r["steps"],"warnings":[*f["warnings"],*extra],"reason":rule_reason(f,left),
                    **({"original_title":r["original_title"]} if "original_title" in r else {})})
    chosen={dish_key(r["title"]) for r in out}|{dish_key(r.get("original_title",r["title"])) for r in out}
    spare=[r for r in fresh if dish_key(r["title"]) not in chosen and not r.get("needs_translation")]
    out+=[{**r,"reason":rule_reason(r,left)} for r in spare[:max(0,count-len(out))]]
    return by_group(out)   # 重新檢查後組別可能改變（例如食材剛用完），再照四組排一次

@router.post("/recipes/recommendations",operation_id="post_recipes_recommendations")
def recommend(body:RecipeRequest,claims:Member,
              llm:LLMClient|None=Depends(get_llm_client),
              clock:Clock=Depends(get_clock),
              source:RecipeSource|None=Depends(get_recipe_source),
              web:WebSource|None=Depends(get_web_recipe_source),
              reader:PreferenceReader=Depends(get_preference_reader)):
    """今日推薦：程式先挑候選 → 不夠時 AI 上網找 → LLM（先 Gemini、再本機 Qwen）排順序 → 失敗時用程式分數排序。理由一律由程式產生。"""
    data=request_data(body)
    external=general_external(claims,data,clock,source,web,reader)
    items,_,_=run(claims,data,llm,clock,external,reader=reader)
    save_web_recipes(external)   # 上網找到的存進食譜庫，下次可以直接推薦
    return ok(items)

def request_data(body,exclude=None):
    data=body.model_dump(exclude_none=True,exclude=exclude)
    # 不再有「主要食材」：為相容仍接受此欄位，但完全忽略（不過濾、不排序、不傳給 AI、不記錄）。
    data.pop("primary_ingredient_id",None)
    if data.get("member_ids")==[]: data.pop("member_ids")
    return data

def general_external(claims,data,clock,source,web,reader,avoid=()):
    """一般推薦的外部食譜列。外部查詢與 LLM 都不在資料庫交易裡等待；外部只送食材名稱，不送任何使用者資料。

    TheMealDB：沒有任何飲食限制時才查。網路食譜（A-M4-1）：食譜庫用得到庫存的菜不夠 count 道時才查；
    結果是繁體中文，和食譜庫走同一套忌口檢查，所以有飲食限制時也能用。查詢失敗回空清單，照樣用規則推薦。"""
    with authorized(claims) as (s,u,_):
        foods,_,_,restrictions=snapshot(s,u.id,data,clock.today())   # 先驗證 ID，並取得庫存名稱給外部搜尋
    prio=priority_ids(foods,data)
    names=[f["name"] for f in foods if f["id"] in prio] or [f["name"] for f in foods]   # 有優先食材時用它們找，否則用全部庫存
    rows=list(source.search(names)) if source is not None and use_external(restrictions) else []
    if data.get("diets"): names=[n for n in names if diets.food_ok(n,data["diets"])]
    if web is not None and names:
        with authorized(claims) as (s,u,_):
            enough=unseen(candidates_for(s,u.id,data,clock.today(),rows,reader=reader,pad=False,avoid=avoid)[0])>=data["count"]
        if not enough: rows+=web.search(names)
    return rows

def run(claims,data,llm,clock,external,wish=None,version=PROMPT_VERSION,extra=lambda r:"",reader=None,lead=(),avoid=()):
    """候選 → LLM 排序 → 翻譯 → 重新檢查 → 存檔；回傳 (回應列, 模型名稱, 偏好套用狀態)。extra(r) 會接在理由後面（不存資料庫）。"""
    with authorized(claims) as (s,u,_):
        today=clock.today()
        candidates,foods=candidates_for(s,u.id,data,today,external,wish,reader,lead=lead,avoid=avoid)
    picks,model=choose(llm,candidates,foods,today,data,data["count"])
    picks=[translate(llm,r) if r.get("needs_translation") else r for r in picks]
    # 重新取得憑證、庫存、限制，避免等待 LLM 期間資料已變更：只保留仍在候選裡的菜。
    with authorized(claims) as (s,u,_):
        today=clock.today()
        fresh,fresh_foods=candidates_for(s,u.id,data,today,external,wish,reader,lead=lead,avoid=avoid)
        final=refresh(picks,fresh,days_left(fresh_foods,today),data["count"])
        state=preference_state(data,preferences_for(s,u.id,data,reader))
        saved=store_rows(s,u.id,data,model,version if model!=RULE_MODEL else CATALOG_VERSION,final)
        return [{**row,"reason":r["reason"]+extra(r),"source":r.get("source"),"source_url":r.get("source_url"),
                 "ranked_by":ranked_by(model),"cuisine":r.get("cuisine"),"preferences":state} for row,r in zip(saved,final)],model,state

GATE_NOTE="家中有過敏／忌口設定，為了安全沒有搜尋外部食譜"
SETTINGS_SAID="你想知道目前的設定"
VAGUE_STYLES=("簡單","快速","好吃","家常","方便","美味")   # 太籠統，食譜不會寫；不為了它們上網找

def unowned_tools(claims,data,rows):
    """網路食譜全因廚具不夠而沒列出時，說明缺哪些；有一道廚具夠（是別的原因沒列出）就回空清單。"""
    with authorized(claims) as (s,u,_): _,tools,owned_ids,_=snapshot(s,u.id,data,today_tw())
    usable={t["name"] for t in tools if t["id"] in usable_tools(owned_ids,data.get("kitchenware_ids"))}
    if any(fits(r,usable) for r in rows): return []
    return sorted({t for r in rows for t in r["required_kitchenware"]}-usable)

def search_words(wants,foods,data):
    """上網找的詞（最多 3 個）。不允許缺料、又只說了食材或「湯」這類形式時，加上最快到期的庫存，比較找得到做得出來的菜。"""
    words=wants[:3]
    if not data["allow_missing"] and all(w in DISH_FORMS or is_food(w) for w in words):
        words+=[n for n in dict.fromkeys(f["name"] for f in foods) if not is_staple(n) and not is_aromatic(n,"") and n not in words][:3-len(words)]
    return words

@router.post("/recipes/chat",operation_id="post_recipes_chat")
def chat(body:ChatRequest,claims:Member,
         llm:LLMClient|None=Depends(get_llm_client),
         clock:Clock=Depends(get_clock),
         source:RecipeSource|None=Depends(get_recipe_source),
         web:WebSource|None=Depends(get_web_recipe_source),
         reader:PreferenceReader=Depends(get_preference_reader)):
    """對話推薦：描述想煮什麼 → AI（先 Gemini、再本機 Qwen）解析成關鍵字 → 先找食譜庫，不夠且沒有任何飲食限制時再依菜名找 TheMealDB，
    還是不夠就 AI 上網找（檢查通過才列出）。問「我現在勾了什麼」時由程式回答目前設定，不推薦食譜。
    回覆的文字一律由程式組成（Qwen 不回自由文字）；解析失敗時改用關鍵字比對或一般推薦，並在 note 說明。"""
    data=request_data(body,exclude={"message","history","diets"})   # 描述只給 AI（先 Gemini、再本機 Qwen），不存進資料庫
    applied=amounts(body.message)   # 「4人份」「5道」：這次照說的改，回傳給前端更新表單
    data.update(applied)
    # 飲食限制（清真、吃素、過敏…）：由程式篩（catalog_recipes），不當成菜名關鍵字；data["diets"] 不存進資料庫（store_rows）。
    limits,denied=diets.resolve(body.message,body.history,body.diets)
    data["diets"]=limits
    with authorized(claims) as (s,u,_):
        foods,tools,_,restrictions=snapshot(s,u.id,data,clock.today())
    now=settings(data,[f["name"] for f in foods if f["id"] in data.get("ingredient_ids",())],
                 [t["name"] for t in tools if t["id"] in (data.get("kitchenware_ids") or ())])
    only=stock_only(body.message,body.history)
    if only: data["allow_missing"]=False   # 說了「用冰箱有的食材」：這次只給食材齊全的菜，即使畫面勾著「允許缺少食材」
    counted=[]   # 這次的話說要用的庫存名稱：這次以它們為主（優先食材）
    external=[];held_notes=[]   # held_notes：「另有 N 道因為家人的忌口…」這類句子，主食材被擋時改用 main_blocked 的說法
    def reply(result,said,note):
        items,model,state=result
        blocked_main=None
        if said!=SETTINGS_SAID and data.get("ingredient_ids"):
            prio=priority_ids(foods,data)
            n_main=sum(any(i["ingredient_id"] in prio for i in r["ingredients"]) for r in items)
            if n_main<data["count"]:
                with authorized(claims) as (s,u,_): blocked_main=main_blocked(s,u.id,data,clock.today(),external)
        if blocked_main:
            names,gone,why=blocked_main
            for x in held_notes: note=note.replace("；"+x,"").replace(x,"")
            if n_main==0:   # 用到主食材的菜一道都沒有：放在最前面說清楚，不再說「以你說的…為主」
                note=note.replace("；以下是一般推薦","").replace("，以下是一般推薦","").replace("以下是一般推薦","").strip("；")
                note=f"用到{names}的菜都因為{why}沒有列出，以下是其他推薦"+(f"；{note}" if note else "")
                counted.clear()
            else:
                note+=f"；用到{names}的另有 {gone} 道因為{why}沒有列出"
        if counted: note=f"{note}；以你說的{'、'.join(counted)}為主" if note else f"以你說的{'、'.join(counted)}為主"
        if said!=SETTINGS_SAID and not data["allow_missing"]:
            if not items: note=note.replace("以下是一般推薦","食材齊全的菜一道也沒有")
            elif len(items)<data["count"]: note+="；只列食材齊全的菜"
        if limits and said==SETTINGS_SAID: note+=f"對話裡說的飲食限制：{'、'.join(map(diets.label,diets.shown(limits)))}。"
        elif limits:
            if not items: note=note.replace("以下是一般推薦","也沒有其他符合飲食限制的菜")
            note+=f"；{diets.note(limits)}"
        return ok({"recipes":items,"understood":said,"note":note,"ranked_by":ranked_by(model),"preferences":state,"applied":applied,"diets":limits})
    def general():
        # 已經依描述上網找過就不再找第二次，免得使用者等太久。
        avoid=wish.avoid if wish is not None else ()
        more=general_external(claims,data,clock,source,None if searched else web,reader,avoid)
        result=run(claims,data,llm if wish is not None else None,clock,more,reader=reader,avoid=avoid)
        save_web_recipes([*external,*more])
        return result
    def hits_for(rows,**change):
        with authorized(claims) as (s,u,_):
            return candidates_for(s,u.id,{**data,**change},clock.today(),rows,wish,reader)[0]
    def count_asked(wish):
        """這句話說要用的庫存（asked_stock）就是這次的優先食材，取代表單的勾選；沒說到任何庫存時沿用表單的勾選。
        全部庫存本來就算有，這裡只影響排序，不改表單（不回傳 ingredient_ids）。"""
        via={}
        asked=asked_stock(diets.without_words(body.message),foods,wish.keywords_zh,wish.avoid,via)
        if not asked: return
        data["ingredient_ids"]=asked
        counted.extend(dict.fromkeys(f["name"]+(f"（代替{via[f['id']]}）" if f["id"] in via else "") for f in foods if f["id"] in asked))
    external=[];searched=False
    answer=([],RULE_MODEL,"off")
    if asks_settings(body.message): return reply(answer,SETTINGS_SAID,describe(now))   # 不必等 AI
    def clean(t):
        t=without_stock_words(t)
        if t: t=without_amounts(t)
        rest=diets.without_words(t)
        return t if rest==t else rest.strip() if FILLER.sub("",rest) else ""
    message=clean(body.message);history=[h for h in map(clean,body.history) if h]
    # 先說「想吃豆腐」、再說「我吃素」：延續上一句想吃的，只加上限制；吃素時上一句是葷的就不延續。
    if not message and history and limits and not (diets.meatless(limits) and diets.meaty(history[-1])): message=history.pop()
    wish=parse(llm,message,history,now) if message else Wish()
    if wish is not None: diets.from_model(wish.diets,"\n".join([*body.history,body.message]),limits,denied)   # 程式認不出的說法才靠 AI，只會變嚴
    if wish is not None and asks_settings(body.message,wish.intent): return reply(answer,SETTINGS_SAID,describe(now))
    if wish is not None and wish.intent=="settings":   # 不是在問設定，是模型判斷錯：照一般描述處理，不然會變成沒有條件
        wish=repair(wish.model_copy(update={"intent":"recipe"}),message,body.history)
    prefix=""
    if wish is None:   # AI 沒設定或失敗：認得出食材就用關鍵字比對，否則一般推薦；都不再等 LLM，橫幅與 note 一致顯示「依規則」
        keyword=rule_wish(message)
        if keyword is None: count_asked(Wish());return reply(general(),"","AI 暫時無法使用，以下是一般推薦")
        wish,llm,prefix=keyword,None,"AI 暫時無法使用，改用關鍵字比對；"
    count_asked(wish)
    said="、".join(filter(None,[*map(diets.label,diets.shown(limits)),understood(wish),"只用現有食材"*only,
                                *([f"{applied['servings']} 人份"] if "servings" in applied else []),*([f"{applied['count']} 道"] if "count" in applied else [])]))
    blocked=False;lead=set();lacking=0;tools_needed=[]
    hits=hits_for([])
    if unseen(hits)<data["count"] and wish.keywords_en and source is not None:
        if use_external(restrictions): external=list(source.search_names(wish.keywords_en))   # 1A：任何限制都不查 TheMealDB
        else: blocked=True
    if external: hits=hits_for(external)
    # 道數不夠，或有菜但沒有一道符合全部條件：上網找。
    wants=[*wish.keywords_zh,*(w for w in wish.styles if w not in VAGUE_STYLES)]
    meets=lambda r:sum(hit(r,k) for k in wants)
    def top(rows): return max((meets(r) for r in rows if r["group"][0]!=SEEN),default=0)
    best=top(hits)
    if hits and best<len(wants):   # 更符合的菜可能因為缺料排在候選名單以外：先在整個食譜庫找，有就不必上網
        wide=hits_for(external,count=len(hits)+500);most=top(wide)
        if most>best: best=most;lead={dish_key(r["title"]) for r in wide if meets(r)==most}
    if wants and web is not None and (unseen(hits)<data["count"] or best<len(wants)):
        blocked=False   # 網路食譜是中文，忌口檢查得到，有飲食限制也能查
        none=[k for k in wants if not any(hit(r,k) for r in hits)]   # 食譜庫一道都沒有的條件
        found=web.search_dishes([*["素食"]*diets.meatless(limits),*search_words(wants,foods,data)][:3]);searched=True
        if found:
            external+=found;hits=hits_for(external)
            lead={dish_key(r["title"]) for r in found if meets(r)>best or any(hit(r,k) for k in none)} or lead
            if not any(r["source"]==WEB_SOURCE for r in hits) and not data["allow_missing"]:
                lacking=sum(r["source"]==WEB_SOURCE for r in hits_for(external,allow_missing=True,count=len(external)+2000))   # 不截斷：庫裡缺料的菜可能更多
            if not hits and not lacking: tools_needed=unowned_tools(claims,data,[r for r in found if meets(r)])
    # 不夠道數、或有關鍵字一道都沒出現時，才去查原因（要多比對一次食譜庫）。
    absent=not all(any(hit(r,k) for r in hits) for k in [*wish.keywords_zh,*wish.styles])
    held=None;unknown=[]
    if absent or unseen(hits)<data["count"]:
        with authorized(claims) as (s,u,_):
            held=held_back(s,u.id,data,clock.today(),external,wish)
            if absent and prefix: unknown=unknown_words(s,external,wish)
    why=f"家人的忌口或過敏（{'、'.join(held[1])}）" if held and held[1] else ""
    if not hits and why:
        held_notes.append(f"符合「{said}」的 {held[0]} 道都含有{why}，為了安全沒有列出")
        return reply(general(),said,f"{prefix}{held_notes[-1]}；以下是一般推薦")
    if not hits:
        miss=f"找不到符合「{said}」的食譜，以下是一般推薦" if said else "找不到符合的食譜，以下是一般推薦"
        if lacking: miss=f"上網找到 {lacking} 道，但都缺食材，勾選「允許推薦缺少的食材」就會列出；以下是一般推薦"
        elif tools_needed: miss=f"上網找到「{said}」的食譜，但需要你沒有（或沒勾選）的廚具：{'、'.join(tools_needed)}；以下是一般推薦"
        return reply(general(),said,prefix+(f"{GATE_NOTE}；{miss}" if blocked else miss))
    def extra(r):
        words=[] if r.get("source")==SOURCE else matched(r,wish)
        return "；符合："+"、".join(words) if words else ""
    result=run(claims,data,llm,clock,external,wish,CHAT_PROMPT_VERSION,extra,reader,lead)
    items=result[0];kept=save_web_recipes(external)
    n_ext=sum(r["source"]==SOURCE for r in items);n_web=sum(r["source"]==WEB_SOURCE for r in items)
    more=[f"從外部食譜補 {n_ext} 道"]*bool(n_ext)+[f"由 AI 上網找到 {n_web} 道（已檢查忌口、廚具與菜系）"]*bool(n_web)
    note="食譜庫不夠，另"+"、".join(more) if more else GATE_NOTE if blocked else f"從你的食譜庫找到 {len(items)} 道"
    if len(items)<data["count"]: note+=f"；符合的只有 {len(items)} 道，少於你選的 {data['count']} 道"
    if lacking: note+=f"；另外上網找到 {lacking} 道，但都缺食材"
    if kept: note+=f"；已把上網找到的 {kept} 道存進食譜庫"
    if why and held[2]: held_notes.append(f"「{'、'.join(held[2])}」的菜因為{why}沒有列出")
    elif why and len(items)<data["count"]: held_notes.append(f"另有 {held[0]} 道因為{why}沒有列出")
    note+="".join("；"+x for x in held_notes)
    if unknown: note+=f"；食譜庫沒有標示「{'、'.join(unknown)}」，這個條件沒有套用"
    if data.get("exclude_titles") and not unseen(hits): note+="；符合的都看過了，從頭再列一次"
    if wish.max_minutes is not None and any(r.get("minutes") is None for r in items): note+="；部分食譜未標示時間"
    return reply(result,said,prefix+note)

def finish(valid,data,foods,owned_tool_ids,today,prefer=None,prefs=None):
    """補缺廚具提醒，再依「偏好 → 食材 → 廚具」排序，同名的菜只留最前面一道，取前 data["count"] 道。
    prefer(r) 有給時（對話推薦的排序鍵，小的在前），同組內依它排序；相同時維持規則順序。
    prefs 有給時（套用偏好），4–5 星與喜歡的菜系排在四組之前。"""
    selected=data.get("kitchenware_ids")
    valid=[kitchenware_note(r,owned_tool_ids,selected) for r in valid]
    usable=usable_tools(owned_tool_ids,selected)
    # 標上組別，讓 LLM 重排後仍能依組別排序（llm_rerank.choose、refresh）。第一個值留給「補足道數」的菜（candidates_for）。
    has_scores=prefs is None and any("preference_score" in v for v in valid)
    def tagged(r):
        liked=prefs.rank(r) if prefs is not None else ()
        score=(-r.get("preference_score",0),) if has_scores else ()
        why=prefs.reason(r) if prefs is not None else ""
        # 第二個值：沒用到這次主食材（priority 為 False）的排在用到的後面；沒有主食材時全部 False，排序照舊。
        prio=r.get("priority")   # None＝這次沒有主食材
        return {**r,"group":(False,prio==0,*liked,*rank_group(r,usable),-(prio or 0),*score),**({"notes":[why]} if why else {})}
    out=[tagged(r) for r in rank_recipes(valid,{**data,"count":len(valid)},foods,today,usable)]
    if prefer is None: out=by_group(out)
    else: out=sorted(out,key=lambda r:(r["group"],prefer(r)))
    seen=set();unique=[]
    for r in out:
        key=dish_key(r["title"])
        if key not in seen: seen.add(key);unique.append(r)
    # 對話推薦只在「一樣符合」的菜之間分散（想喝湯時不要整批都是雞湯），不影響符合程度的先後。
    unique=spread(unique) if prefer is None else spread(unique,tier=lambda r:(r["group"],prefer(r)))
    return unique[:data["count"]]

def store_rows(s,uid,data,model,version,final):
    rec=Recommendation(user_id=uid,request_json={k:v for k,v in data.items() if k not in ("exclude_titles","diets")},model=model,prompt_version=version,
                       status="success" if final else "empty")
    s.add(rec);s.flush()
    return [save_recipe(s,uid,rec.id,r) for r in final]

def owned_recipe(s,uid,ident,lock=False):
    q=select(Recipe).where(Recipe.id==ident,Recipe.user_id==uid)
    r=s.scalar(q.with_for_update() if lock else q)
    if r is None: fail(404,"NOT_FOUND","食譜不存在或不可存取")
    return r

@router.get("/recipe-catalog",operation_id="get_recipe_catalog")
def catalog(claims:Member, cuisine: str|None = None, limit: int = Query(100, ge=1, le=1000),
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
        usable=lambda name:canonical(name) in names or any(substitute(name,n) for n in names)   # 鮪魚罐頭可以完成「鮪魚」的食譜
        if conflict([r["name"] for r in recipe["ingredients"]]+[recipe["title"],*recipe["steps"]],restrictions,{"allergen"}):
            invalid("食譜可能含家庭過敏食材，不能完成料理")
        today=today_tw();rows=[]
        # 全部檢查通過後才寫入，並依 ID 鎖定，任一失敗交易回滾。
        for ident in sorted(changes):
            food=owned(s,u.id,ident,True)
            if not usable(food.name) or food.stock_status!="remaining" or food.expiry_date is None or food.expiry_date<today:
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
