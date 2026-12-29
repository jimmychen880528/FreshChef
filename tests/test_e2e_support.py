"""不需瀏覽器/PG 的 Batch12 測試支援驗收；HTTP 替身非正式 API。"""
import json
from datetime import date,timedelta
from pathlib import Path
from types import SimpleNamespace
from urllib.request import Request, build_opener, ProxyHandler
from urllib.error import HTTPError
from urllib.parse import quote
import pytest
from e2e.browser_fixture import serve_fixture, FixtureState, recipe_candidate, NUTRITION_SOURCE
from e2e.postgres_server import safe_env, assert_target, TARGET


def test_e2e_env_disregards_production_values(monkeypatch,tmp_path):
    for name in ("POSTGRES_DB","POSTGRES_HOST","POSTGRES_PASSWORD","AI_API_KEY","SMTP_PASSWORD","GEMINI_API_KEY","TAVILY_API_KEY"):
        monkeypatch.setenv(name,"not-e2e")
    env=safe_env("isolated-test",tmp_path)
    assert (env["POSTGRES_HOST"],int(env["POSTGRES_PORT"]),env["POSTGRES_DB"],env["POSTGRES_USER"])==TARGET
    assert env["AI_ENABLED"]=="0" and env["AI_API_KEY"]==env["SMTP_PASSWORD"]==""
    assert env["WEB_RECIPES_ENABLED"]==env["MEALDB_ENABLED"]==env["GEMINI_LLM_ENABLED"]=="0" and env["GEMINI_API_KEY"]==env["TAVILY_API_KEY"]==""
    assert env["AVATAR_DIRECTORY"]==str(tmp_path) and len(env["JWT_SECRET_KEY"])>=32
    assert env["POSTGRES_PASSWORD"]=="isolated-test" and env["PYTHON_DOTENV_DISABLED"]=="1"


@pytest.mark.parametrize("password",[None,"","replace_me"])
def test_missing_isolated_password(password,tmp_path):
    with pytest.raises(RuntimeError):
        safe_env(password,tmp_path)


@pytest.mark.parametrize("changed",[
    {"host":"localhost"},{"port":5433},{"database":"freshchef"},{"username":"freshchef_app"},
])
def test_reject_other_targets(changed):
    fields=dict(zip(("host","port","database","username"),TARGET))
    with pytest.raises(RuntimeError):
        assert_target(SimpleNamespace(**{**fields,**changed}))


def test_check_actual_db_identity():
    url=SimpleNamespace(**dict(zip(("host","port","database","username"),TARGET)))
    assert_target(url,("freshchef_e2e","freshchef_e2e"))
    with pytest.raises(RuntimeError):
        assert_target(url,("freshchef","freshchef_e2e"))


def test_model_candidate_validates_under_production_rules():
    from backend.recipes.interface.schemas import Candidate
    raw=recipe_candidate(1)
    parsed=Candidate.model_validate(raw)
    assert parsed.ingredients[1].name=="番茄"
    from backend.recipes.application.validation import validate_candidate
    from backend.kernel.clock import today_tw
    date_value=today_tw()+timedelta(days=1)
    result=validate_candidate(raw,dict(servings=2,difficulty="all",allow_missing=True,exclude_dislikes=True),
                              [dict(id=1,name="雞蛋",expiry_date=date_value)],
                              [dict(id=1,name="炒鍋")],[])
    assert result and result["ingredients"][0]["available"] and not result["ingredients"][1]["available"]


def test_full_fixture_http_workflow(tmp_path):
    # 真實 local HTTP server + JSON，不需 Chromium。只是測試替身的自我驗收。
    (tmp_path/"index.html").write_text("<html>member</html>")
    (tmp_path/"admin.html").write_text("<html>admin</html>")
    opener=build_opener(ProxyHandler({}))
    with serve_fixture(tmp_path,"fixture-admin","synthetic-pass") as base:
        def request(path, method="GET", body=None, token=None, status=200):
            h={"Content-Type":"application/json"}
            if token:h["Authorization"]="Bearer "+token
            raw=None if body is None else json.dumps(body).encode()
            req=Request(base+"/api/v1"+path,data=raw,headers=h,method=method)
            try:r=opener.open(req,timeout=5)
            except HTTPError as exc:r=exc
            with r:
                assert r.status==status,(method,path,r.status)
                payload=json.load(r)
                assert payload["success"] is (status<400)
                return payload.get("data")
        assert opener.open(base+"/").read()==b"<html>member</html>"
        assert opener.open(base+"/admin.html").read()==b"<html>admin</html>"
        tokens=[]
        for email in ("a@example.invalid","b@example.invalid"):
            login=dict(email=email,password="synthetic-pass")
            request("/auth/register","POST",{**login,"display_name":"合成"},status=201)
            tokens.append(request("/auth/login","POST",login)["access_token"])
        a,b=tokens
        request("/users/me",token=a)
        request("/ingredients/recognize","POST",token=a)
        assert request("/ingredients",token=a)==[]
        x=request("/ingredients","POST",dict(name="雞蛋",expiry_date=date.today().isoformat(),storage="refrigerated"),a,201)
        i=x["id"]
        request(f"/ingredients/{i}","PATCH",{"notes":"test"},a)
        notices=request("/notifications",token=a)
        assert notices[0]["ingredient_id"]==i
        request("/notifications/read-all","POST",token=a)
        assert request("/notifications",token=a)[0]["read"]
        request("/family/settings","PUT",{"servings":2},a)
        request("/family/members","POST",{"name":"test","allergens":[]},a,201)
        request("/kitchenware/1/ownership","PUT",{"owned":True},a)
        r=request("/recipes/recommendations","POST",{"servings":2},a)[0]
        assert r["ingredients"][0]["available"] and not r["ingredients"][1]["available"]
        sid=request("/shopping/from-recipe","POST",{"items":[{"name":"番茄","quantity":1,"unit":"顆"}]},a)[0]["id"]
        request(f"/shopping/items/{sid}","PATCH",{"checked":True},a)
        assert len(request("/ingredients",token=a))==1
        request(f"/recipes/{r['id']}/complete","POST",{"consumptions":[{"ingredient_id":i,"stock_status":"depleted"}]},a)
        assert request("/ingredients",token=a)==[] and len(request("/recipes/history",token=a))==1
        nut=request("/nutrition?q=test",token=a)
        assert nut["source"]==NUTRITION_SOURCE and nut["items"][0]["nutrients"]["protein"] is None
        assert request("/shopping/prices?keyword="+quote("牛番茄"))[0]["source_type"]=="demo"
        request("/kitchenware/2/ownership","PUT",{"owned":True},a)
        plan=request("/meal-plans","POST",{"budget":1500,"people":2},a,201)
        assert len(plan["days"])==7
        assert request(f"/meal-plans/{plan['id']}",token=a)==plan
        request(f"/meal-plans/{plan['id']}/shopping","POST",{"items":[{"name":"牛番茄","unit":"克","quantity":500}]},a)
        assert request("/ingredients",token=a)==[]
        request(f"/meal-plans/{plan['id']}",token=b,status=404)
        request(f"/ingredients/{i}",token=b,status=404)
        request(f"/recipes/{r['id']}",token=b,status=404)
        request(f"/shopping/items/{sid}","PATCH",{"checked":False},b,404)
        request("/admin/members",token=a,status=403)
        request("/admin/system-status",token=a,status=403)
        request("/admin/system-status",status=401)
        admin=request("/admin/login","POST",dict(username="fixture-admin",password="synthetic-pass"))["access_token"]
        request("/users/me",token=admin,status=403)
        assert len(request("/admin/members",token=admin))==2
        request("/admin/categories","POST",{"name":"synthetic"},admin,201)
        request("/admin/logs",token=admin)
        status=request("/admin/system-status",token=admin)
        assert status["scope"]=="single_process" and status["database"]["status"]=="ready"
        request("/admin/logout","POST",token=admin)
        request("/admin/members",token=admin,status=401)
        request("/admin/system-status",token=admin,status=401)
        request("/auth/logout","POST",token=a)
        request("/users/me",token=a,status=401)
        request("/users/me",token=b)
