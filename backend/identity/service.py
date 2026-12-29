"""Identity use-cases other contexts depend on: issuing tokens, session-backed authorization
(row lock on the principal, active-session check) and the admin audit trail."""
from contextlib import contextmanager
from datetime import timedelta
import secrets
import jwt
from sqlalchemy import select
from ..kernel.db import transaction
from ..kernel.security import Claims, TTL, digest, key, now, unauthorized
from .models import User, Admin, UserSession, AdminSession, AdminLog

# Other contexts react to a new member (for example household creates the empty family settings). identity does
# not know them: the composition root (main.py) subscribes, so identity never imports another context.
_registered_callbacks = []


def on_member_registered(callback):
    """Subscribe ``callback(session, user_id)``; it runs inside the registration transaction. Idempotent."""
    if callback not in _registered_callbacks:
        _registered_callbacks.append(callback)


def member_registered(session, user_id):
    for callback in list(_registered_callbacks):
        callback(session, user_id)


ROLES={"user":(User,UserSession,"user_id"),"admin":(Admin,AdminSession,"admin_id")}


def issue(session, role, principal_id):
    expiry=now()+timedelta(seconds=TTL)
    token=jwt.encode({"sub":str(principal_id),"role":role,"jti":secrets.token_hex(16),
                      "iat":int(now().timestamp()),"exp":int(expiry.timestamp()),
                      "iss":"freshchef-api","aud":"freshchef-"+role},key(),algorithm="HS256")
    _,model,fk=ROLES[role]
    session.add(model(**{fk:principal_id},token_hash=digest(token),expires_at=expiry))
    return {"access_token":token,"token_type":"Bearer","expires_in":TTL}

@contextmanager
def authorized(claims:Claims):
    principal,model,fk=ROLES[claims.role]
    with transaction() as session:
        row=session.scalar(select(principal).where(principal.id==claims.ident).with_for_update())
        if row is None:
            unauthorized()
        active=session.scalar(select(model).where(getattr(model,fk)==claims.ident,
            model.token_hash==claims.token_hash,model.revoked_at.is_(None),model.expires_at>now()))
        if active is None:
            unauthorized()
        yield session,row,active


def audit(session,ident,actor,action,result,detail=""):
    session.add(AdminLog(admin_id=ident,actor=actor,action=action,result=result,detail=detail))


def user_data(user):
    return {"id":user.id,"email":user.email,"display_name":user.display_name,"avatar_url":user.avatar_url}
