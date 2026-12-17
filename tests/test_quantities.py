"""食材數量欄位驗證與依人數換算食譜份量（不連資料庫）。"""
from fractions import Fraction
import pytest
from pydantic import ValidationError
from backend.inventory_schemas import IngredientCreate,IngredientPatch
from backend.recipe_rules import scale_quantity,catalog_recipes

BASE=dict(name="蛋",storage="refrigerated")

def test_ingredient_quantity_optional_and_paired():
    assert IngredientCreate(**BASE).quantity is None
    row=IngredientCreate(**BASE,quantity=12,unit=" 顆 ")
    assert (float(row.quantity),row.unit)==(12.0,"顆")
    assert float(IngredientCreate(**BASE,quantity=0.25,unit="公斤").quantity)==0.25
    for bad in ({"quantity":2},{"unit":"顆"},{"quantity":2,"unit":None},{"quantity":None,"unit":"顆"},
                {"quantity":0,"unit":"顆"},{"quantity":-1,"unit":"顆"},{"quantity":100000.01,"unit":"顆"},
                {"quantity":1.234,"unit":"顆"},{"quantity":"2","unit":"顆"},{"quantity":True,"unit":"顆"},
                {"quantity":float("nan"),"unit":"顆"},{"quantity":1,"unit":""},{"quantity":1,"unit":"x"*17}):
        with pytest.raises(ValidationError): IngredientCreate(**BASE,**bad)
    assert float(IngredientCreate(**BASE,quantity=100000,unit="克").quantity)==100000

def test_patch_quantity_clear_and_pair():
    cleared=IngredientPatch(quantity=None,unit=None)
    assert cleared.model_dump(exclude_unset=True)=={"quantity":None,"unit":None}
    assert IngredientPatch(quantity=3,unit="包").model_dump(exclude_unset=True)["unit"]=="包"
    for bad in ({"quantity":3},{"unit":"包"},{"quantity":None},{"unit":None},{"quantity":3,"unit":None}):
        with pytest.raises(ValidationError): IngredientPatch(**bad)

@pytest.mark.parametrize("q,unit,factor,want",[
    (3,"顆",Fraction(2),6),(150,"克",Fraction(2),300),(1,"塊",Fraction(2),2),
    (3,"顆",Fraction(3,2),4.5),(1,"塊",Fraction(3,2),1.5),
    (5,"g",Fraction(3,2),8),(7,"毫升",Fraction(3,2),10),(13,"ml",Fraction(1,2),7),(30,"ml",Fraction(1,2),15),(25,"克",Fraction(3,5),15),(1,"克",Fraction(1,4),1),
    (1,"大匙",Fraction(1,4),0.5),(1,"小匙",Fraction(3,2),1.5),(1,"杯",Fraction(5,4),1.5),
    (0.3,"公斤",Fraction(3,2),0.5),(2,"斤",Fraction(1,3),0.7),(0.1,"公斤",Fraction(1,4),0.1),
])
def test_scale_rounding(q,unit,factor,want):
    assert scale_quantity(q,unit,factor)==want

def test_unscaled_cases_keep_original():
    assert scale_quantity(1,"適量",Fraction(2))==1
    assert scale_quantity(1.234,"克",Fraction(1))==1.234

def row(**kw):
    return {"title":"番茄炒蛋","difficulty":"easy","minutes":10,"servings":2,"tags":[],"steps":["炒"],"required_kitchenware":[],
            "ingredients":[{"name":"雞蛋","quantity":3,"unit":"顆"},{"name":"番茄","quantity":150,"unit":"克"},
                           {"name":"豆腐","quantity":1,"unit":"塊"},{"name":"鹽","quantity":1,"unit":"適量"}],**kw}

def recommend(rows,servings):
    data={"servings":servings,"exclude_dislikes":True,"allow_missing":True,"difficulty":"all"}
    foods=[{"id":1,"name":"雞蛋","expiry_date":None}]
    return catalog_recipes(rows,data,foods,[],[])

def amounts(recipe):
    return [(i["quantity"],i["unit"]) for i in recipe["ingredients"]]

def test_catalog_scaled_by_servings():
    four,=recommend([row()],4)
    assert four["servings"]==4 and four["base_servings"]==2
    assert amounts(four)==[(6,"顆"),(300,"克"),(2,"塊"),(1,"適量")]
    three,=recommend([row()],3)
    assert amounts(three)[0]==(4.5,"顆") and amounts(three)[2]==(1.5,"塊")
    two,=recommend([row()],2)
    assert amounts(two)==[(3,"顆"),(150,"克"),(1,"塊"),(1,"適量")]

def test_external_not_scaled():
    ext,=recommend([row(source="TheMealDB",source_url="https://www.themealdb.com/meal/1")],4)
    assert ext["base_servings"] is None and ext["servings"]==4
    assert amounts(ext)==[(3,"顆"),(150,"克"),(1,"塊"),(1,"適量")]
