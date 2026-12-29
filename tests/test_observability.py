"""無真實 DB/外部服務：ASGI、權限、記憶體上限、日誌隱私及 probe 測試。"""
from contextlib import contextmanager
import asyncio
import json
import logging
from pathlib import Path
import re
from unittest.mock import MagicMock
import jwt
import pytest
from fastapi.testclient import TestClient
from backend.main import create_app
from backend.kernel import observability as ob
from backend.integrations.llm import openai_compat as ai_provider
from backend.integrations.mail import smtp as mail_provider
from backend.ops import router as ops
from backend.kernel.errors import APIError
from backend.kernel.security import now

SECRET = "SYNTHETIC_PRIVATE_ONLY"
ROOT = Path(__file__).resolve().parents[1]


def events(caplog):
    return [json.loads(x.getMessage()) for x in caplog.records if x.name == ob.EVENTS.name]


@pytest.fixture
def testapp():
    app = create_app()
    @app.get("/api/v1/probe/{value}", include_in_schema=False)
    def probe(value: str):
        return {"ok": True}
    @app.get("/api/v1/crash", include_in_schema=False)
    def crash():
        raise RuntimeError(SECRET)
    @app.get("/api/v1/ai-down", include_in_schema=False)
    def ai_down():
        ai_provider.generate(SECRET,{"private":SECRET})
    @app.get("/api/v1/mail-down", include_in_schema=False)
    def mail_down():
        mail_provider.send_reset(SECRET,SECRET)
    return app


def test_request_id_route_and_private_data(testapp, caplog):
    caplog.set_level(logging.INFO, logger=ob.EVENTS.name)
    client=TestClient(testapp)
    r=client.get("/api/v1/probe/"+SECRET, params={"email":SECRET},
                 headers={"X-Request-ID":SECRET,"Authorization":"Bearer "+SECRET,"X-Foo":SECRET})
    assert r.status_code==200
    rid=r.headers["x-request-id"]
    assert re.fullmatch("[0-9a-f]{32}",rid) and rid!=SECRET
    r2=client.get("/api/v1/"+SECRET, params={"q":SECRET})
    assert r2.status_code==404 and r2.headers["x-request-id"]!=rid
    rows=events(caplog)
    assert rows[0]["route"]=="/api/v1/probe/{value}"
    assert rows[1]["route"]=="unmatched"
    assert rows[0]["request_id"]==rid
    assert SECRET not in json.dumps(rows)
    snapshot=testapp.state.monitor.snapshot()
    assert snapshot["requests"]["total"]==2
    assert snapshot["requests"]["status_classes"]["2xx"]==1
    assert snapshot["requests"]["status_classes"]["4xx"]==1
    assert SECRET not in json.dumps(snapshot)


def test_unhandled_failure_safe(testapp, caplog):
    caplog.set_level(logging.INFO, logger=ob.EVENTS.name)
    r=TestClient(testapp).get("/api/v1/crash")
    assert r.status_code==500
    assert r.json()=={"success":False,"error":{"code":"INTERNAL_ERROR","message":"伺服器錯誤"}}
    assert r.headers["cache-control"]=="no-store"
    assert r.headers["x-request-id"]==events(caplog)[0]["request_id"]
    assert SECRET not in json.dumps(events(caplog))
    assert testapp.state.monitor.snapshot()["requests"]["status_classes"]["5xx"]==1


def test_size_rejection_observed(testapp, caplog, monkeypatch):
    caplog.set_level(logging.INFO, logger=ob.EVENTS.name)
    monkeypatch.setattr("backend.kernel.http_safety.MAX_REQUEST_BYTES",4)
    r=TestClient(testapp).post("/api/v1/auth/register",content=SECRET)
    assert r.status_code==413
    assert r.headers["x-request-id"]==events(caplog)[0]["request_id"]
    assert events(caplog)[0]["route"]=="unmatched"
    assert SECRET not in json.dumps(events(caplog))


def test_provider_failure_telemetry_no_secrets(testapp, monkeypatch, caplog):
    monkeypatch.setenv("AI_ENABLED","0")
    def mail_fail(*args,**kwargs):
        raise RuntimeError(SECRET)
    monkeypatch.setattr(mail_provider,"send_mail",mail_fail)
    caplog.set_level(logging.INFO,logger=ob.EVENTS.name)
    client=TestClient(testapp)
    r=client.get("/api/v1/ai-down")
    assert r.status_code==503
    assert client.get("/api/v1/mail-down").status_code==500
    rows=events(caplog)
    assert [x["outcome"] for x in rows if x["event"]=="service"]==["unavailable","failed"]
    assert rows[0]["request_id"]==r.headers["x-request-id"]==rows[1]["request_id"]
    assert SECRET not in json.dumps(rows)
    s=testapp.state.monitor.snapshot()["services"]
    assert s["ai_text"]["unavailable"]==1 and s["smtp"]["failed"]==1
    assert s["ai_vision"]["last_outcome"] is None
    assert ob.CURRENT.get() is None


def test_service_success_and_three_independent_counts(testapp,monkeypatch):
    monkeypatch.setattr(ai_provider,"_generate",lambda *a: ({"synthetic":SECRET},SECRET))
    monkeypatch.setattr(mail_provider,"send_mail",lambda *a:None)
    @testapp.get("/api/v1/service-success",include_in_schema=False)
    def route():
        ai_provider.generate(SECRET,{})
        ai_provider.generate(SECRET,{},image=("image/jpeg",b"test"))
        mail_provider.send_reset(SECRET,SECRET)
        return {"ok":True}
    assert TestClient(testapp).get("/api/v1/service-success").status_code==200
    s=testapp.state.monitor.snapshot()
    assert all(x["ok"]==1 for x in s["services"].values())
    assert SECRET not in json.dumps(s)
    assert create_app().state.monitor.snapshot()["requests"]["total"]==0


def test_monitor_bounded_p95_and_detached_snapshot():
    m=ob.Monitor()
    for i in range(300):
        m.request({"status":200,"duration_ms":i,"stream_failed":False})
    s=m.snapshot()
    assert s["requests"]["total"]==300
    assert s["requests"]["average_ms"]==149.5
    assert s["requests"]["p95_sample_size"]==256
    assert s["requests"]["p95_ms"]==287
    assert len(s["recent"])==20 and s["recent"][0]["duration_ms"]==299
    s["recent"][0]["status"]=999
    s["services"]["smtp"]["ok"]=999
    assert m.snapshot()["recent"][0]["status"]==200
    assert m.snapshot()["services"]["smtp"]["ok"]==0


@pytest.mark.parametrize("state,status", [("ready",200),("unavailable",503),("schema_mismatch",503),("checking",503)])
def test_health_minimal_and_no_business_statistics(testapp,monkeypatch,state,status):
    monkeypatch.setattr(testapp.state.database_probe,"check",lambda:{"status":state,"age_seconds":0})
    c=TestClient(testapp)
    assert c.get("/api/v1/health/live").json()=={"success":True,"data":{"status":"alive"}}
    for path in ("/api/v1/health","/api/v1/health/ready"):
        r=c.get(path)
        assert r.status_code==status and "x-request-id" in r.headers
        if status==200:
            assert r.json()["data"]=={"status":"ok","database":"connected","version":"1.3.5"}
        else:
            assert r.json()["error"]["code"]=="DATABASE_UNAVAILABLE"
    assert testapp.state.monitor.snapshot()["requests"]["total"]==0


def test_probe_cache_and_in_progress(monkeypatch):
    calls=[]
    monkeypatch.setattr(ops,"probe_database",lambda:calls.append(1) or "ready")
    p=ops.DatabaseProbe()
    assert p.check()["status"]==p.check()["status"]=="ready"
    assert len(calls)==1
    p._checked-=ops.PROBE_TTL_SECONDS+1
    assert p.check()["status"]=="ready" and len(calls)==2
    with p._lock:
        assert p.check()=={"status":"checking","age_seconds":None}
    assert len(calls)==2


def test_expected_revisions_follow_alembic_head():
    # 不寫死版本號：head 必須唯一，且沒有其他 migration 以它為 down_revision。
    from alembic.config import Config
    from alembic.script import ScriptDirectory
    heads=ops.expected_revisions()
    assert len(heads)==1
    scripts=list(ScriptDirectory.from_config(Config(str(ops.ALEMBIC_INI))).walk_revisions())
    assert heads[0] in {s.revision for s in scripts}
    assert all(s.down_revision!=heads[0] for s in scripts)


@pytest.mark.parametrize("versions,exists,expected",[("HEAD",True,"ready"),(["0001"],True,"schema_mismatch"),(["other"],True,"schema_mismatch"),([],False,"schema_mismatch")])
def test_probe_read_only_and_disconnect(monkeypatch,versions,exists,expected):
    if versions=="HEAD": versions=list(ops.expected_revisions())
    eng=MagicMock()
    conn=eng.connect.return_value.__enter__.return_value
    conn.scalar.side_effect=[1,"alembic_version" if exists else None]
    conn.scalars.return_value=versions
    monkeypatch.setattr(ops,"database_url",lambda:"synthetic")
    create=MagicMock(return_value=eng)
    monkeypatch.setattr(ops,"create_engine",create)
    assert ops.probe_database()==expected
    eng.dispose.assert_called_once()
    assert create.call_args.kwargs["connect_args"]["connect_timeout"]==2
    assert create.call_args.kwargs["hide_parameters"] is True
    assert all(str(call.args[0]).startswith("SELECT") for call in conn.scalar.call_args_list)
    if exists: assert str(conn.scalars.call_args.args[0]).startswith("SELECT")


def test_probe_failure_is_generic(monkeypatch):
    monkeypatch.setattr(ops,"database_url",lambda:(_ for _ in ()).throw(RuntimeError(SECRET)))
    assert ops.probe_database()=="unavailable"


def make_token(role):
    at=int(now().timestamp())
    return jwt.encode({"sub":"1","role":role,"jti":"test","iat":at,"exp":at+120,
                       "iss":"freshchef-api","aud":"freshchef-"+role},"x"*32,algorithm="HS256")


def test_admin_status_requires_role_and_db_session(testapp,monkeypatch):
    monkeypatch.setenv("JWT_SECRET_KEY","x"*32)
    monkeypatch.setenv("AI_ENABLED","0")
    monkeypatch.setenv("SMTP_HOST","")
    monkeypatch.setattr(testapp.state.database_probe,"check",lambda:{"status":"ready","age_seconds":0})
    c=TestClient(testapp)
    path="/api/v1/admin/system-status"
    calls=[]
    @contextmanager
    def active(claims):
        calls.append(claims.role)
        yield None
    monkeypatch.setattr(ops,"authorized",active)
    assert c.get(path).status_code==401
    assert c.get(path,headers={"Authorization":"Bearer "+make_token("user")}).status_code==403
    assert not calls
    headers={"Authorization":"Bearer "+make_token("admin")}
    r=c.get(path,headers=headers)
    assert r.status_code==200 and calls==["admin"]
    data=r.json()["data"]
    assert data["scope"]=="single_process"
    assert data["configuration"]=={"ai_text":"disabled","ai_vision":"disabled","smtp":"invalid"}
    assert data["requests"]["total"]==0
    assert path not in c.get("/openapi.json").json()["paths"]
    @contextmanager
    def revoked(claims):
        raise APIError(401,"UNAUTHORIZED","invalid")
        yield
    monkeypatch.setattr(ops,"authorized",revoked)
    assert c.get(path,headers=headers).status_code==401


def test_runtime_formatter_omits_message_exception_and_extra():
    try:
        raise RuntimeError(SECRET)
    except RuntimeError:
        import sys
        record=logging.LogRecord("uvicorn.error",logging.ERROR,__file__,123,SECRET,(),sys.exc_info())
    record.private=SECRET
    output=ob.SafeRuntimeFormatter().format(record)
    assert SECRET not in output
    assert json.loads(output)["component"]=="uvicorn"
    assert json.loads(output)["level"]=="ERROR"


def test_stream_failure_does_not_send_second_header(caplog):
    caplog.set_level(logging.INFO,logger=ob.EVENTS.name)
    async def case():
        sent=[]
        async def app(scope,receive,send):
            await send({"type":"http.response.start","status":200,"headers":[]})
            raise RuntimeError(SECRET)
        async def send(msg): sent.append(msg)
        m=ob.Monitor()
        with pytest.raises(RuntimeError,match="response stream failed"):
            await ob.ObservabilityMiddleware(app,m)({"type":"http","path":"/api/v1/test","method":"GET"},None,send)
        assert len(sent)==1
        assert m.snapshot()["requests"]["stream_failed"]==1
    asyncio.run(case())
    assert events(caplog)[0]["stream_failed"] is True
    assert SECRET not in json.dumps(events(caplog))


def test_deployment_logging_config_and_rotation():
    import yaml
    conf=json.loads((ROOT/"deploy/logging.json").read_text())
    assert conf["loggers"]["uvicorn.access"]["handlers"]==["discard"]
    assert conf["formatters"]["runtime_safe"]["()"]=="backend.kernel.observability.SafeRuntimeFormatter"
    s=yaml.safe_load((ROOT/"compose.full.yaml").read_text())["services"]
    for name in ("api","web","migrate"):
        assert s[name]["logging"]=={"driver":"json-file","options":{"max-size":"10m","max-file":"3"}}
    line=next(x for x in (ROOT/"deploy/nginx.conf").read_text().splitlines() if "log_format privacy" in x)
    for raw in ("$uri","$request_uri","$request_method","$remote_addr","$args","$request_body","$http_authorization"):
        assert raw not in line
