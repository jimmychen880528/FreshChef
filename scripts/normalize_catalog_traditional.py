"""將食譜目錄常見簡體字轉為繁體；來源原文仍以 source_url 保存。"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend.kernel.db import transaction
from backend.models import RecipeCatalog
from sqlalchemy import select

try:
    from opencc import OpenCC
    _converter=OpenCC("s2twp")
except ImportError:
    _converter=None

# 針對本批中文食譜常見字；不改動來源網址與授權資訊。
TABLE=str.maketrans("酱鱼鸡汤饭凉丝东锅烧红猪黄葱头岛发后园类鸡云门开气广级国华实将带龙炉贝虾烧杂盐苏过这种仅为里网与爱", "醬魚雞湯飯涼絲東鍋燒紅豬黃蔥頭島發後園類雞雲門開氣廣級國華實將帶龍爐貝蝦燒雜鹽蘇過這種僅為裡網與愛")

def traditional(value):
    if not isinstance(value,str): return value
    return _converter.convert(value) if _converter else value.translate(TABLE)

def main():
    with transaction() as s:
        rows=list(s.scalars(select(RecipeCatalog)))
        for r in rows:
            r.title=traditional(r.title)
            r.ingredients=[{**i,"name":traditional(i.get("name",""))} for i in (r.ingredients or [])]
            r.steps=[traditional(x) for x in (r.steps or [])]
        print(f"已轉換 {len(rows)} 筆食譜的顯示文字")

if __name__ == "__main__": main()
