"""JWT primitives and role dependencies. No database access: session checks live in backend.security."""
from datetime import datetime, timezone
from dataclasses import dataclass
import hashlib, os
import jwt
from fastapi import Depends
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from .errors import APIError, fail  # noqa: F401  (re-exported for callers of the old backend.security)

TTL=3600
bearer=HTTPBearer(auto_error=False,scheme_name="BearerAuth")
ROLE_NAMES=("user","admin")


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
            if claims["role"] not in ROLE_NAMES or claims["aud"]!="freshchef-"+claims["role"] or not 0<ident<2**63:
                unauthorized()
        except (jwt.InvalidTokenError, ValueError, TypeError):
            unauthorized()
        if claims["role"]!=role:
            fail(403,"FORBIDDEN","沒有此功能的使用權限")
        return Claims(role,ident,digest(token))
    return dependency
