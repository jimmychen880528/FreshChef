"""獨立驗證輸入、AI 候選、保守限制、圖片清理與重送指紋。"""
import copy,io,itertools,unittest
from datetime import date,timedelta
from PIL import Image,PngImagePlugin
from pydantic import ValidationError
from backend.recipes.interface.schemas import RecipeRequest, CompleteRecipe
from backend.recipes.domain.rules import rank_recipes, completion_hash, conflict, missing_ingredients, usable_tools, kitchenware_note
from backend.recipes.application.validation import validate_candidate
from backend.intake.infrastructure.image_rules import clean_image, validate_result, ImageInputError, MAX_FILE

TODAY=date(2026,12,12)
UUID="123e4567-e89b-42d3-a456-426614174000"
FOODS=[{"id":1,"name":"雞蛋","expiry_date":TODAY},{"id":2,"name":"番茄","expiry_date":TODAY+timedelta(days=4)}]
TOOLS=[{"id":7,"name":"炒鍋"}]
BASE={"title":"番茄炒蛋","difficulty":"easy","minutes":10,"ingredients":[{"name":"雞蛋","quantity":2,"unit":"顆"},{"name":"番茄","quantity":1.5,"unit":"顆"}],"steps":["打散雞蛋，與番茄一起煮熟"],"kitchenware_ids":[7]}
def req(**kwargs): return RecipeRequest(servings=2,**kwargs).model_dump(exclude_none=True)
def validate(raw=None,data=None,foods=FOODS,tools=TOOLS,restrictions=()):
    return validate_candidate(raw if raw is not None else BASE,data if data is not None else req(),foods,tools,restrictions)

class RecipeRules(unittest.TestCase):
    def test_request_default(self):
        self.assertEqual(req()["count"],3);self.assertEqual(req()["difficulty"],"all")
        self.assertNotIn("ingredient_ids",req())
        self.assertEqual(req(ingredient_ids=[])["ingredient_ids"],[])
    def test_bad_request(self):
        for data in ({"servings":0},{"servings":True},{"servings":13},{"servings":"2"},{"servings":2,"count":11},{"servings":2,"count":0},{"servings":2,"apply_preferences":"true"},{"servings":2,"ingredient_ids":[1,1]},{"servings":2,"ingredient_ids":[True]},{"servings":2,"ingredient_ids":None},{"servings":2,"difficulty":"expert"},{"servings":2,"exclude_dislikes":"true"}):
            with self.subTest(data=data),self.assertRaises(ValidationError): RecipeRequest(**data)
    def test_model_valid(self):
        r=validate();self.assertEqual(r["ingredients"][0]["ingredient_id"],1)
        self.assertEqual(r["required_kitchenware"],["炒鍋"]);self.assertEqual(r["ingredients"][1]["quantity"],1.5)
        self.assertTrue(r["warnings"])
    def test_model_cannot_supply_available(self):
        x=copy.deepcopy(BASE);x["ingredients"][0]["available"]=True
        with self.assertRaises(ValidationError): validate(x)
    def test_model_invalid_quantity(self):
        for qty in (0,-1,True,"1",float("nan"),1.2345,1000000):
            x=copy.deepcopy(BASE);x["ingredients"][0]["quantity"]=qty
            with self.subTest(qty=qty),self.assertRaises(ValidationError): validate(x)
    def test_model_invalid_text(self):
        for steps in ([],["\x00"],[""],["x"*2001]):
            x=copy.deepcopy(BASE);x["steps"]=steps
            with self.subTest(steps=str(steps)[:20]),self.assertRaises(ValidationError): validate(x)
    def test_wrong_tool_or_difficulty(self):
        self.assertIsNone(validate(tools=[]));self.assertIsNone(validate(data=req(difficulty="hard")))
    def test_missing(self):
        r=validate(foods=[])
        # 蛋比照調味料：不列缺料（W2 D-1 附註）；番茄要列
        self.assertEqual([i["available"] for i in r["ingredients"]],[True,False])
        self.assertEqual(missing_ingredients(r["ingredients"]),["番茄"])
        self.assertIsNone(validate(data=req(allow_missing=False),foods=[]))
    def test_allergy_not_disabled(self):
        self.assertIsNone(validate(data=req(exclude_dislikes=False),restrictions=[{"kind":"allergen","name":"蛋"}]))
        self.assertTrue(conflict(["板豆腐"],[{"kind":"allergen","name":"豆漿"}]))
        self.assertTrue(conflict(["奶油炒菜"],[{"kind":"allergen","name":"牛奶"}]))
    def test_avoid_control(self):
        restrict=[{"kind":"avoid","name":"番茄"}]
        self.assertIsNone(validate(restrictions=restrict))
        self.assertTrue(any("忌口" in x for x in validate(data=req(exclude_dislikes=False),restrictions=restrict)["warnings"]))
    def test_duplicate_names(self):
        x=copy.deepcopy(BASE);x["ingredients"].append(x["ingredients"][0])
        with self.assertRaises(ValueError): validate(x)
    def test_prioritize_expiring(self):
        # 雞蛋今天到期（即期），番茄 4 天後、洋蔥 5 天後；鹽為常備調味料，不計入比例與已有數。
        foods=FOODS+[{"id":3,"name":"洋蔥","expiry_date":TODAY+timedelta(days=5)}]
        egg=validate({**BASE,"title":"水煮蛋","ingredients":[{"name":"雞蛋","quantity":2,"unit":"顆"},{"name":"鹽","quantity":1,"unit":"克"}]},foods=foods)
        soup=validate({**BASE,"title":"番茄洋蔥湯","ingredients":[{"name":"番茄","quantity":1,"unit":"顆"},{"name":"洋蔥","quantity":1,"unit":"顆"}]},foods=foods)
        # 勾選：比例相同（都齊全）時，即期數優先於已有數。
        for order in ([soup,egg],[egg,soup]):
            self.assertEqual(rank_recipes(list(order),req(count=2),foods,TODAY),[egg,soup])
            # 未勾選：只看非調味料的已有數（2>1），鹽不加分。
            self.assertEqual(rank_recipes(list(order),req(count=2,prioritize_expiring=False),foods,TODAY),[soup,egg])
    def test_complete_always_first_and_ratio(self):
        foods=FOODS+[{"id":3,"name":"洋蔥","expiry_date":TODAY+timedelta(days=5)}]
        def r(title,names):
            return validate({**BASE,"title":title,"ingredients":[{"name":n,"quantity":1,"unit":"份"} for n in names]},foods=foods)
        complete=[r("番茄湯",["番茄","鹽","醬油"]),r("洋蔥炒蛋",["洋蔥","雞蛋"])]
        partial=[r("雞蛋炒肉",["雞蛋","豬肉"]),r("番茄洋蔥牛肉",["番茄","洋蔥","牛肉"]),r("牛排",["牛肉","黑胡椒"])]
        self.assertEqual([missing_ingredients(x["ingredients"]) for x in complete+partial],[[],[],["豬肉"],["牛肉"],["牛肉"]])
        for flag in (True,False):
            for perm in itertools.permutations(complete+partial):
                top=rank_recipes(list(perm),req(count=5,prioritize_expiring=flag),foods,TODAY)
                self.assertEqual({x["title"] for x in top[:2]},{"番茄湯","洋蔥炒蛋"})
                # 部分符合組內依比例：2/3 > 1/2（即期的雞蛋也不能越過比例）> 0。
                self.assertEqual([x["title"] for x in top[2:]],["番茄洋蔥牛肉","雞蛋炒肉","牛排"])
    def test_kitchenware_never_excludes_and_four_groups(self):
        tools=[{"id":7,"name":"炒鍋"},{"id":8,"name":"烤箱"}]
        def r(title,names,tool):
            return validate({**BASE,"title":title,"kitchenware_ids":[tool],"ingredients":[{"name":n,"quantity":1,"unit":"份"} for n in names]},
                            data=req(kitchenware_ids=[7]),tools=tools)
        g1=r("番茄炒蛋",["番茄","雞蛋"],7);g2=r("烤番茄蛋",["番茄","雞蛋"],8)
        g3=r("雞蛋炒肉",["雞蛋","豬肉"],7);g4=r("烤雞蛋肉",["雞蛋","豬肉"],8)
        self.assertTrue(all((g1,g2,g3,g4)))  # 未勾選的烤箱不再讓候選被丟棄
        usable=usable_tools({7,8},[7])
        self.assertEqual(usable,{7});self.assertEqual(usable_tools({7,8},[]),{7,8});self.assertEqual(usable_tools({7},[7,8]),{7})
        for flag in (True,False):
            for perm in itertools.permutations([g1,g2,g3,g4]):
                self.assertEqual(rank_recipes(list(perm),req(count=4,prioritize_expiring=flag),FOODS,TODAY,usable),[g1,g2,g3,g4])
        note=kitchenware_note(copy.deepcopy(g2),{7,8},[7])["warnings"][-1]
        self.assertEqual(note,"需要：烤箱（未勾選）")
        self.assertEqual(kitchenware_note(copy.deepcopy(g2),{7},[])["warnings"][-1],"需要：烤箱（你目前沒有）")
        self.assertEqual(kitchenware_note(copy.deepcopy(g1),{7},[])["warnings"],g1["warnings"])
    def test_primary_ingredient_ignored(self):
        # schema 仍接受，validate_candidate 不再用它過濾。
        self.assertIsNotNone(validate(data=req(primary_ingredient_id=999)))
    def test_completion_hash(self):
        a={"ingredient_id":1,"stock_status":"remaining"};b={"ingredient_id":2,"stock_status":"depleted"}
        one=CompleteRecipe(request_id=UUID,consumptions=[a,b]);two=CompleteRecipe(request_id=UUID.upper(),consumptions=[b,a])
        self.assertEqual(completion_hash(one,1),completion_hash(two,1))
        self.assertNotEqual(completion_hash(one,1)[1],completion_hash(two,2)[1])
        for items in ([],[a,a],[{"ingredient_id":1,"stock_status":"partial"}]):
            with self.assertRaises(ValidationError): CompleteRecipe(request_id=UUID,consumptions=items)
        with self.assertRaises(ValidationError): CompleteRecipe(request_id="invalid",consumptions=[a])

class RecognitionRules(unittest.TestCase):
    def test_clean_removes_metadata(self):
        b=io.BytesIO();meta=PngImagePlugin.PngInfo();meta.add_text("note","private")
        Image.new("RGB",(20,20)).save(b,"PNG",pnginfo=meta)
        mime,raw=clean_image(b.getvalue());self.assertEqual(mime,"image/jpeg")
        with Image.open(io.BytesIO(raw)) as im: self.assertNotIn("note",im.info);self.assertEqual(im.size,(20,20))
    def test_bad_image(self):
        for raw,status in ((b"",400),(b"bad",415),(b"x"*(MAX_FILE+1),413)):
            with self.subTest(status=status),self.assertRaises(ImageInputError) as e:clean_image(raw)
            self.assertEqual(e.exception.status,status)
    def test_candidates(self):
        x=validate_result({"items":[{"name":" 雞蛋 ","confidence":0.3,"alternatives":["鴨蛋","雞蛋","鴨蛋"],"expiry_date":"2026-02-30"}]})
        self.assertEqual(x["items"][0],{"name":"雞蛋","confidence":0.3,"alternatives":["鴨蛋"],"expiry_date":None})
        self.assertEqual(validate_result({"items":[]}),{"items":[]})
    def test_invalid_candidates(self):
        for confidence in (True,-1,2,float("nan"),"0.5"):
            with self.assertRaises(ValueError): validate_result({"items":[{"name":"蛋","confidence":confidence,"alternatives":[]}]})
        for extra in ({"alternatives":["a","b","c","d"]},{"name":"\x00"},{"name":"x"*81}):
            with self.assertRaises(ValueError):validate_result({"items":[{"name":"蛋","confidence":0.5,"alternatives":[],**extra}]})

if __name__=="__main__": unittest.main()
