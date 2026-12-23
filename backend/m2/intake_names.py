"""食材候選的共用顯示規則，保留來源證據及既有主檔映射。"""

import re

from .ingredient_classification import classify_ingredient, ingredient_name_key
from .name_specs import split_specs

UNKNOWN_NAME = "待確認食材"
# 只處理已知的標示及名稱邊界。顯示可接受有明確食材語義的未登錄名稱。
_PREFIX = re.compile(r"^(?:特級|優選|精選|有機|國產|台灣產|臺灣產|冷凍|冷藏|某品牌|[\w]{1,12}品牌[:：]|盒裝|袋裝|(?:商品名稱|產品名稱|品名)\s*:)\s*")
_METADATA = re.compile(r"^(?:品牌|廠牌|廠商|製造商|供應商|產地|行銷|宣傳|廣告|brand|manufacturer)\s*:", re.I)
_SLOGAN = re.compile(r"^(?:限時特價|買一送一|促銷中|熱銷中)[!！]?$")
_WEIGHT = re.compile(r"\d+(?:\.\d+)?\s*(?:kg|g|公斤|公克|克)$", re.I)
_MEAT_FORM = re.compile(r"^(?:豬|雞|牛|羊|鴨)(?:肉[片丁塊絲]|絞肉)$")
_APPROVED_DETAILS = {"豬五花肉"}
_DISPLAY_ONLY_SPECS = {"去皮", "去骨", "不帶皮", "帶皮", "帶骨", "含皮"}
_FOOD_ENDING = re.compile(
    r"[\u3400-\u9fff]{1,13}(?:豆腐|菇|菜花|菜|瓜|薯|芋|豆|麥|米|麵|蛋|肉|肉片|肉丁|肉絲|肉塊|魚|蝦|蟹|貝|"
    r"蛤|鮑|蚵|蠔|莓|果|果仁|籽|芽|梨|桃|李|橘|柚|柑|茄|蒻|香草|芹|椒粒|椒|乳|奶|酪|油|醬|醋|鹽|粉)"
)
_OPAQUE_FOOD_NAMES = {"巴西里", "迷迭香", "百里香", "肉片", "香草", "土豆", "鮪魚罐頭", "罐裝鮪魚", "蝦", "蟹", "菇類", "新鮮菇類", "魚", "肉", "豆", "蛋"}
_NOT_A_FOOD_LABEL = re.compile(
    r"品牌|廠商|供應商|製造商|公司|商行|牌|產地|未知|不明|不確定|無法|疑似|不是|買一送一|促銷|贈品|"
    r"機油|汽油|煤油|柴油|精油|洗衣粉|漂白粉"
)


def _known_name(text, basic_match, *, basic=True):
    mapped = basic_match(text)
    if mapped["mapping_status"] == "ambiguous":
        # 基本食材有歧義時，禁止借用其映射。只有獨立命中的精確原名可直接沿用。
        if classify_ingredient(text)["name"] == text:
            return text
        return None
    classification = classify_ingredient(text)
    if classification["name"]:
        return classification["name"]
    if text in _APPROVED_DETAILS or _MEAT_FORM.fullmatch(text):
        return text
    return mapped["detailed_name"] or (mapped["basic_name"] if basic else None)


def _resolve(text, basic_match, *, allow_unmapped=False):
    name = _known_name(text, basic_match, basic=False)
    if name:
        return name
    original = text
    while prefix := _PREFIX.match(text):
        text = text[prefix.end():]
    base, specs = split_specs(text)
    if specs and all(spec in _DISPLAY_ONLY_SPECS or _WEIGHT.fullmatch(spec) for spec in specs):
        text = base
    if text and (name := _known_name(text, basic_match)):
        return name
    if original != text and (name := _known_name(original, basic_match)):
        return name
    # 只提供可閱讀的候選，未知詞不由此取得主檔映射或正式 ID。
    if allow_unmapped and not _NOT_A_FOOD_LABEL.search(text):
        if text in _OPAQUE_FOOD_NAMES or _FOOD_ENDING.fullmatch(text):
            return text
    return None


def display_name(candidate, basic_match):
    # 重用 Mobile 的分段過濾意圖。當段內容無法判定，不回退成帶品牌的原文。
    parts = {ingredient_name_key(part) for part in re.split(r"[|｜;；\n]", candidate["original_name"])}
    parts = {part for part in parts if part and not _METADATA.match(part) and not _SLOGAN.fullmatch(part)}
    name = _resolve(next(iter(parts)), basic_match, allow_unmapped=True) if len(parts) == 1 else None
    return "大蒜" if name == "蒜頭" else name


def candidate_reference_name(candidate):
    """顯示用語可統一，分類及唯讀查詢仍沿用原本的查找名稱。"""
    name = candidate.get("display_name")
    if name == "大蒜":
        return "蒜頭"
    return name


def candidate_classification(candidate):
    """保留 v1 分類，主檔歧義詞只可保有獨立命中的精確品名。"""
    name = candidate_reference_name(candidate) or candidate["original_name"]
    classification = classify_ingredient(name)
    if candidate["mapping_status"] == "ambiguous" and classification["name"] != name:
        return classify_ingredient(None)
    return classification
