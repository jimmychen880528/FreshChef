"""「這段文字講的是不是這個食材」：對話推薦用。解決「問番茄卻出現番茄醬」這類語意錯誤。

規則：
- 食材後面接「醬、汁、粉、油…」就是另一種東西（番茄醬、花生油、玉米粉），不算提到這個食材。
- 單字食材常是別的詞的一部分（雞→雞蛋、牛→牛奶、蔥→洋蔥），先把那些詞拿掉再比對。
使用者真的說「番茄醬」時，關鍵字就是「番茄醬」，照樣比對得到。
"""
import re
from .synonyms import norm

# 接在食材後面就變成調味料或加工品的字。「粉蒸」「油菜」「油豆腐」「汁多」等不是加工品，排除。
PROCESSED=r"(?:醬|膏|糊|泥狀|精(?!華)|露|乳(?!酪)|汁(?!多)|粉(?!蒸|絲|條)|油(?!菜|豆腐|麥|炸|煎|燜|亮)|罐頭|高湯|風味)"
_PROCESSED=re.compile(PROCESSED)

# 單字（或短詞）→ 含有這個字、但不是這種食材的詞。
NOT_THIS={
    "雞":("雞蛋","素雞","雞尾酒","田雞"),"牛":("牛奶","牛番茄","牛蒡","牛軋","蝸牛"),"豬":("豬油",),
    "蔥":("洋蔥","紅蔥"),"米":("玉米","蝦米","米酒","小米椒"),"魚":("魚香","魷魚","章魚","魚露"),
    "蝦":("蝦夷",),"豆":("豆蔻","土豆"),"瓜":("瓜子",),"椒":("胡椒","花椒"),"奶":("奶油白",),
    # 廚具與高湯不是「湯」：食譜標籤有「鍋具:湯鍋」，沒排除的話燉菜全都算湯。
    "湯":("湯鍋","高湯","湯匙","湯包"),"麵":("麵包","麵粉","麵糊","麵筋"),"蛋":("蛋糕",),"肉":("肉桂","肉豆蔻"),
    "炒":("炒鍋",),"烤":("烤箱",),"炸":("氣炸",),"蒸":("蒸籠",),
"豆腐":("雞蛋豆腐","杏仁豆腐"),"花椰菜":("花椰菜米",),
}

def mentions(text,term)->bool:
    """text 是否提到食材（或菜名）term；兩者都會先正規化。"""
    text,term=norm(str(text)),norm(str(term))
    if not term: return False
    for word in NOT_THIS.get(term,()): text=text.replace(norm(word),"\x00")
    start=text.find(term)
    while start>=0:
        if not _PROCESSED.match(text,start+len(term)): return True
        start=text.find(term,start+1)
    return False

def plain_food(word:str,said:str)->str:
    """模型把「番茄」寫成「番茄醬」時改回來：word 去掉加工品字尾後使用者有說、而 word 本身沒說過，就用去尾的寫法。"""
    if norm(word) in norm(said): return word
    m=re.fullmatch(r"(.+?)(?:"+PROCESSED+")",word)
    return m.group(1) if m and norm(m.group(1)) in norm(said) else word

def processed_of(name,term)->bool:
    """name 是不是 term 的加工品（番茄醬之於番茄）。"""
    name,term=norm(str(name)),norm(str(term))
    return bool(term) and name.startswith(term) and bool(_PROCESSED.match(name,len(term)))
