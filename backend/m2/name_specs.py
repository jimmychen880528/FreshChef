"""名稱顯示使用的既有規格邊界。"""

import re

SPEC = r"去皮|去骨|不帶皮|帶皮|帶骨|含皮|切片|切丁|切塊|切絲|刨絲|去殼|帶殼|去膜|帶膜|去籽"
SPEC_PREFIX = re.compile(rf"^(?:{SPEC})")
SPEC_SUFFIX = re.compile(rf"(?:{SPEC}|\d+(?:\.\d+)?\s*(?:kg|g|公斤|公克|克))$", re.I)


def split_specs(value):
    # 僅從名稱邊界取完整規格，保持切片部位、品種及中間字詞。不跨包裝欄位推斷。
    text = value
    leading, trailing = [], []
    while hit := SPEC_PREFIX.search(text):
        leading.append(hit[0])
        text = text[hit.end():].strip()
    while hit := SPEC_SUFFIX.search(text):
        trailing.insert(0, hit[0])
        text = text[:hit.start()].strip()
    return text, leading + trailing
