"""FastAPI + SQLAlchemy ORM：會員及管理者身分模組，沿用原 13 支契約。"""
import logging, secrets
from datetime import timedelta
from fastapi import APIRouter, Depends, Request
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from werkzeug.security import generate_password_hash, check_password_hash
from ..kernel.envelope import ok, message, utc
from ..kernel.errors import APIError, fail
from ..kernel.ratelimit import Limiter, rate  # noqa: F401  (re-exported for old callers)
from ..kernel.db import transaction
from ..kernel.security import invalid, unauthorized, now, digest, require, Claims
from ..integrations.mail.smtp import smtp_config, send_reset
from .models import User, Admin, UserSession, PasswordReset, AdminLog
from .schemas import Register, Login, ForgotPassword, ResetPassword, UserUpdate, ChangePassword, AdminLogin
from .service import audit, authorized, issue, member_registered, user_data  # noqa: F401  (user_data re-exported)

router=APIRouter(prefix="/api/v1")
DUMMY_HASH=generate_password_hash(secrets.token_hex(32))
RESET_MESSAGE="若信箱已註冊，將收到重設密碼通知"
logger=logging.getLogger("backend.identity.router")  # name kept from before the module moved

def check_hash(row,candidate):
    return check_password_hash(row.password_hash if row else DUMMY_HASH,candidate) and row is not None

@router.post("/auth/register",status_code=201,operation_id="post_auth_register")
def register(data:Register):
    try:
        with transaction() as session:
            user=User(email=data.email,password_hash=generate_password_hash(data.password),display_name=data.display_name)
            session.add(user)
            session.flush()
            member_registered(session,user.id)
            result=user_data(user)
    except IntegrityError as exc:
        if getattr(exc.orig,"sqlstate",None)=="23505":
            fail(409,"CONFLICT","Email 已被註冊")
        raise
    return ok(result)

@router.post("/auth/login",operation_id="post_auth_login")
def login(data:Login, request:Request):
    rate(request,"login",data.email)
    with transaction() as session:
        user=session.scalar(select(User).where(User.email==data.email).with_for_update())
        if not check_hash(user,data.password):
            unauthorized()
        result=issue(session,"user",user.id)
        user.last_login=now()
    return ok(result)

@router.post("/auth/logout",operation_id="post_auth_logout")
def logout(claims:Claims=Depends(require("user"))):
    with authorized(claims) as (_,_,active):
        active.revoked_at=now()
    return message()

@router.post("/auth/forgot-password",operation_id="post_auth_forgot_password")
def forgot_password(data:ForgotPassword,request:Request):
    rate(request,"forgot",data.email,5)
    smtp_config()
    token=secrets.token_urlsafe(32)
    with transaction() as session:
        user=session.scalar(select(User).where(User.email==data.email).with_for_update())
        present=user is not None
        if present:
            session.execute(update(PasswordReset).where(PasswordReset.user_id==user.id,
                PasswordReset.revoked_at.is_(None)).values(revoked_at=now()))
            session.add(PasswordReset(user_id=user.id,token_hash=digest(token),expires_at=now()+timedelta(minutes=15)))
    if present:
        try:
            send_reset(data.email,token)
        except Exception:
            logger.error("Password reset mail delivery failed")
    return message(RESET_MESSAGE)

def revoke_all(session,ident):
    for model in (UserSession,PasswordReset):
        session.execute(update(model).where(model.user_id==ident,model.revoked_at.is_(None)).values(revoked_at=now()))

@router.post("/auth/reset-password",operation_id="post_auth_reset_password")
def reset_password(data:ResetPassword):
    th=digest(data.reset_token)
    with transaction() as session:
        ident=session.scalar(select(PasswordReset.user_id).where(PasswordReset.token_hash==th))
        if ident is None:
            invalid("重設憑證無效或已過期")
        user=session.scalar(select(User).where(User.id==ident).with_for_update())
        active=session.scalar(select(PasswordReset).where(PasswordReset.token_hash==th,
            PasswordReset.user_id==ident,PasswordReset.revoked_at.is_(None),
            PasswordReset.expires_at>now()).with_for_update())
        if user is None or active is None:
            invalid("重設憑證無效或已過期")
        user.password_hash=generate_password_hash(data.new_password)
        revoke_all(session,ident)
    return message()

@router.get("/users/me",operation_id="get_users_me")
def me(claims:Claims=Depends(require("user"))):
    with authorized(claims) as (_,row,_):
        result=user_data(row)
    return ok(result)

@router.patch("/users/me",operation_id="patch_users_me")
def update_me(data:UserUpdate,claims:Claims=Depends(require("user"))):
    with authorized(claims) as (_,row,_):
        if "display_name" in data.model_fields_set:
            row.display_name=data.display_name
        result=user_data(row)
    return ok(result)

@router.patch("/users/me/password",operation_id="patch_users_me_password")
def change_password(data:ChangePassword,claims:Claims=Depends(require("user"))):
    with authorized(claims) as (session,row,_):
        if not check_hash(row,data.current_password):
            invalid("目前密碼不正確")
        row.password_hash=generate_password_hash(data.new_password)
        revoke_all(session,row.id)
    return message("密碼修改成功，請重新登入")

@router.post("/admin/login",operation_id="post_admin_login")
def admin_login(data:AdminLogin,request:Request):
    try:
        rate(request,"admin-login",data.username,status=403)
    except APIError:
        with transaction() as session:
            audit(session,None,data.username,"login","failure","rate_limited")
        raise
    with transaction() as session:
        row=session.scalar(select(Admin).where(Admin.username==data.username).with_for_update())
        success=check_hash(row,data.password)
        if success:
            result=issue(session,"admin",row.id)
        audit(session,row.id if row else None,row.username if row else data.username,
              "login","success" if success else "failure","" if success else "invalid_credentials")
    if not success:
        unauthorized()
    return ok(result)

@router.post("/admin/logout",operation_id="post_admin_logout")
def admin_logout(claims:Claims=Depends(require("admin"))):
    with authorized(claims) as (session,row,active):
        active.revoked_at=now()
        audit(session,row.id,row.username,"logout","success")
    return message()

@router.get("/admin/members",operation_id="get_admin_members")
def admin_members(claims:Claims=Depends(require("admin"))):
    with authorized(claims) as (session,row,_):
        result=[{"id":u.id,"name":u.display_name,"email":u.email,
                 "created_at":utc(u.created_at),"last_login":utc(u.last_login)}
                for u in session.scalars(select(User).order_by(User.id))]
        audit(session,row.id,row.username,"members.list","success")
    return ok(result)

@router.get("/admin/logs",operation_id="get_admin_logs")
def admin_logs(claims:Claims=Depends(require("admin"))):
    with authorized(claims) as (session,row,_):
        audit(session,row.id,row.username,"logs.list","success")
        session.flush()
        result=[{"id":r.id,"actor":r.actor,"action":r.action,"result":r.result,
                 "detail":r.detail or "","created_at":utc(r.created_at)}
                for r in session.scalars(select(AdminLog).order_by(AdminLog.created_at.desc(),AdminLog.id.desc()).limit(500))]
    return ok(result)
