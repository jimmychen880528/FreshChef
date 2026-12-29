"""API-026～029、034～035：家庭設定與成員飲食限制。"""
from fastapi import APIRouter
from sqlalchemy import select,delete
from sqlalchemy.dialects.postgresql import insert
from ..kernel.envelope import ok,message
from ..kernel.errors import fail
from ..identity.api import authorized
from ..kernel.deps import Member,Ident
from .schemas import FamilySettingsInput,MemberCreate,MemberPatch,KINDS
from .models import FamilySettings,FamilyMember,MemberFoodRestriction

router=APIRouter(prefix="/api/v1")
REVERSE_KINDS={kind:key for key,kind in KINDS.items()}

def owned_member(s,uid,ident):
    member=s.scalar(select(FamilyMember).where(
        FamilyMember.user_id==uid,FamilyMember.id==ident).with_for_update())
    if member is None: fail(404,"NOT_FOUND","家庭成員不存在或不可存取")
    return member

def member_rows(s,uid,ident=None):
    """以會員 ID 限定 JOIN，一次查出所有飲食限制；沒有成員時回空陣列。"""
    q=select(FamilyMember,MemberFoodRestriction).outerjoin(
        MemberFoodRestriction,MemberFoodRestriction.member_id==FamilyMember.id
    ).where(FamilyMember.user_id==uid)
    if ident is not None: q=q.where(FamilyMember.id==ident)
    result={}
    for m,r in s.execute(q.order_by(FamilyMember.id,MemberFoodRestriction.id)):
        item=result.setdefault(m.id,{"id":m.id,"name":m.name,"notes":m.notes or "",
                                      "allergens":[],"avoid_foods":[],"dislikes":[]})
        if r is not None and r.kind in REVERSE_KINDS:
            item[REVERSE_KINDS[r.kind]].append(r.name)
    return list(result.values())

def replace_lists(s,member,data):
    """只改已提供的欄位，[] 明確清空；member 已取得本人的交易鎖。"""
    for field,kind in KINDS.items():
        if field not in data: continue
        s.execute(delete(MemberFoodRestriction).where(
            MemberFoodRestriction.member_id==member.id,MemberFoodRestriction.kind==kind))
        names=data[field]
        # 每批限量，避免 PostgreSQL bind parameter 上限。
        for start in range(0,len(names),500):
            rows=[{"member_id":member.id,"kind":kind,"name":n} for n in names[start:start+500]]
            s.execute(insert(MemberFoodRestriction.__table__).values(rows).on_conflict_do_nothing(
                index_elements=["member_id","kind","name"]))

@router.get("/family/members",operation_id="get_family_members")
def list_members(claims:Member):
    with authorized(claims) as (s,u,_):
        return ok(member_rows(s,u.id))

@router.post("/family/members",status_code=201,operation_id="post_family_members")
def create_member(data:MemberCreate,claims:Member):
    fields=data.model_dump(exclude_unset=True)
    with authorized(claims) as (s,u,_):
        member=FamilyMember(user_id=u.id,name=fields["name"],notes=fields.get("notes"))
        s.add(member);s.flush()
        replace_lists(s,member,fields)
        return ok(member_rows(s,u.id,member.id)[0])

@router.patch("/family/members/{id}",operation_id="patch_family_members_id")
def patch_member(id:Ident,data:MemberPatch,claims:Member):
    fields=data.model_dump(exclude_unset=True)
    with authorized(claims) as (s,u,_):
        member=owned_member(s,u.id,id)
        for key in ("name","notes"):
            if key in fields: setattr(member,key,fields[key])
        replace_lists(s,member,fields)
        s.flush()
        return ok(member_rows(s,u.id,id)[0])

@router.delete("/family/members/{id}",operation_id="delete_family_members_id")
def delete_member(id:Ident,claims:Member):
    with authorized(claims) as (s,u,_):
        member=owned_member(s,u.id,id)
        # 原表沒有 deleted_at；先刪該成員子資料，避免 FK RESTRICT。
        s.execute(delete(MemberFoodRestriction).where(MemberFoodRestriction.member_id==member.id))
        s.delete(member)
    return message()

@router.get("/family/settings",operation_id="get_family_settings")
def get_settings(claims:Member):
    with authorized(claims) as (s,u,_):
        settings=s.get(FamilySettings,u.id)
        return ok({"servings":settings.servings if settings else 2})

@router.put("/family/settings",operation_id="put_family_settings")
def put_settings(data:FamilySettingsInput,claims:Member):
    with authorized(claims) as (s,u,_):
        settings=s.get(FamilySettings,u.id)
        if settings is None: s.add(FamilySettings(user_id=u.id,servings=data.servings))
        elif settings.servings!=data.servings: settings.servings=data.servings
    return ok({"servings":data.servings})
