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

@pytest.mark.parametrize("value,on",[("name",True),(" NAME ",True),("",False),("off",False),("vector",True)])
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


# ── 向量模式：假向量，不需要套件、模型或網路 ──
import math
from backend.recipes.infrastructure import dish_finder as df
from backend.recipes.infrastructure.dish_finder import VectorFinder, VectorStore, recipe_text, text_hash

def unit(*xs):
    n=math.sqrt(sum(x*x for x in xs)); return [x/n for x in xs]

LIGHT,HEAVY,SWEET=unit(1,0,0,0),unit(0,1,0,0),unit(0,0,1,0)

def store_of(rows,vecs):
    data=df.array("f")
    for v in vecs: data.extend(v)
    return VectorStore([text_hash(r) for r in rows],data,4)

def fake_encode(table,calls=None):
    def encode(text):
        if calls is not None: calls.append(text)
        return table[text]
    return encode

def test_recipe_text_is_the_school_format():
    r=row("涼拌小黃瓜","小黃瓜","蒜頭",steps=("切段。","拌勻。"))
    assert recipe_text(r)=="涼拌小黃瓜。食材：小黃瓜、蒜頭。做法：切段。拌勻。"
    assert text_hash(r)==text_hash(dict(r)) and text_hash(r)!=text_hash(row("涼拌小黃瓜","小黃瓜"))

def test_vector_store_round_trip_and_rejects_other_settings(tmp_path):
    rows=[row("涼拌小黃瓜","小黃瓜"),row("紅燒肉","豬肉")]
    store_of(rows,[LIGHT,HEAVY]).save(tmp_path)
    back=VectorStore.load(tmp_path)
    assert back.hashes==[text_hash(r) for r in rows] and back.dim==4
    assert [round(x,4) for x in back.dots(LIGHT,[0,1])]==[1.0,0.0]
    meta=df.json.loads((tmp_path/"meta.json").read_text(encoding="utf-8"))
    (tmp_path/"meta.json").write_text(df.json.dumps({**meta,"max_seq_length":512}),encoding="utf-8")
    with pytest.raises(ValueError,match="max_seq_length"): VectorStore.load(tmp_path)
    with pytest.raises(ValueError): VectorStore(["a","b"],df.array("f",[0.0]*4),4)   # 筆數和向量數不合

def test_vector_finder_ranks_by_meaning_and_drops_unlike():
    rows=[row("涼拌小黃瓜","小黃瓜"),row("紅燒肉","豬肉"),row("拔絲地瓜","地瓜")]
    finder=VectorFinder(store_of(rows,[LIGHT,HEAVY,SWEET]),fake_encode({"清爽小菜":unit(1,0.8,0,0)}))
    s=finder.scores("清爽小菜",rows)
    assert s[0]>s[1]>0 and s[2]==0          # 菜名完全不像也找得到；太不像的給 0
    got=pick(Ideas(dishes=["清爽小菜"]),rows,3,finder)
    assert [f.title for f in got]==["涼拌小黃瓜","紅燒肉"] and got[0].idea=="清爽小菜"

def test_vector_finder_notices_new_or_changed_recipes():
    rows=[row(f"涼拌菜{n}","小黃瓜") for n in range(20)]
    finder=VectorFinder(store_of(rows,[LIGHT]*20),fake_encode({"清爽小菜":LIGHT}))
    changed=[row("涼拌菜0","小黃瓜",steps=("改過的做法。",)),*rows[1:]]
    s=finder.scores("清爽小菜",changed)
    assert s[0]==0 and all(x>0 for x in s[1:])                         # 改過的那道這次當成不像
    many=[row(f"涼拌菜{n}","小黃瓜",steps=("改過。",)) for n in range(3)]+rows[3:]   # 超過 1 成對不上
    assert finder.scores("涼拌菜1",many)==NameFinder().scores("涼拌菜1",many)

def test_vector_finder_falls_back_to_names_when_the_model_fails():
    rows=[row("香煎鮭魚排","鮭魚"),row("紅燒肉","豬肉")]
    def boom(text): raise RuntimeError("模型載入失敗")
    finder=VectorFinder(store_of(rows,[LIGHT,HEAVY]),boom)
    assert finder.scores("香煎鮭魚",rows)==NameFinder().scores("香煎鮭魚",rows) and finder.broken

def test_closest_compares_names_even_in_vector_mode():
    rows=[row("番茄肉醬義大利麵","番茄"),row("涼拌小黃瓜","小黃瓜")]
    calls=[]
    finder=VectorFinder(store_of(rows,[LIGHT,LIGHT]),fake_encode({},calls))
    assert closest(["番茄義大利麵"],rows,3,finder)==closest(["番茄義大利麵"],rows,3,NameFinder())
    assert [f.title for f in closest(["番茄義大利麵"],rows,3,finder)]==["番茄肉醬義大利麵"] and calls==[]

def test_vector_mode_falls_back_to_names_until_everything_is_there(monkeypatch,tmp_path):
    monkeypatch.setenv("RECIPE_IDEAS","vector"); monkeypatch.setenv("RECIPE_VECTOR_DIR",str(tmp_path))
    monkeypatch.delenv("RECIPE_VECTOR_MODEL",raising=False)
    df._finder.cache_clear(); df._unavailable.cache_clear()
    have={"sentence_transformers":False}
    monkeypatch.setattr(df,"has_package",lambda name:have.get(name,False))
    assert type(get_dish_finder()) is NameFinder                      # 沒裝套件
    have["sentence_transformers"]=True
    assert type(get_dish_finder()) is NameFinder                      # 沒有模型
    model=tmp_path/"model"; model.mkdir(); (model/"config.json").write_text("{}")
    monkeypatch.setenv("RECIPE_VECTOR_MODEL",str(model))
    assert type(get_dish_finder()) is NameFinder                      # 沒有向量檔
    store_of([row("紅燒肉","豬肉")],[HEAVY]).save(tmp_path)
    assert type(get_dish_finder()) is VectorFinder
    meta=df.json.loads((tmp_path/"meta.json").read_text(encoding="utf-8"))
    (tmp_path/"meta.json").write_text(df.json.dumps({**meta,"model":"other"}),encoding="utf-8")
    assert type(get_dish_finder()) is NameFinder                      # 向量檔是別的模型算的
    df._finder.cache_clear(); df._unavailable.cache_clear()

def test_build_script_reuses_vectors_and_drops_unused(tmp_path):
    from scripts.build_recipe_vectors import build, plan
    a,b,c=row("涼拌小黃瓜","小黃瓜"),row("紅燒肉","豬肉"),row("拔絲地瓜","地瓜")
    table={recipe_text(a):LIGHT,recipe_text(b):HEAVY,recipe_text(c):SWEET}
    sent=[]
    def encode_many(texts): sent.extend(texts); return [table[t] for t in texts]
    first=build([a,b,b],None,encode_many,batch=1,say=lambda *_:None)
    assert first.hashes==[text_hash(a),text_hash(b)] and len(sent)==2   # 文字相同只算一次
    first.save(tmp_path); old=VectorStore.load(tmp_path)
    assert plan([b,c],old)==([text_hash(b),text_hash(c)],[text_hash(c)],[text_hash(a)])
    sent.clear()
    second=build([b,c],old,encode_many,say=lambda *_:None)
    assert sent==[recipe_text(c)] and second.hashes==[text_hash(b),text_hash(c)]
    assert [round(x,4) for x in second.dots(HEAVY,[0,1])]==[1.0,0.0]

def test_build_script_can_work_in_parts():
    from scripts.build_recipe_vectors import build, plan
    rows=[row(f"涼拌菜{n}","小黃瓜") for n in range(5)]
    encode_many=lambda texts:[LIGHT for _ in texts]
    part=build(rows,None,encode_many,batch=2,say=lambda *_:None,limit=3)
    assert len(part.hashes)==3 and len(plan(rows,part)[1])==2      # 存了 3 道，還差 2 道
    full=build(rows,part,encode_many,say=lambda *_:None)
    assert full.hashes==[text_hash(r) for r in rows] and plan(rows,full)[1]==[]

def test_model_is_loaded_once_even_when_two_requests_arrive_together():
    import threading, time
    from backend.recipes.infrastructure import dish_finder as df
    opened=[]
    def slow_open(source):
        opened.append(source); time.sleep(0.2); return object()
    got=[]
    start=threading.Barrier(2)
    def ask():
        start.wait(); got.append(df.load_model("fake-model",slow_open))
    threads=[threading.Thread(target=ask) for _ in range(2)]
    try:
        for t in threads: t.start()
        for t in threads: t.join()
        assert opened==["fake-model"] and got[0] is got[1]       # 只載入一次，兩邊拿到同一個
        assert df.load_model("fake-model",slow_open) is got[0] and len(opened)==1
    finally:
        df._MODELS.pop("fake-model",None)

def test_dots_multiply_the_whole_matrix_then_pick_rows():
    pytest.importorskip("numpy")
    from backend.recipes.infrastructure import dish_finder as df
    import random
    rng=random.Random(3); dim=8; n=40
    data=df.array("f",[rng.uniform(-1,1) for _ in range(n*dim)])
    store=df.VectorStore([str(i) for i in range(n)],data,dim)
    assert store.matrix is not None
    query=[rng.uniform(-1,1) for _ in range(dim)]
    rows=[7,3,39,3,0]
    plain=[sum(a*b for a,b in zip(store.row(i),query)) for i in rows]
    assert store.dots(query,rows)==pytest.approx(plain,abs=1e-5)
    assert store.dots(query,[])==[]
