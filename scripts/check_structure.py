"""不需 PostgreSQL 的靜態移轉檢查；本工具不代表 SQL 實際執行。"""
import ast, hashlib, json, re, sys
from pathlib import Path
import yaml

ROOT=Path(__file__).resolve().parents[1]
EXPECTED={
    "database/mysql_schema_reference.sql":"18a59e2ec618811a4a65f63286646ddab53b7b5964682b8c88fc391b2200b1b9",
    "database/mysql_seed_reference.sql":"3376a4a37dc03b3520c7c5448855f26ab86792794154707eff948fb53459d727",
    "docs/FreshChef_API_V1.3.5.yaml":"0581096cd8ea843d510e7d530bdadab0418170589b7680e3804b2b34e63a8cb8",
}
# 原 60 項契約以外、已登記的擴充端點（與 Batch 14 營運端點同樣不列入 60 項）；每項須記載於 docs/api_extensions.md。
EXTENSION_ROUTES={
    ("/recipe-catalog","get"):"get_recipe_catalog",
    ("/recipes/chat","post"):"post_recipes_chat",
    ("/ingredients/photo-intake","post"):"post_ingredients_photo_intake",
    ("/recipes/{id}/rating","put"):"put_recipe_rating",
    ("/recipe-catalog/{id}/rating","put"):"put_recipe_catalog_rating",
    ("/meal-plans/{id}/days/{day}/rating","put"):"put_meal_plan_day_rating",
    ("/meal-plans/preference-preview","post"):"post_meal_plan_preference_preview",
    ("/shopping/repurchase","post"):"m7_repurchase",
    ("/shopping/live-prices","get"):"m7_price_search",
    ("/shopping/items/{id}/live-prices","get"):"m7_live_prices",
    ("/shopping/restock","post"):"m7_restock",
    ("/meal-plans/draft","post"):"post_meal_plans_draft",
    ("/meal-plans/swap","post"):"post_meal_plans_swap",
    ("/meal-plans/confirm","post"):"post_meal_plans_confirm",
    ("/meal-plans/week/{start}","get"):"get_meal_plans_week_start",
    ("/meal-plans","get"):"get_meal_plans",
    ("/assistant/ask","post"):"post_assistant_ask",
}
# 原 60 項中只新增「選填欄位」的端點：路由與 operationId 不變（仍算原 60 項），擴充內容須記載於 docs/api_extensions.md。
FIELD_EXTENSIONS={
    ("/recipes/recommendations","post"),("/recipes/{id}","get"),("/recipes/history","get"),("/meal-plans","post"),("/meal-plans/{id}","get"),
    ("/ingredients","get"),("/ingredients","post"),("/ingredients/{id}","get"),("/ingredients/{id}","patch"),
}
EXTENSIONS_DOC="docs/api_extensions.md"

def documented(doc,path,method):
    return f"{method.upper()} /api/v1{path}" in doc or f"{method.upper()} {path}" in doc

def source(path):
    return (ROOT/path).read_text(encoding="utf-8")

def tables(sql):
    return {m.group(1):m.group(2) for m in re.finditer(r"CREATE TABLE (?:IF NOT EXISTS )?(\w+) \(\n(.*?)\n\)",sql,re.S)}

def columns(sql):
    return {line.split()[0].strip('`"') for line in sql.strip().splitlines()
            if line.strip() and not line.strip().startswith(("FOREIGN KEY","PRIMARY KEY","UNIQUE","CHECK","INDEX"))}

def operations(spec):
    return {(p,m):o["operationId"] for p,ms in spec["paths"].items()
            for m,o in ms.items() if isinstance(o,dict) and "operationId" in o}

def main():
    for path,expected in EXPECTED.items():
        assert hashlib.sha256((ROOT/path).read_bytes()).hexdigest()==expected,path
    print("PASS 原始 YAML/schema/seed SHA256")
    old=tables(source("database/mysql_schema_reference.sql"))
    sql=source("database/001_schema.sql")
    new=tables(sql)
    assert old.keys()==new.keys() and len(new)==29
    for name,body in old.items():
        assert columns(body)==columns(new[name]),name
        pat=r"FOREIGN KEY \((.*?)\) REFERENCES (\w+) \((.*?)\) ON DELETE RESTRICT"
        assert re.findall(pat,body)==re.findall(pat,new[name]),name
        assert re.findall(r"\bUNIQUE \((.*?)\)",body)==re.findall(r"\bUNIQUE \((.*?)\)",new[name]),name
    assert len(re.findall(r"CREATE TRIGGER ",sql))==7
    assert len(re.findall(r"CREATE INDEX ",sql))==6
    assert not any(t in sql for t in ("AUTO_INCREMENT","UNSIGNED","ENGINE=InnoDB","ON UPDATE CURRENT_TIMESTAMP","JSON_LENGTH"))
    assert source("database/seed.sql").count("ON CONFLICT DO NOTHING")==3
    print("PASS 29 表名稱、欄位、外鍵、複合唯一鍵與索引/觸發器數量（靜態）")
    spec=operations(yaml.safe_load(source("docs/FreshChef_API_V1.3.5.yaml")))
    routes={}
    # Scan every backend module (vendored m2 excluded) so routers can move into sub-packages.
    for file in sorted((ROOT/"backend").rglob("*.py")):
        if "m2" in file.relative_to(ROOT/"backend").parts[:1]: continue
        node=ast.parse(file.read_text(encoding="utf-8"))
        for f in ast.walk(node):
            if isinstance(f,(ast.FunctionDef,ast.AsyncFunctionDef)):
                for d in f.decorator_list:
                    if isinstance(d,ast.Call) and isinstance(d.func,ast.Attribute) and isinstance(d.func.value,ast.Name) and d.func.value.id=="router":
                        if not any(k.arg=="operation_id" for k in d.keywords): continue
                        p=ast.literal_eval(d.args[0]).removeprefix("/api/v1")
                        routes[(p,d.func.attr)]=next(ast.literal_eval(k.value) for k in d.keywords if k.arg=="operation_id")
    assert len(spec)==60
    original={k:v for k,v in routes.items() if k in spec}
    extra={k:v for k,v in routes.items() if k not in spec}
    assert original==spec,f"原 60 項路由或 operationId 不符：缺少 {sorted(spec.keys()-original.keys())}"
    assert extra==EXTENSION_ROUTES,f"未登記的擴充端點：{sorted(extra.keys()-EXTENSION_ROUTES.keys())}；已登記但不存在：{sorted(EXTENSION_ROUTES.keys()-extra.keys())}"
    assert not set(EXTENSION_ROUTES.values())&set(spec.values()),"擴充端點不可沿用原契約 operationId"
    assert FIELD_EXTENSIONS<=spec.keys(),"欄位擴充只能用於原契約端點"
    doc=source(EXTENSIONS_DOC)
    undocumented=sorted(k for k in [*EXTENSION_ROUTES,*FIELD_EXTENSIONS] if not documented(doc,*k))
    assert not undocumented,f"{EXTENSIONS_DOC} 未記載：{undocumented}"
    print(f"PASS 60/60 FastAPI 路由與原 operationId 對應，另有 {len(EXTENSION_ROUTES)} 項已登記擴充端點、{len(FIELD_EXTENSIONS)} 項選填欄位擴充（靜態）")
    assert not list((ROOT/"frontend").glob("src/**/*.js"))
    assert "strict" in json.loads(source("frontend/tsconfig.json"))["compilerOptions"]
    assert "tsc --noEmit" in json.loads(source("frontend/package.json"))["scripts"]["build"]
    for name in ("index.html","admin.html"):
        html=source("frontend/"+name)
        paths=re.findall(r'<script type="module" src="/([^"]+)"',html)
        assert len(paths)==1 and paths[0].endswith(".ts") and (ROOT/"frontend"/paths[0]).exists()
    print("PASS 前端 TypeScript 原始碼與 HTML 模組入口（靜態；非編譯）")
    collection=json.loads(source("postman/FreshChef_Modern_Batch07.postman_collection.json"))
    names={v["name"] for group in collection["item"] for v in group["item"]}
    expected={f'{o["x-api-id"]} {m.upper()} {p}' for p,ops in yaml.safe_load(source("docs/FreshChef_API_V1.3.5.yaml"))["paths"].items()
              for m,o in ops.items() if (p,m) in routes}
    assert len(names)==60 and names==expected
    print("PASS 60 項 Postman 請求編號、方法及路徑對應（靜態）")
    # Architecture contracts (.importlinter): kernel at the bottom, pure domain layers, contexts only via api.
    import shutil,subprocess
    linter=shutil.which("lint-imports",path=str(Path(sys.executable).parent))
    assert linter,"import-linter 未安裝；請執行 uv sync（dev 依賴）"
    result=subprocess.run([linter],cwd=ROOT,capture_output=True,text=True,encoding="utf-8")
    assert result.returncode==0,"import-linter 契約失敗："+chr(10)+result.stdout[-2500:]
    kept=[l for l in result.stdout.splitlines() if l.startswith("Contracts:")]
    print("PASS 架構契約（import-linter）："+(kept[0] if kept else "ok"))
    print("6/6 PASS；PostgreSQL、ORM、Vite 實際執行另行驗證。")

if __name__=="__main__":
    main()
