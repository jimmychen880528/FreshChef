"""隔離 PG：測試專用來源 URL 與標示資料，不冒充官方來源。"""
import os,secrets
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from backend.kernel.db import database_url, transaction
from backend.main import create_app
from backend.nutrition.rules import NUTRIENTS
from scripts.import_nutrition import import_rows

pytestmark=pytest.mark.skipif(os.getenv("FRESHCHEF_PG_TEST")!="1",reason="須明確啟用獨立 PostgreSQL 驗收")

def test_import_and_search(monkeypatch):
    url=database_url()
    assert (url.host,url.port,url.database,url.username)==("127.0.0.1",5434,"freshchef_test","freshchef_test")
    monkeypatch.setenv("JWT_SECRET_KEY",secrets.token_hex(32))
    tag=secrets.token_hex(8);pw=secrets.token_urlsafe(18);email=f"nutrition-{tag}@example.invalid"
    source="https://example.invalid/test-nutrition/"+tag
    other=source+"/other"
    monkeypatch.setattr("backend.nutrition.router.SOURCE",source)
    monkeypatch.setattr("scripts.import_nutrition.SOURCE",source)
    client=TestClient(create_app())
    def row(id,name,aliases=""):
        return dict(id=id,name=name,aliases=aliases,description="人工測試數字（非營養資料）",**dict.fromkeys(NUTRIENTS))
    exact={**row(tag+"-exact","Z","測試、樣品"),"energy":1,"sodium":0}
    partial={**row(tag+"-partial","樣品測試"),"protein":2}
    collision={**row(tag+"-other","測試碰撞"),"energy":3}
    try:
        r=client.post("/api/v1/auth/register",json={"email":email,"password":pw,"display_name":"驗收"});assert r.status_code==201
        r=client.post("/api/v1/auth/login",json={"email":email,"password":pw});assert r.status_code==200
        headers={"Authorization":"Bearer "+r.json()["data"]["access_token"]}
        def get(q,status=200):
            r=client.get("/api/v1/nutrition",params={"q":q},headers=headers)
            assert r.status_code==status,(r.status_code,r.text)
            return r.json().get("data")
        get("樣品",503);get("",400)
        import_rows([partial,exact],"TEST_ONLY")
        result=get("樣品")
        assert result["source"]==source and result["basis_g"]==100
        assert [x["id"] for x in result["items"]]==[exact["id"],partial["id"]]
        assert result["items"][0]["nutrients"]["sodium"]==0
        assert result["items"][0]["nutrients"]["protein"] is None
        assert get("找不到的測試資料")["items"]==[]
        import_rows([{**exact,"energy":2}],"TEST_ONLY_2")
        assert get("樣品")["items"][0]["nutrients"]["energy"]==2
        with transaction() as s:
            s.execute(text("INSERT INTO food_nutrition(id,name,aliases,description,source_url,source_version) VALUES (:i,'樣品其他來源','','測試',:src,'TEST_ONLY')"),{"i":collision["id"],"src":other})
        assert len(get("樣品")["items"])==2
        with pytest.raises(ValueError):import_rows([{**exact,"energy":9},collision],"TEST_FAIL")
        assert get("樣品")["items"][0]["nutrients"]["energy"]==2
    finally:
        with transaction() as s:
            s.execute(text("DELETE FROM food_nutrition WHERE source_url IN (:src,:other)"),{"src":source,"other":other})
            uid=s.scalar(text("SELECT id FROM users WHERE email=:e"),{"e":email})
            if uid is not None:
                for table in ("user_sessions","password_resets","family_settings"):
                    s.execute(text(f"DELETE FROM {table} WHERE user_id=:uid"),{"uid":uid})
                s.execute(text("DELETE FROM users WHERE id=:uid"),{"uid":uid})
