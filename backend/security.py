"""JWT 與 DB session 雙重驗證；會員與管理者分離。"""
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from dataclasses import dataclass
import hashlib, os, secrets
import jwt
from fastapi import Depends
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from sqlalchemy import select
from .db import transaction
from .models import User, Admin, UserSession, AdminSession

TTL=3600
bearer=HTTPBearer(auto_error=False,scheme_name="BearerAuth")
ROLES={"user":(User,UserSession,"user_id"),"admin":(Admin,AdminSession,"admin_id")}

from .errors import APIError, fail

def invalid(message="輸入資料錯誤"):
    fail(400,"VALIDATION_ERROR",message)

def unauthorized():
    fail(401,"UNAUTHORIZED","登入憑證無效或已過期")

def now():
    return datetime.now(timezone.utc)

def key():
    value=os.getenv("JWT_SECRET_KEY","")
    if len(value.encode())<32:
        fail(500,"INTERNAL_ERROR","尚未設定 JWT 金鑰")
    return value

def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()

def issue(session, role, principal_id):
    expiry=now()+timedelta(seconds=TTL)
    token=jwt.encode({"sub":str(principal_id),"role":role,"jti":secrets.token_hex(16),
                      "iat":int(now().timestamp()),"exp":int(expiry.timestamp()),
                      "iss":"freshchef-api","aud":"freshchef-"+role},key(),algorithm="HS256")
    _,model,fk=ROLES[role]
    session.add(model(**{fk:principal_id},token_hash=digest(token),expires_at=expiry))
    return {"access_token":token,"token_type":"Bearer","expires_in":TTL}

@dataclass(frozen=True)
class Claims:
    role:str
    ident:int
    token_hash:str

def require(role):
    def dependency(credentials:HTTPAuthorizationCredentials|None=Depends(bearer)):
        if credentials is None or credentials.scheme.lower()!="bearer" or len(credentials.credentials)>4096:
            unauthorized()
        token=credentials.credentials
        try:
            claims=jwt.decode(token,key(),algorithms=["HS256"],issuer="freshchef-api",
                              audience=["freshchef-user","freshchef-admin"],
                              options={"require":["sub","role","jti","iat","exp","iss","aud"]})
            ident=int(claims["sub"])
            if claims["role"] not in ROLES or claims["aud"]!="freshchef-"+claims["role"] or not 0<ident<2**63:
                unauthorized()
        except (jwt.InvalidTokenError, ValueError, TypeError):
            unauthorized()
        if claims["role"]!=role:
            fail(403,"FORBIDDEN","沒有此功能的使用權限")
        return Claims(role,ident,digest(token))
    return dependency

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
