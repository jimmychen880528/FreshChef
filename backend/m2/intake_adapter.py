"""將既有 A／E 模型回答轉為可人工確認的食材入庫草稿。"""

import json
import unicodedata
from collections import defaultdict
from pathlib import Path

DEFAULT_SEEDS = Path(__file__).with_name("data")
PACKAGING_FIELDS = ("product_name", "weight", "expiry_date", "shelf_life", "storage_method")
A_FIELDS = {"name", "quantity", "unit", "other_text", *PACKAGING_FIELDS}
E_FIELDS = {"candidates", *PACKAGING_FIELDS}

ERRORS = {
    "json_parse_error": ("辨識結果的 JSON 無法讀取，可改為手動新增。", False),
    "invalid_output": ("辨識結果欄位不符合規格，可改為手動新增。", False),
    "max_tokens": ("辨識結果未完整回傳，可改為手動新增。", False),
    "api_timeout": ("辨識逾時，可重試或改為手動新增。", True),
    "quota_exceeded": ("辨識服務受到額度或共用帳本限制，可改為手動新增。", False),
    "service_unavailable": ("辨識服務暫時無法使用，可稍後再試或改為手動新增。", True),
}


def _name_key(name):
    # 與既有重評規則使用相同的字元、空白及大小寫正規化。
    return " ".join(unicodedata.normalize("NFKC", name).strip().split()).casefold()


def _unique_object(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("JSON 欄位重複")
    return result


def _reject_constant(_value):
    raise ValueError("非標準 JSON 數值")


def _response(status, groups=None):
    error = None
    if status in ERRORS:
        message, retryable = ERRORS[status]
        error = {"code": status, "message": message, "retryable": retryable}
    return {"status": status, "ingredient_groups": groups if groups is not None else [], "error": error,
            "manual_entry_available": True}


def _upstream_failure(status, finish_reason, http_status):
    # 供應商錯誤優先於本文解析，截斷片段不進候選草稿。
    if http_status in (408, 504) or status in ("api_timeout", "timeout"):
        return "api_timeout"
    if http_status in (402, 429) or status in ("quota_exceeded", "rate_limited", "resource_exhausted"):
        return "quota_exceeded"
    if (isinstance(http_status, int) and http_status >= 400
            or status in ("provider_error", "service_unavailable", "transport_error", "inference_error", "unverified_free_route")):
        return "service_unavailable"
    if finish_reason in ("length", "MAX_TOKENS") or status in ("truncated", "max_tokens"):
        return "max_tokens"
    if status == "json_parse_error":
        return status
    if status in ("invalid_output", "invalid") or finish_reason not in (None, "stop", "STOP"):
        return "invalid_output"
    if status not in (None, "ok", "no_detection"):
        return "service_unavailable"
    return None


def _valid_item(item, variant):
    if not isinstance(item, dict):
        return False
    if variant == "A":
        if item.keys() != A_FIELDS or not isinstance(item["name"], str):
            return False
        qty = item["quantity"]
        text = item["other_text"]
        return ((qty is None or type(qty) is int)
                and isinstance(text, list) and len(text) <= 6 and all(isinstance(value, str) for value in text)
                and all(item[field] is None or isinstance(item[field], str) for field in ("unit", *PACKAGING_FIELDS)))
    if not item.keys() <= E_FIELDS or not isinstance(item.get("candidates"), list):
        return False
    return (1 <= len(item["candidates"]) <= 3
            and all(isinstance(value, str) and value for value in item["candidates"])
            and all(isinstance(item[field], str) and item[field] for field in item.keys() - {"candidates"}))


class IntakeAdapter:
    """在程序啟動時讀入候選資料，後續單純轉接已得到的回答。"""

    def __init__(self, seed_directory=DEFAULT_SEEDS):
        folder = Path(seed_directory)
        with (folder / "ingredients.json").open(encoding="utf-8-sig") as stream:
            self._foods = {row["name_zh"]: row for row in json.load(stream)}
        self._mappings = defaultdict(set)
        self._detailed_names = set()
        self._pending = defaultdict(set)
        with (folder / "name_mappings.json").open(encoding="utf-8-sig") as stream:
            for row in json.load(stream):
                alias = _name_key(row["alias"])
                standard = row["standard_food_candidate"]
                if standard:
                    if standard not in self._foods:
                        raise ValueError(f"既有名稱對照缺少食材候選：{standard}")
                    self._mappings[alias].add(standard)
                    if row["relationship"] == "細部名稱 → 基本類別":
                        self._detailed_names.add(alias)
                else:
                    self._pending[alias].update(row["possible_targets"])

    def _candidate(self, original_name):
        alias = _name_key(original_name)
        targets = self._mappings.get(alias, set())
        possible = self._pending.get(alias, set()) | targets
        # 待核詞及衝突映射只能列可能基本類，禁止自動補上正式識別值。
        resolved = len(targets) == 1 and alias not in self._pending
        name = next(iter(targets)) if resolved else None
        food = self._foods[name] if name else {}
        return {"original_name": original_name, "basic_name": name,
                "detailed_name": original_name if name and alias in self._detailed_names else None,
                "mapping_status": "mapped" if name else "ambiguous" if possible else "unmapped",
                "possible_basic_names": sorted(possible) if not name else [],
                "category_name_candidate": food.get("category_name_candidate"),
                "ai_label_candidate": food.get("ai_label"),
                "ingredient_id": None, "category_id": None}

    def _group(self, position, item, variant):
        names = [item["name"]] if variant == "A" else item["candidates"]
        candidates = [self._candidate(name) for name in names]
        reasons = []
        if len({_name_key(name) for name in names}) > 1:
            reasons.append("multiple_candidates")
        for state in ("ambiguous", "unmapped"):
            if any(candidate["mapping_status"] == state for candidate in candidates):
                reasons.append(f"{state}_name")
        # 包裝原文歸屬於整組，使用者選定候選後再確認證據。
        return {"position": position, "candidates": candidates, "review_reasons": reasons,
                "quantity_candidate": item.get("quantity"), "unit_candidate": item.get("unit"),
                "packaging_evidence": {field: item.get(field) for field in PACKAGING_FIELDS}}

    def adapt(self, raw, *, variant, provider_status=None, finish_reason=None, http_status=None):
        """接收 A／E JSON 文字或已解出的字典，回傳只供確認的草稿。"""
        if variant not in ("A", "E"):
            raise ValueError("variant 必須是 A 或 E。")
        failure = _upstream_failure(provider_status, finish_reason, http_status)
        if failure:
            return _response(failure)
        if isinstance(raw, str):
            try:
                raw = json.loads(raw, object_pairs_hook=_unique_object, parse_constant=_reject_constant)
            except ValueError:
                return _response("json_parse_error")
        elif not isinstance(raw, (dict, list)):
            return _response("json_parse_error")
        if (not isinstance(raw, dict) or raw.keys() != {"ingredients"} or not isinstance(raw["ingredients"], list)
                or not all(_valid_item(item, variant) for item in raw["ingredients"])):
            return _response("invalid_output")
        groups = [self._group(position, item, variant) for position, item in enumerate(raw["ingredients"], 1)]
        status = "no_detection" if not groups else "needs_confirmation" if any(g["review_reasons"] for g in groups) else "ok"
        return _response(status, groups)

    def adapt_record(self, record, *, variant):
        """重播既有批次或手機匯出，只讀原文及必要的供應商狀態。"""
        return self.adapt(record.get("raw", record.get("raw_answer")), variant=variant,
                          provider_status=record.get("status"), finish_reason=record.get("finish_reason"),
                          http_status=record.get("http_status"))

    def add_display_names(self, recognition):
        """為確認流程加入顯示名稱，沿用已取得的原始候選及包裝證據。"""
        from .intake_names import display_name

        for group in recognition["ingredient_groups"]:
            for candidate in group["candidates"]:
                candidate["display_name"] = display_name(candidate, self._candidate)
