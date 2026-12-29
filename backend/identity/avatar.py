"""原 API-008：重新編碼 JPEG/PNG、限制 5 MiB、移除 metadata。"""
import io, os, re, secrets, stat, warnings
from pathlib import Path
from urllib.parse import urlsplit
from fastapi import APIRouter, Depends, File, UploadFile
from fastapi.responses import FileResponse
from PIL import Image, ImageOps, UnidentifiedImageError
from sqlalchemy import select
from ..kernel.envelope import ok
from ..kernel.errors import fail
from ..kernel.security import Claims, require, invalid
from ..kernel.paths import REPO_ROOT as ROOT
from ..kernel.db import transaction
from .models import User
from .service import authorized, user_data

router=APIRouter()
NAME=re.compile(r"[0-9a-f]{48}\.jpg\Z")
MAX_FILE=5*1024*1024

def directory():
    return Path(os.getenv("AVATAR_DIRECTORY") or ROOT/"instance/avatars").resolve()

def image_url(name):
    base=os.getenv("AVATAR_PUBLIC_BASE_URL","http://127.0.0.1:8000").rstrip("/")
    try:
        p=urlsplit(base)
        if not p.hostname or p.username or p.password or p.path or p.query or p.fragment or len(base)>900:
            raise ValueError
        if not (p.scheme=="https" or (p.scheme=="http" and p.hostname in ("localhost","127.0.0.1","::1"))):
            raise ValueError
        _=p.port
    except ValueError:
        fail(500,"INTERNAL_ERROR","頭像公開網址設定不合法")
    return base+"/media/avatars/"+name

def encode_image(raw):
    if len(raw)>MAX_FILE:
        fail(413,"FILE_TOO_LARGE","影像檔案最多 5 MiB")
    if not raw:
        invalid("影像檔案不可為空")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error",Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(raw)) as im:
                if im.format not in ("JPEG","PNG") or getattr(im,"n_frames",1)!=1:
                    fail(415,"UNSUPPORTED_MEDIA_TYPE","僅支援靜態 JPEG/PNG")
                if im.width*im.height>20_000_000:
                    fail(413,"FILE_TOO_LARGE","影像像素過大")
                img=ImageOps.exif_transpose(im).convert("RGB")
                img.thumbnail((512,512),Image.Resampling.LANCZOS)
                clean=Image.new("RGB",img.size)
                clean.paste(img)
                output=io.BytesIO()
                clean.save(output,format="JPEG",quality=90)
                return output.getvalue()
    except (Image.DecompressionBombWarning,Image.DecompressionBombError):
        fail(413,"FILE_TOO_LARGE","影像像素過大")
    except (UnidentifiedImageError,OSError,ValueError,SyntaxError):
        fail(415,"UNSUPPORTED_MEDIA_TYPE","影像格式無效")

@router.post("/api/v1/users/me/avatar",operation_id="post_users_me_avatar")
def upload(file:UploadFile=File(...),claims:Claims=Depends(require("user"))):
    try:
        raw=file.file.read(MAX_FILE+1)
    finally:
        file.file.close()
    clean=encode_image(raw)
    name=secrets.token_hex(24)+".jpg"
    url=image_url(name)
    with authorized(claims) as (_,user,_):
        folder=directory()
        folder.mkdir(parents=True,exist_ok=True)
        with (folder/name).open("xb") as f:
            f.write(clean)
        user.avatar_url=url
        result=user_data(user)
    return ok(result)

@router.get("/media/avatars/{filename}",include_in_schema=False)
def media(filename:str):
    if not NAME.fullmatch(filename):
        fail(404,"NOT_FOUND","頭像不存在")
    with transaction() as session:
        if session.scalar(select(User.id).where(User.avatar_url==image_url(filename)).limit(1)) is None:
            fail(404,"NOT_FOUND","頭像不存在")
    path=directory()/filename
    try:
        info=path.lstat()
        valid=stat.S_ISREG(info.st_mode) and not (getattr(info,"st_file_attributes",0) & getattr(stat,"FILE_ATTRIBUTE_REPARSE_POINT",0x400))
    except OSError:
        valid=False
    if not valid:
        fail(404,"NOT_FOUND","頭像不存在")
    return FileResponse(path,media_type="image/jpeg",headers={"Cache-Control":"no-store","X-Content-Type-Options":"nosniff"})
