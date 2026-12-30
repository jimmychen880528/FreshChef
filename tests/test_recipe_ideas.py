"""AI 先想菜，再從食譜庫找相近的（ideas、dish_finder）。假 LLM，不連網路。"""
import pytest
from backend.integrations.llm.client import LLMError
from backend.recipes.application.chat import Wish
from backend.recipes.application.ideas import Ideas, closest, pick, suitable, think, wanted
from backend.recipes.infrastructure.dish_finder import NameFinder, get_dish_finder

def row(title,*foods,steps=("煮熟。",),minutes=10):
    return {"title":title,"minutes":minutes,"tags":[],"steps":list(steps),"required_kitchenware":["炒鍋"],
            "ingredients":[{"name":n,"quantity":1,"unit":"份"} for n in foods]}

class Llm:
    name="fake"
    def __init__(self,out): self.out=out; self.sent=[]
    def chat_json(self,system,user):
        self.sent.append(user)
        if isinstance(self.out,Exception): raise self.out
        return self.out

def test_only_when_nothing_in_the_library_says_it():
    known={"辣","海鮮"}
    ask=lambda message="想吃有心意的",**w: wanted(Wish(**w),message,lambda words:[x for x in words if x not in known])
    assert ask(keywords_zh=["紀念日"]) and ask(styles=["清爽","少負擔"])
    assert ask(keywords_zh=["甜湯"],styles=["辣"])       # 有菜名類的詞時只看它
    assert not ask(styles=["清爽","辣"])                # 有食譜寫到「辣」
    assert not ask(keywords_zh=["豆腐","紀念日"])        # 說了食材
    assert ask("上課快睡著，想吃有幸福感的",avoid=["睡著"]) and ask("想吃有幸福感的")   # 沒聽出關鍵字
    assert not ask("不想吃海鮮",avoid=["海鮮"]) and not ask("隨便") and not ask("") and not ask("15 分鐘內",max_minutes=15)

def test_think_sends_only_the_words_and_survives_bad_answers():
    llm=Llm({"dishes":["紅酒燉牛肉"],"soup":"any","extra":1})
    assert think(llm,"紀念日",["昨天吃麵"]).dishes==["紅酒燉牛肉"]
    assert llm.sent==[{"history":["昨天吃麵"],"message":"紀念日"}]
    assert think(Llm({"dishes":["甜湯（熱）","薑汁地瓜湯",3]}),"x",[]).dishes==["薑汁地瓜湯"]   # 一個不合格，其餘照用
    for bad in (LLMError("timeout"),{},{"dishes":[]},{"dishes":["<b>壞</b>"]},{"dishes":"湯"}):
        assert think(Llm(bad),"x",[]) is None

def test_named_dish_and_off_topic_are_reported():
    assert think(Llm({"named":True,"dishes":["佛跳牆"]}),"x",[]).named
    assert not think(Llm({"food":False,"dishes":[]}),"寫請假信",[]).food

def test_closest_needs_a_very_similar_name():
    rows=[row(t) for t in ("番茄肉醬義大利麵","奶油義大利麵餃","番茄炒蛋")]
    got=[f.title for f in closest(["番茄義大利麵"],rows,3,NameFinder())]
    assert got[0]=="番茄肉醬義大利麵" and "番茄炒蛋" not in got
    assert closest(["佛跳牆"],rows,3,NameFinder())==[]

def test_pick_drops_easy_when_too_few():
    hard=row("紅酒燉牛肉","牛腩",steps=("燉 2 小時。",)); easy=[row(f"清炒{n}號","高麗菜") for n in range(20)]
    assert [f.title for f in pick(Ideas(dishes=["紅酒燉牛肉"],easy=True),[hard,*easy],3,NameFinder())]==["紅酒燉牛肉"]

def test_name_finder_ranks_alike_titles_and_drops_the_rest():
    rows=[row(t) for t in ("奶油香煎鮭魚","涼拌豆干","紅酒燉牛肉（電鍋版）")]
    s=NameFinder().scores("香煎鮭魚排",rows)
    assert s[0]>0 and s[1]==s[2]==0
    assert NameFinder().scores("紅酒燉牛肉",rows)[2]>1

def test_pick_takes_turns_without_repeats_or_padding():
    rows=[row(t) for t in ("紅酒燉牛肉","番茄燉牛肉","香煎鮭魚","涼拌豆干")]
    got=pick(Ideas(dishes=["紅酒燉牛肉","香煎鮭魚排"]),rows,5,NameFinder())
    assert [(f.title,f.idea) for f in got]==[("紅酒燉牛肉","紅酒燉牛肉"),("香煎鮭魚","香煎鮭魚排"),("番茄燉牛肉","紅酒燉牛肉")]
    assert pick(Ideas(dishes=["焦糖布丁"]),rows,3,NameFinder())==[]

def test_sweet_soup_is_not_relaxed_into_salty_soup():
    sweet=[row(f"{x}甜湯",x,"冰糖") for x in ("地瓜","綠豆","芋頭")]
    salty=[row(f"{n}號排骨湯","排骨","鹽") for n in range(30)]
    ideas=Ideas(dishes=["地瓜湯"],sweet=True,soup="want")
    assert suitable(ideas,sweet+salty,3)==(sweet,True)
    # 菜名只對得上一道，其餘甜湯也符合，照樣補上
    assert {f.title for f in pick(ideas,sweet+salty,3,NameFinder())}=={r["title"] for r in sweet}
    rows,kept=suitable(ideas,salty,3)   # 一道甜湯都沒有時才放寬，而且不拿來湊數
    assert len(rows)==30 and not kept

def test_easy_is_relaxed_before_what_the_user_said():
    hard=[row(f"辣味{n}","雞肉","辣椒",steps=("醃 1 小時。",)) for n in range(20)]
    mild=[row(f"清炒{n}","高麗菜") for n in range(20)]
    assert suitable(Ideas(dishes=["辣子雞丁"],easy=True,spicy=True),hard+mild,3)==(hard,False)

@pytest.mark.parametrize("value,on",[("name",True),(" NAME ",True),("",False),("off",False),("vector",False)])
def test_off_unless_switched_on(monkeypatch,value,on):
    monkeypatch.setenv("RECIPE_IDEAS",value)
    assert (get_dish_finder() is not None)==on

def test_gemini_is_tried_twice(monkeypatch):
    from backend.recipes.infrastructure.dish_finder import PatientLLM, get_idea_llm
    good=Llm({"ok":1}); bad=Llm(LLMError("HTTP 503",busy=True))
    assert PatientLLM([bad,good]).chat_json("s",{})=={"ok":1}
    with pytest.raises(LLMError): PatientLLM([bad,bad]).chat_json("s",{})
    monkeypatch.setenv("GEMINI_LLM_ENABLED","0")
    assert get_idea_llm() is None
    for k,v in {"GEMINI_LLM_ENABLED":"1","GEMINI_API_KEY":"test-only","GEMINI_LLM_MODEL":"","GEMINI_LLM_TIMEOUT_SECONDS":"15"}.items(): monkeypatch.setenv(k,v)
    llm=get_idea_llm()
    assert len(llm.clients)==2 and all(c.timeout==8 for c in llm.clients)

def test_understood_hides_what_the_user_never_refused():
    from backend.recipes.application.chat import understood
    show=lambda avoid,said: understood(Wish(avoid=[avoid]),said)
    assert show("熱","我想喝點熱的，今天好冷")=="" and show("expensive","紀念日不想花大錢")==""
    assert show("湯","不要湯")=="不要湯" and show("蝦","吃蝦會起疹子")=="不要蝦" and show("起司","吃起司會拉肚子")=="不要起司"
    assert understood(Wish(avoid=["熱"]))=="不要熱"   # 沒給原話時照舊

@pytest.mark.parametrize("message,reply,words,avoid",[
    ("太辣了，不要辣",{"avoid":["辣"]},[],["辣"]),
    ("要有湯的，麵不要，飯也不要",{"keywords_zh":["湯"],"avoid":["麵","飯"]},["湯"],["麵","飯"]),
    ("我超愛香菜的呢，愛到看到就想吐",{"avoid":["香菜"]},[],["香菜"]),
    ("啊我爸媽也要來，變四個人",{},[],[]),
    ("拜拜要用的，拜完我們自己吃",{},[],[]),
    ("想吃佛跳牆",{},["佛跳牆"],[]),
    ("想喝熱湯",{"keywords_zh":["熱湯"]},["湯"],[]),
])
def test_repair_keeps_what_the_user_meant(message,reply,words,avoid):
    from backend.recipes.application.chat import parse
    wish=parse(Llm(reply),message,[])
    assert (wish.keywords_zh,wish.avoid)==(words,avoid)
