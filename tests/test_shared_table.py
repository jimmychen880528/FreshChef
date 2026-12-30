"""一桌裡有人吃素、其他人要吃葷：葷素都列並標示；過敏與其他限制仍然整桌都排除。"""
import pytest
from backend.food_knowledge.api import diets
from test_pg_chat_blocked_main import env,chat,pytestmark as pg
from test_pg_diets import add,names

@pytest.mark.parametrize("talk,want",[
    (["其中一個吃蛋奶素","其他人要有肉"],["ovo_lacto","shared"]),(["有一位吃素，其他人要吃葷"],["plain","shared"]),
    (["我弟吃全素","其他人想吃雞腿"],["vegan","shared"]),(["其他人要吃肉，一個人吃素"],["plain","shared"]),
    (["其中一個吃蛋奶素"],["ovo_lacto"]),(["其他人要有肉"],[]),(["我吃素","其他人不要吃肉"],["plain"]),
    (["有一位吃素，其他人要吃肉","算了大家都吃素"],["plain"]),(["我對花生過敏，也吃素","其他人要有肉"],["allergy:花生","plain","shared"]),
    (["我吃素","我可以吃肉"],[]),
])
def test_understands_who_eats_what(talk,want):
    state=[]
    for t in talk: state,_=diets.resolve(t,(),state)
    assert sorted(state)==sorted(want) and all(map(diets.valid,state))

def test_words_left_for_search():
    assert diets.without_words("其他人要有肉").strip()=="" and "雞腿" in diets.without_words("其他人想吃雞腿")

VEG="吃蛋奶素的人可以吃"
@pytest.mark.usefixtures("env")
class TestChat:
    pytestmark=pg
    @pytest.mark.parametrize("message",["其他人要有肉","其他人想吃雞腿"])
    @pytest.mark.parametrize("count",[2,3,5])
    def test_lists_both_and_labels(self,env,message,count):
        add(env); out=chat(env,message,count=count,diets=["ovo_lacto"],history=["其中一個吃蛋奶素"])
        veg=[r for r in out["recipes"] if VEG in r["reason"]]; rest=[r for r in out["recipes"] if VEG not in r["reason"]]
        assert veg and rest and out["diets"]==["ovo_lacto","shared"],out["note"]
        for r in veg: assert not names(r)&{"豬絞肉","蛤蜊","牛肉片","高湯","雞腿"},r["title"]
        for r in rest: assert "吃素的人不能吃" in r["reason"]
    def test_allergy_still_covers_everyone(self,env):
        add(env); out=chat(env,"其他人要有肉",count=10,diets=["ovo_lacto","allergy:牛"])
        assert out["recipes"] and not any("牛肉片" in names(r) for r in out["recipes"])
    def test_strict_without_others(self,env):
        add(env); out=chat(env,"其中一個吃蛋奶素",count=10)
        assert out["diets"]==["ovo_lacto"] and not any(names(r)&{"豬絞肉","蛤蜊","牛肉片","高湯","雞腿"} for r in out["recipes"])

@pytest.mark.parametrize("said,want",[("有一位吃素，其他人要吃肉",{}),("其中兩個人不吃牛",{}),("四個人吃飯，其中一個吃素",{"servings":4}),("5個人，有一個人對蝦過敏",{"servings":5}),("一個人吃",{"servings":1}),("四個人都吃素",{"servings":4})])
def test_some_people_is_not_servings(said,want):
    from backend.recipes.application.chat import amounts
    assert amounts(said)==want

@pytest.mark.parametrize("said",["其中一個吃蛋奶素","算了大家都吃素","我弟吃素"])
def test_who_is_not_a_dish(said):
    assert not {"其中","大家"}&{w[:2] for w in diets.without_words(said).split()}
