"""影像清理及候選處理；純函式，不呼叫 AI 或資料庫。"""
import io,math,warnings
from datetime import date
from PIL import Image,ImageOps,UnidentifiedImageError

MAX_FILE=5*1024*1024
class ImageInputError(ValueError):
    def __init__(self,status,message):
        self.status=status
        super().__init__(message)

def clean_image(raw):
    if len(raw)>MAX_FILE: raise ImageInputError(413,"影像檔案最多 5 MiB")
    if not raw: raise ImageInputError(400,"影像檔案不可為空")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error",Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(raw)) as im:
                if im.format not in ("JPEG","PNG") or getattr(im,"n_frames",1)!=1:
                    raise ImageInputError(415,"僅支援靜態 JPEG/PNG")
                if im.width*im.height>20_000_000: raise ImageInputError(413,"像素過大")
                im.load()
                clean=ImageOps.exif_transpose(im).convert("RGB")
                clean.thumbnail((2400,2400),Image.Resampling.LANCZOS)
                blank=Image.new("RGB",clean.size)
                blank.paste(clean);out=io.BytesIO();blank.save(out,format="JPEG",quality=92)
                if out.tell()>MAX_FILE: raise ImageInputError(413,"處理後影像過大")
                return "image/jpeg",out.getvalue()
    except ImageInputError: raise
    except (Image.DecompressionBombWarning,Image.DecompressionBombError):
        raise ImageInputError(413,"像素過大")
    except (UnidentifiedImageError,OSError,ValueError,SyntaxError):
        raise ImageInputError(415,"影像格式無效")

def name_ok(x):
    if not isinstance(x,str) or not 1<=len(x.strip())<=80 or "\x00" in x: raise ValueError("候選名稱錯誤")
    x.encode("utf-8");return x.strip()

def validate_result(result):
    if not isinstance(result,dict) or set(result)!={"items"} or not isinstance(result["items"],list) or len(result["items"])>100:
        raise ValueError("候選格式")
    rows=[]
    for item in result["items"]:
        if not isinstance(item,dict) or set(item)-{"name","confidence","alternatives","expiry_date"} or not {"name","confidence","alternatives"}<=item.keys():
            raise ValueError("候選欄位")
        name=name_ok(item["name"]);c=item["confidence"];a=item["alternatives"]
        if type(c) not in (int,float) or not 0<=c<=1 or not math.isfinite(c) or not isinstance(a,list) or len(a)>3:
            raise ValueError("候選信心度或替代項目")
        alternatives=list(dict.fromkeys(name_ok(x) for x in a))
        expiry=item.get("expiry_date")
        if expiry is not None:
            try:
                d=date.fromisoformat(expiry) if isinstance(expiry,str) else None
                if d is None or d.year<1000 or d.isoformat()!=expiry: expiry=None
            except ValueError: expiry=None
        rows.append(dict(name=name,confidence=c,alternatives=[x for x in alternatives if x!=name],expiry_date=expiry))
    return {"items":rows}
