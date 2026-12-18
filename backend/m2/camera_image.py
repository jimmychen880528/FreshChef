"""M2 食材辨識的單張照片前處理。"""

from io import BytesIO

from PIL import Image, ImageOps

MAX_BYTES = 10_000_000
LONG_EDGE = 1536
MAX_JPEG_PIXELS = 64_000_000
MAX_PNG_PIXELS = 32_000_000


def prepare_mobile_image(source_bytes: bytes) -> tuple[bytes, dict]:
    """接收原始 JPEG／PNG 位元組，回傳 JPEG 位元組與處理資訊。"""
    # 解碼前檢查原始檔案大小、格式、影格數與像素上限。
    if not source_bytes or len(source_bytes) > MAX_BYTES:
        raise ValueError("請重新上傳 10 MB 以內的照片。")

    try:
        with Image.open(BytesIO(source_bytes), formats=("JPEG", "PNG")) as source:
            if getattr(source, "n_frames", 1) != 1:
                raise ValueError("請重新上傳單張 JPG、JPEG 或 PNG 照片。")
            image_format = source.format
            original_size = source.size
            limit = MAX_JPEG_PIXELS if image_format == "JPEG" else MAX_PNG_PIXELS
            if min(original_size) <= 0 or original_size[0] * original_size[1] > limit:
                raise ValueError(f"這張照片超過 {limit // 10_000} 萬像素，請縮小後重新上傳。")

            # 沿用先縮圖再校正方向的順序，降低處理大圖時的記憶體用量。
            orientation = source.getexif().get(274)
            resized = max(original_size) > LONG_EDGE
            if resized:
                source.thumbnail((LONG_EDGE, LONG_EDGE), Image.Resampling.LANCZOS)
            image = ImageOps.exif_transpose(source)

            # PNG 透明區以白底合成，重新編碼時省略原始中繼資料。
            rgba = image.convert("RGBA")
            background = Image.new("RGB", rgba.size, "white")
            background.paste(rgba, mask=rgba.getchannel("A"))
            buffer = BytesIO()
            background.save(buffer, "JPEG", quality=90)
    except (OSError, SyntaxError, Image.DecompressionBombError) as error:
        raise ValueError("無法讀取這張照片，請重新上傳 JPG、JPEG 或 PNG 照片。") from error

    return buffer.getvalue(), {
        "original_format": image_format,
        "original_size": original_size,
        "original_bytes": len(source_bytes),
        "input_format": "JPEG",
        "input_size": background.size,
        "input_bytes": buffer.tell(),
        "exif_orientation": orientation,
        "long_edge_limit": LONG_EDGE,
        "processing": "pillow_resize_exif_jpeg90",
        "resized": resized,
    }
