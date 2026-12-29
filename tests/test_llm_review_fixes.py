"""D1 偵錯修正：外部食譜的過敏品種比對、英文油炸作法的少油判定、LLM 等待後改用最新庫存。全部離線。"""
import json,threading,unittest
from http.server import BaseHTTPRequestHandler,HTTPServer
from datetime import date,timedelta
from backend.food_knowledge.domain.health import is_low_oil_low_salt
from backend.recipes.application.validation import catalog_recipes
from backend.recipes.infrastructure.mealdb_source import meal_to_row, MealDbRecipeSource, MAX_RESPONSE
from backend.recipes.application.translate import FAILED_NOTE
from backend.recipes.application.candidates import refresh, finish
from backend.recipes.application.rerank import choose, RULE_MODEL
from tests.test_llm_recommend import FakeLLM

DATA={"servings":2,"exclude_dislikes":True,"allow_missing":True,"prioritize_expiring":True,
      "low_oil_low_salt":False,"count":3,"difficulty":"all"}
FOODS=[{"id":1,"name":"雞蛋","expiry_date":date(2026,12,16)+timedelta(days=2)}]

def meal(ingredient,measure="100g",steps="Mix everything.\nCook for 10 minutes."):
    return {"idMeal":"1","strMeal":"Test Dish","strInstructions":steps,"strArea":"British",
            "strIngredient1":"Eggs","strMeasure1":"2",
            "strIngredient2":ingredient,"strMeasure2":measure}

class AllergenVarieties(unittest.TestCase):
    """固定清單讓成員單選「品種」（核桃、鮪魚、葡萄乾…）；英文食材翻不到中文時也要擋。"""
    def test_variety_allergy_blocks_untranslated_external_recipe(self):
        for en,variety in (("Walnuts","核桃"),("Cashew nuts","腰果"),("Tuna","鮪魚"),("Raisins","葡萄乾")):
            with self.subTest(variety=variety):
                row=meal_to_row(meal(en))
                self.assertEqual(catalog_recipes([row],DATA,FOODS,[],[{"kind":"allergen","name":variety}]),[])

    def test_unrelated_allergy_keeps_recipe(self):
        row=meal_to_row(meal("Walnuts"))
        self.assertEqual(len(catalog_recipes([row],DATA,FOODS,[],[{"kind":"allergen","name":"芒果"}])),1)

class EnglishFrying(unittest.TestCase):
    def test_deep_fried_external_recipe_is_not_low_oil(self):
        row=meal_to_row(meal("Vegetable Oil","for frying",steps="Heat the oil.\nDeep fry the eggs until golden."))
        self.assertFalse(is_low_oil_low_salt(row))

    def test_stir_fry_is_not_deep_frying(self):
        row=meal_to_row(meal("Spinach","100g",steps="Stir fry the spinach.\nAdd the eggs."))
        self.assertTrue(is_low_oil_low_salt(row))

class Refresh(unittest.TestCase):
    """LLM／翻譯等待期間庫存可能變動：存檔要用重新檢查後的食譜，只保留翻譯；理由用最新庫存重算。"""
    def fresh(self,available):
        return {"title":"Test Dish","source":"themealdb","source_url":"u","steps":["Mix."],"warnings":["新提醒"],
                "group":(not available,False),
                "ingredients":[{"ingredient_id":1 if available else None,"name":"雞蛋","available":available}]}

    def test_uses_fresh_ingredients_and_keeps_translation(self):
        old={**self.fresh(True),"title":"測試菜","original_title":"Test Dish","steps":["混合。"],
             "warnings":["舊提醒"],"reason":"用掉雞蛋"}
        out=refresh([old],[self.fresh(False)],{})
        self.assertEqual(out[0]["ingredients"][0]["available"],False)
        self.assertEqual((out[0]["title"],out[0]["steps"],out[0]["reason"]),("測試菜",["混合。"],"還缺 1 樣：雞蛋"))
        self.assertEqual(out[0]["warnings"],["新提醒"])

    def test_keeps_translation_failed_note_and_drops_gone_recipes(self):
        old={**self.fresh(True),"warnings":["舊提醒",FAILED_NOTE],"reason":"r"}
        gone={**old,"title":"Other"}
        out=refresh([old,gone],[self.fresh(True)],{1:5})
        self.assertEqual([r["title"] for r in out],["Test Dish"])
        self.assertEqual(out[0]["warnings"],["新提醒",FAILED_NOTE])

class FourGroups(unittest.TestCase):
    """W1 排序四組：LLM 只決定挑哪幾道與組內順序，組別一定照「食材 → 廚具」。"""
    TODAY=date(2026,12,16)
    def setUp(self):
        def r(title,have_egg,tool):
            return {"title":title,"difficulty":"easy","minutes":10,"steps":["煮"],"warnings":[],
                    "required_kitchenware":["烤箱"] if tool else [],"tool_ids":[7] if tool else [],
                    "ingredients":[{"ingredient_id":1 if have_egg else None,"name":"雞蛋","available":have_egg}]}
        # 使用者沒有烤箱（7）：g1 全齊、g2 缺廚具、g3 缺料、g4 缺料又缺廚具
        valid=[r("g4",False,True),r("g3",False,False),r("g2",True,True),r("g1",True,False)]
        self.cands=finish(valid,{**DATA,"count":12},FOODS,set(),self.TODAY)

    def test_llm_putting_group4_first_is_regrouped(self):
        titles=[c["title"] for c in self.cands]
        self.assertEqual(titles,["g1","g2","g3","g4"])   # 規則排序本身就是四組
        order=["g4","g3","g2","g1"]
        llm=FakeLLM({"picks":[{"index":titles.index(t),"reason":"理由"} for t in order]})
        out,_=choose(llm,self.cands,FOODS,self.TODAY,DATA,4)
        self.assertEqual([x["title"] for x in out],["g1","g2","g3","g4"])

    def test_rule_fallback_keeps_groups(self):
        out,model=choose(None,self.cands,FOODS,self.TODAY,DATA,4)
        self.assertEqual([x["title"] for x in out],["g1","g2","g3","g4"])
        self.assertEqual(model,RULE_MODEL)

    def test_refresh_regroups_after_inventory_change(self):
        # 等待期間 g1 的雞蛋用完：重新檢查後 g1 變成缺料，要排到全齊的 g2 後面
        picks=[{**c,"reason":"r"} for c in self.cands[:2]]
        fresh=[{**c,"group":(True,False)} if c["title"]=="g1" else c for c in self.cands]
        self.assertEqual([x["title"] for x in refresh(picks,fresh,{1:2})],["g2","g1"])

class MealDbHandler(BaseHTTPRequestHandler):
    def log_message(self,*a):pass
    def do_GET(self):
        self.server.paths.append(self.path)
        if "redirect" in self.path:   # 轉址到別的位置（模擬被導向內網）
            self.send_response(302);self.send_header("Location","/other");self.end_headers();return
        if self.path=="/other": body=b'{"meals":null}'
        else: body=b'{"meals":[]}'+b" "*(MAX_RESPONSE+10)   # 合法 JSON，但超過上限
        self.send_response(200);self.send_header("Content-Length",str(len(body)));self.end_headers();self.wfile.write(body)

class MealDbFetch(unittest.TestCase):
    """TheMealDB 連線與 llm_client 相同：不走環境代理、不跟隨轉址、回應有大小上限。"""
    def setUp(self):
        self.server=HTTPServer(("127.0.0.1",0),MealDbHandler);self.server.paths=[]
        threading.Thread(target=self.server.serve_forever,daemon=True).start()
        self.addCleanup(lambda:(self.server.shutdown(),self.server.server_close()))
        self.src=MealDbRecipeSource(timeout=5);self.src.base=f"http://127.0.0.1:{self.server.server_port}"

    def test_redirect_is_not_followed(self):
        with self.assertRaises(Exception):self.src._fetch("/redirect")
        self.assertNotIn("/other",self.server.paths)

    def test_oversized_response_is_rejected(self):
        with self.assertRaisesRegex(ValueError,"過大"):self.src._fetch("/big")

class ExtensionDocs(unittest.TestCase):
    def test_rerank_fields_and_settings_are_documented(self):
        from pathlib import Path
        doc=(Path(__file__).resolve().parents[1]/"docs"/"api_extensions.md").read_text(encoding="utf-8")
        for word in ("## LLM 重排","## TheMealDB 來源","`reason`","`source`","`source_url`","不存進資料庫",
                     "OLLAMA_BASE_URL","OLLAMA_MODEL","OLLAMA_TIMEOUT_SECONDS","MEALDB_ENABLED","MEALDB_API_KEY",
                     "MEALDB_TIMEOUT_SECONDS","退回行為"):
            self.assertIn(word,doc)

if __name__=="__main__":
    unittest.main()
