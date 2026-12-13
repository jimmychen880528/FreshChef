"""Batch 15 tooling only: no Docker, DB, real credentials or external network."""
from pathlib import Path
from types import SimpleNamespace
import hashlib
import json
import os
from zipfile import ZipFile
import pytest
import yaml
from scripts import check_release_manifest as m, demo_environment as de, demo_init as di
from scripts import release_acceptance as ra, release_pg_preflight as pg

ROOT=Path(__file__).resolve().parents[1]


def test_offline_env_never_inherits_secrets(monkeypatch):
    for name in ("POSTGRES_PASSWORD","PGHOSTADDR","AI_API_KEY","SMTP_PASSWORD","JWT_SECRET_KEY",
                 "FRESHCHEF_PG_TEST","AVATAR_DIRECTORY","FRESHCHEF_E2E_DB_PASSWORD"):
        monkeypatch.setenv(name,"private-do-not-use")
    e=ra.safe_env()
    assert e["POSTGRES_PASSWORD"]=="replace_me" and e["FRESHCHEF_PG_TEST"]=="0"
    assert e["POSTGRES_PORT"]=="1" and e["PYTHON_DOTENV_DISABLED"]=="1"
    assert "private-do-not-use" not in e.values() and "PGHOSTADDR" not in e


def test_pg_profile_fixed_target():
    with pytest.raises(ValueError): ra.safe_env("postgres","")
    e=ra.safe_env("postgres","isolated_synthetic")
    assert (e["POSTGRES_HOST"],int(e["POSTGRES_PORT"]),e["POSTGRES_DB"],e["POSTGRES_USER"])==ra.TEST_TARGET
    assert e["FRESHCHEF_PG_TEST"]=="1" and e["AI_ENABLED"]=="0"


def test_gate_never_claims_release_ready():
    r=ra.blank_report("offline")
    assert r["release_ready"] is False and set(r["checks"])==set(ra.STEPS)
    assert all(c["status"]=="NOT_RUN" for c in r["checks"].values())


@pytest.mark.parametrize("url",["https://127.0.0.1:5173","http://localhost:5173",
    "http://127.0.0.1:5173/api","http://127.0.0.1:5173/?q=1","http://user:pw@127.0.0.1:5173","http://127.0.0.1"])
def test_reject_remote_or_ambiguous_http(url):
    with pytest.raises(ValueError): ra.local_base(url)


def test_valid_local_http():
    assert ra.local_base("http://127.0.0.1:15174/")=="http://127.0.0.1:15174"


def test_junit_exact_skip_policy(tmp_path):
    p=tmp_path/"test.xml"
    pg_cases=''.join('<testcase classname="tests.test_pg_x"><skipped/></testcase>' for _ in range(10))
    p.write_text('<testsuite><testcase classname="test_other"/>'+pg_cases+'</testsuite>')
    assert ra.parse_junit(p)==(True,{"testcases":11,"failures_or_errors":0,"skipped":10,"pg_passed":0,"pg_skipped":10})
    assert not ra.parse_junit(p,pg=True)[0]
    p.write_text('<testsuite><testcase classname="test_other"><skipped/></testcase>'+pg_cases+'</testsuite>')
    assert not ra.parse_junit(p)[0]
    p.write_text('<testsuite>'+('<testcase classname="tests.test_pg_x"/>'*10)+'</testsuite>')
    assert ra.parse_junit(p,pg=True)[0] and not ra.parse_junit(p)[0]
    p.write_text("<testsuite>"+pg_cases+"</testsuite>")
    assert not ra.parse_junit(p)[0]
    p.write_text("<testsuite/>")
    assert not ra.parse_junit(p)[0] and not ra.parse_junit(p,pg=True)[0]


@pytest.mark.parametrize("bad",["../private","/abc","X:/secret","a\\b",".env","x/.env.local",
                                "test-results/report.json","instance/avatars/a.jpg","docs/../secret"])
def test_manifest_rejects_path(bad):
    assert not m.legal_path(bad)


def make_manifest(root):
    entries={p:b"synthetic fixture" for p in m.REQUIRED}
    entries.update({f"docs/test_{i}.md":b"test" for i in range(100)})
    for rel,data in entries.items():
        path=root/rel; path.parent.mkdir(parents=True,exist_ok=True); path.write_bytes(data)
    data=''.join(f"{hashlib.sha256(v).hexdigest()}  {p}\n" for p,v in sorted(entries.items())).encode()
    (root/m.NAME).write_bytes(data)
    return entries,data


def test_manifest_folder_and_tamper(tmp_path):
    entries,_=make_manifest(tmp_path)
    assert m.verify_folder(tmp_path)==len(entries)
    (tmp_path/"README.md").write_text("changed")
    with pytest.raises(ValueError): m.verify_folder(tmp_path)


def test_manifest_zip_exact_files(tmp_path):
    entries,data=make_manifest(tmp_path)
    dest=tmp_path/"test.zip"
    with ZipFile(dest,"w") as z:
        z.writestr(m.ARCHIVE_ROOT+m.NAME,data)
        for rel,value in entries.items(): z.writestr(m.ARCHIVE_ROOT+rel,value)
    assert m.verify_zip(dest)==len(entries)
    with ZipFile(dest,"a") as z: z.writestr(m.ARCHIVE_ROOT+"unexpected.txt",b"extra")
    with pytest.raises(ValueError): m.verify_zip(dest)


def test_manifest_duplicates_and_case_collision(tmp_path):
    _,data=make_manifest(tmp_path)
    with pytest.raises(ValueError): m.parse(data+data.splitlines()[0]+b"\n")
    first=f"{'0'*64}  readme.md\n".encode()
    with pytest.raises(ValueError): m.parse(data+first)


def test_demo_env_is_different_and_not_overwritten(tmp_path):
    assert de.prepare(tmp_path)
    p=tmp_path/".local-data/demo.env"
    before=p.read_bytes()
    assert not de.prepare(tmp_path) and p.read_bytes()==before
    keys=dict(line.split("=",1) for line in before.decode().splitlines())
    assert len(keys)==2 and len(set(keys.values()))==2 and all(len(v)==64 for v in keys.values())


def test_demo_env_existing_corrupt_refused(tmp_path):
    d=tmp_path/".local-data";d.mkdir()
    p=d/"demo.env";p.write_text("bad")
    with pytest.raises(RuntimeError): de.prepare(tmp_path)
    assert p.read_text()=="bad"


@pytest.mark.parametrize("changes",[{"host":"localhost"},{"port":5433},{"database":"freshchef"},{"username":"freshchef_app"}])
def test_demo_and_pg_reject_other_db(changes):
    for module,target in [(di,di.TARGET),(pg,ra.TEST_TARGET)]:
        values=dict(zip(("host","port","database","username"),target))
        values.update(changes)
        if tuple(values[k] for k in ("host","port","database","username"))!=target:
            guard=module.assert_target if module is di else module.guard_config
            with pytest.raises(RuntimeError): guard(SimpleNamespace(**values))


def test_db_identity_must_match():
    for module,target in [(di,di.TARGET),(pg,ra.TEST_TARGET)]:
        u=SimpleNamespace(**dict(zip(("host","port","database","username"),target)))
        guard=module.assert_target if module is di else module.guard_config
        guard(u,(target[2],target[3],16))
        for identity in (("freshchef",target[3],16),(target[2],target[3],15), (target[2],"other",16)):
            with pytest.raises(RuntimeError): guard(u,identity)


def test_demo_compose_isolation_static():
    doc=yaml.safe_load((ROOT/"compose.demo.yaml").read_text(encoding="utf-8"))
    s=doc["services"]
    assert doc["name"]=="freshchef-modern-demo"
    assert set(doc["volumes"])=={"demo_pg","demo_avatars"}
    assert "ports" not in s["postgres"]
    assert s["postgres"]["volumes"]==["demo_pg:/var/lib/postgresql/data"]
    assert s["api"]["volumes"]==["demo_avatars:/app/instance/avatars"]
    assert s["web"]["ports"]==["127.0.0.1:15174:8080"]
    assert s["api"]["ports"]==["127.0.0.1:18001:8000"]
    assert s["api"]["environment"]["POSTGRES_DB"]=="freshchef_demo"
    assert s["migrate"]["command"]==["python","scripts/demo_init.py"]
    assert s["api"]["environment"]["AI_ENABLED"]=="0"
    assert s["api"]["environment"]["SMTP_PASSWORD"]==""
    assert s["avatar_init"]["network_mode"]=="none" and s["avatar_init"]["cap_add"]==["CHOWN"]
    assert all("env_file" not in v for v in s.values())
