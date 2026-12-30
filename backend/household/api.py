"""Public surface of the household context for other contexts."""
from sqlalchemy import select
from ..kernel.security import invalid
from .models import FamilySettings, FamilyMember, Kitchenware, MemberFoodRestriction, UserKitchenware


def create_default_settings(session, user_id):
    """Give a newly registered member an empty family-settings row (same insert registration always did)."""
    session.add(FamilySettings(user_id=user_id))


def restrictions_for(s,uid,member_ids=None):
    existing=set(s.scalars(select(FamilyMember.id).where(FamilyMember.user_id==uid)))
    if member_ids and not set(member_ids)<=existing: invalid("成員不存在或不可存取")
    q=select(MemberFoodRestriction).join(FamilyMember,FamilyMember.id==MemberFoodRestriction.member_id).where(FamilyMember.user_id==uid)
    if member_ids: q=q.where(MemberFoodRestriction.member_id.in_(member_ids))
    return [{"kind":r.kind,"name":r.name} for r in s.scalars(q.order_by(MemberFoodRestriction.id))]


def active_tools(session):
    """Active kitchenware as [{"id","name"}], by id, under a shared read lock (they must stay active until commit)."""
    return [{"id": r.id, "name": r.name} for r in session.scalars(
        select(Kitchenware).where(Kitchenware.active.is_(True)).order_by(Kitchenware.id)
        .with_for_update(read=True, of=Kitchenware))]


def owned_tool_ids(session, owner_id):
    """Ids of the kitchenware the member owns (active or not)."""
    return set(session.scalars(select(UserKitchenware.kitchenware_id).where(UserKitchenware.user_id == owner_id)))


def owned_tool_names(session, owner_id, *, lock=False):
    """Names of the active kitchenware the member owns; ``lock`` takes the shared read lock."""
    query = (select(Kitchenware.name).join(UserKitchenware, UserKitchenware.kitchenware_id == Kitchenware.id)
             .where(UserKitchenware.user_id == owner_id, Kitchenware.active.is_(True)))
    if lock:
        query = query.with_for_update(read=True, of=Kitchenware)
    return set(session.scalars(query))


def tool_names(session, tool_ids):
    """[(id, name)] for the given kitchenware ids, ordered by id."""
    ids = list(tool_ids)
    if not ids:
        return []
    return [(i, n) for i, n in session.execute(
        select(Kitchenware.id, Kitchenware.name).where(Kitchenware.id.in_(ids)).order_by(Kitchenware.id))]


def members_with_restrictions(session, owner_id):
    """[{"name","allergens","avoid_foods","dislikes"}] for the member's family, by id (notes stay private)."""
    from .router import member_rows
    return [{k: m[k] for k in ("name", "allergens", "avoid_foods", "dislikes")} for m in member_rows(session, owner_id)]


def servings(session, owner_id):
    """The member's default number of diners (2 until they set one)."""
    settings = session.get(FamilySettings, owner_id)
    return settings.servings if settings else 2
