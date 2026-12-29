"""稽核摘要不保存 500 筆完整資料；供離線驗收與後台 PUT 重用。"""
import hashlib,json

def fingerprint(rows):
    # API 序列化的值；依完整欄位排序，即使資料庫傳回順序不同也得到一致摘要。
    canonical=sorted((json.dumps(r,ensure_ascii=False,sort_keys=True,separators=(",",":")) for r in rows))
    payload="["+",".join(canonical)+"]"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()

def replacement_detail(before,after):
    return json.dumps({"before_count":len(before),"after_count":len(after),
        "before_sha256":fingerprint(before),"after_sha256":fingerprint(after)},ensure_ascii=False)
