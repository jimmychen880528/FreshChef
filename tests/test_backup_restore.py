"""無 Docker 的工具單元測試；PGDMP 假檔僅用來驗證檔案流程，非真實 pg_restore。"""
from copy import deepcopy
from pathlib import Path
import json
import pytest
import yaml
from scripts import backup_restore as b
from scripts import schema_state

NAME = "a"*48 + ".jpg"
OTHER = "b"*48 + ".jpg"
HEAD = schema_state.alembic_head()
# 0001 基線 + Alembic 版本表 + 0002 之後新增的表（例如 recipe_catalog）。
TABLES = sorted(schema_state.BASELINE_TABLES | {"alembic_version", "recipe_catalog"})


class FakeDB:
    def __init__(self, restore=False):
        self.restore = restore
        self.project = b.RESTORE_PREFIX+"-test" if restore else b.SOURCE_DEFAULT
        self.state = {"revision": HEAD, "counts": {t: 0 for t in TABLES}, "avatars": [NAME]}
        self.state["counts"]["users"] = 1
        self.empty = True
        self.dumped = False
        self.restored = False
        self.revoked = False
        self.connected = False

    def quiescent(self):
        b.require(not self.connected, "active connection")

    def snapshot(self, revision=None):
        b.check_revision(self.state["revision"], revision or HEAD)
        return deepcopy(self.state)

    def dump(self, path):
        self.dumped = True
        path.write_bytes(b"PGDMP" + bytes(range(64)))

    def ensure_empty(self):
        b.require(self.restore and self.empty, "nonempty or source")

    def restore_dump(self, path):
        self.ensure_empty()
        assert path.read_bytes().startswith(b"PGDMP")
        self.restored = True
        self.empty = False

    def revoke(self):
        assert self.restore and self.restored
        self.revoked = True


@pytest.fixture
def setup(tmp_path):
    src = tmp_path/"source"; src.mkdir()
    (src/NAME).write_bytes(b"\xff\xd8fixture_jpeg\xff\xd9")
    (src/OTHER).write_bytes(b"\xff\xd8orphan\xff\xd9")
    return FakeDB(), src, tmp_path/"backup"


def test_backup_and_restore_success(setup, tmp_path):
    db,src,out=setup
    m=b.make_backup(db,src,out)
    assert db.dumped and not db.revoked
    assert b.verify_bundle(out)==m
    assert list((out/"avatars").iterdir())==[out/"avatars"/NAME]
    target=FakeDB(True)
    restored=tmp_path/"restored"
    b.restore_bundle(target,out,restored)
    assert target.restored and target.revoked
    assert (restored/NAME).read_bytes()==(src/NAME).read_bytes()
    assert (src/OTHER).exists()


@pytest.mark.parametrize("kind",["corrupt","missing","extra","manifest_path","bad_magic"])
def test_verify_rejects_bad_bundle(setup, kind):
    db,src,out=setup
    m=b.make_backup(db,src,out)
    if kind=="corrupt":
        p=out/"database.dump"; p.write_bytes(p.read_bytes()[:-1]+b"z")
    elif kind=="missing":
        (out/"avatars"/NAME).unlink()
    elif kind=="extra":
        (out/"secret.txt").write_text("extra")
    elif kind=="manifest_path":
        m["avatars"]=["../secret.jpg"]
        (out/"manifest.json").write_text(json.dumps(m))
    elif kind=="bad_magic":
        p=out/"database.dump"; p.write_bytes(b"OTHER"+p.read_bytes()[5:])
        m["files"]["database.dump"]=b.file_info(p)
        (out/"manifest.json").write_text(json.dumps(m))
    with pytest.raises(b.BackupError):
        b.verify_bundle(out)


def test_backup_refuses_overwrite_and_source_connection(setup):
    db,src,out=setup
    db.connected=True
    with pytest.raises(b.BackupError): b.make_backup(db,src,out)
    assert not db.dumped and not out.exists()
    db.connected=False
    b.make_backup(db,src,out)
    before=(out/"manifest.json").read_bytes()
    with pytest.raises(b.BackupError): b.make_backup(db,src,out)
    assert (out/"manifest.json").read_bytes()==before


def test_missing_avatar_removes_partial(setup):
    db,src,out=setup
    (src/NAME).unlink()
    with pytest.raises(OSError): b.make_backup(db,src,out)
    assert not out.exists()
    assert not list(out.parent.glob(".freshchef-backup-*"))


def test_changed_snapshot_refuses_publish(setup):
    db,src,out=setup
    original=db.dump
    def changed(p):
        original(p)
        db.state["counts"]["users"]+=1
    db.dump=changed
    with pytest.raises(b.BackupError): b.make_backup(db,src,out)
    assert not out.exists()


def test_restore_rejects_source_nonempty_and_existing_output(setup,tmp_path):
    db,src,out=setup
    b.make_backup(db,src,out)
    target=FakeDB(True)
    restored=tmp_path/"restored"
    with pytest.raises(b.BackupError): b.restore_bundle(db,out,restored)
    target.empty=False
    with pytest.raises(b.BackupError): b.restore_bundle(target,out,restored)
    target.empty=True
    restored.mkdir()
    with pytest.raises(b.BackupError): b.restore_bundle(target,out,restored)
    assert not target.restored and not target.revoked


def test_restore_bad_counts_does_not_publish_files(setup,tmp_path):
    db,src,out=setup
    b.make_backup(db,src,out)
    target=FakeDB(True)
    target.state["counts"]["users"]+=1
    with pytest.raises(b.BackupError): b.restore_bundle(target,out,tmp_path/"restored")
    assert target.restored and not target.revoked and not (tmp_path/"restored").exists()


def test_names_and_roles():
    assert b.avatar_names(["https://example.test/media/avatars/"+NAME,
                           "http://127.0.0.1:8000/media/avatars/"+NAME])==[NAME]
    for url in ["http://example.test/media/avatars/"+NAME,
                "https://example.test/media/avatars/../"+NAME,
                "https://example.test/media/avatars/"+NAME+"?x=1"]:
        with pytest.raises(b.BackupError): b.avatar_names([url])
    for project,restore in [(b.SOURCE_DEFAULT,True),(b.RESTORE_PREFIX,False),("../../x",False)]:
        with pytest.raises(b.BackupError): b.check_project(project,restore)


def test_link_rejected(setup):
    db,src,out=setup
    p=src/NAME; p.unlink()
    try: p.symlink_to(src/OTHER)
    except OSError: pytest.skip("This platform cannot create symlink")
    with pytest.raises(b.BackupError): b.make_backup(db,src,out)
    assert not out.exists()


def test_isolated_compose_and_pg_commands():
    doc=yaml.safe_load((b.ROOT/"compose.restore.yaml").read_text())
    s=doc["services"]["restore_db"]
    assert doc["name"]==b.RESTORE_PREFIX and s["network_mode"]=="none"
    assert "ports" not in s and s["volumes"]==["restore_data:/var/lib/postgresql/data"]
    assert s["environment"]["POSTGRES_DB"]==s["environment"]["POSTGRES_USER"]=="freshchef_restore"
    assert "--single-transaction" in b.RESTORE_WRAPPER
    assert "--clean" not in b.RESTORE_WRAPPER and "--create" not in b.RESTORE_WRAPPER
    assert "--no-owner" in b.RESTORE_WRAPPER and "--no-privileges" in b.RESTORE_WRAPPER


def _docker_target():
    db=b.DockerDB.__new__(b.DockerDB)
    db.restore=True; db.project=b.RESTORE_PREFIX+"-test"; db.service="restore_db"
    db.container="a"*64; db.db="freshchef_restore"; db.docker=["docker","--context","default"]
    return db


@pytest.mark.parametrize("bad",["project","service","volume","bind","network","port","privileged"])
def test_docker_guard_refuses_unsafe_target(bad):
    db=_docker_target()
    labels={"com.docker.compose.project":db.project,
            "com.docker.compose.service":db.service}
    mounts=[{"Type":"volume","Name":db.project+"_restore_data",
             "Destination":"/var/lib/postgresql/data"}]
    network="none"; ports=None; privileged=False
    if bad=="project": labels["com.docker.compose.project"]=b.SOURCE_DEFAULT
    if bad=="service": labels["com.docker.compose.service"]="postgres"
    if bad=="volume": mounts[0]["Name"]=b.SOURCE_DEFAULT+"_pg_data"
    if bad=="bind": mounts.append({"Type":"bind","Source":"/"})
    if bad=="network": network="bridge"
    if bad=="port": ports={"5432/tcp":[{"HostPort":"5432"}]}
    if bad=="privileged": privileged=True
    db.run_raw=lambda *args,**kwargs: "\n".join(json.dumps(x) for x in
            (labels,network,ports,mounts,privileged)).encode()
    with pytest.raises(b.BackupError): db.guard_container()


def test_revoke_only_on_restore_and_checks_active_count():
    db=_docker_target()
    calls=[]
    db.guard_container=lambda: calls.append("guard")
    db.identity=lambda: calls.append("identity")
    db.quiescent=lambda: calls.append("quiescent")
    def sql(query):
        calls.append(query)
        return "0"
    db.sql=sql
    db.revoke()
    assert calls[:3]==["guard","identity","quiescent"]
    assert "UPDATE public.user_sessions" in calls[3]
    assert "UPDATE public.admin_sessions" in calls[3]
    assert "UPDATE public.password_resets" in calls[3]
    assert calls[4].count("revoked_at IS NULL")==3
    db.restore=False
    with pytest.raises(b.BackupError): db.revoke()


def test_empty_db_rejected_before_restore_command():
    db=_docker_target()
    db.guard_container=lambda: None
    db.identity=lambda: None
    db.quiescent=lambda: None
    db.sql=lambda q: "1"
    with pytest.raises(b.BackupError): db.ensure_empty()


def test_alembic_head_matches_migration_chain():
    import re
    revs,downs={},set()
    for f in (b.ROOT/"alembic/versions").glob("*.py"):
        text=f.read_text(encoding="utf-8")
        rev=re.search(r'^revision\s*=\s*"([^"]+)"',text,re.M).group(1)
        down=re.search(r'^down_revision\s*=\s*(?:"([^"]+)"|None)',text,re.M).group(1)
        revs[rev]=f; downs.add(down)
    assert [r for r in revs if r not in downs]==[HEAD]
    assert schema_state.known_revision("0001") and schema_state.known_revision(HEAD)
    assert not schema_state.known_revision("9999") and not schema_state.known_revision("0001;--")


def test_manifest_records_head_revision_and_new_tables(setup):
    db,src,out=setup
    m=b.make_backup(db,src,out)
    assert m["revision"]==HEAD and "recipe_catalog" in m["counts"]
    assert b.verify_bundle(out)["counts"]==m["counts"]


@pytest.mark.parametrize("kind",["unknown_revision","missing_baseline","bad_table_name"])
def test_verify_rejects_bad_manifest_schema(setup,kind):
    db,src,out=setup
    m=b.make_backup(db,src,out)
    if kind=="unknown_revision": m["revision"]="9999"
    if kind=="missing_baseline": del m["counts"]["users"]
    if kind=="bad_table_name": m["counts"]["x;drop"]=0
    (out/"manifest.json").write_text(json.dumps(m))
    with pytest.raises(b.BackupError): b.verify_bundle(out)


def test_legacy_0001_manifest_still_verifies(setup):
    """舊版（30 張表、revision 0001）備份仍可驗證；還原時以 manifest 版本比對。"""
    db,src,out=setup
    db.state["revision"]="0001"
    db.state["counts"]={t:0 for t in schema_state.BASELINE_TABLES|{"alembic_version"}}
    db.state["counts"]["users"]=1
    with pytest.raises(b.BackupError): b.make_backup(db,src,out)  # 來源必須在 head
    db.snapshot=lambda revision=None: deepcopy(db.state)
    m=b.make_backup(db,src,out)
    assert m["revision"]=="0001" and b.verify_bundle(out)==m
    target=FakeDB(True); target.state=deepcopy(db.state)
    b.restore_bundle(target,out,src.parent/"restored")
    assert target.restored and target.revoked


def test_restore_rejects_revision_mismatch(setup,tmp_path):
    db,src,out=setup
    b.make_backup(db,src,out)
    target=FakeDB(True); target.state["revision"]="0001"
    with pytest.raises(b.BackupError): b.restore_bundle(target,out,tmp_path/"restored")
    assert not target.revoked and not (tmp_path/"restored").exists()


def _sql_db(tables,versions):
    db=_docker_target()
    queries=[]
    def sql(q):
        queries.append(q)
        if q==b.TABLE_SQL: return json.dumps(tables)
        if q==b.REVISION_SQL: return json.dumps(versions)
        if q==b.AVATAR_SQL: return "[]"
        if q.startswith("SELECT json_build_object("): return json.dumps({t:0 for t in tables})
        raise AssertionError(q)
    db.sql=sql
    return db,queries


def test_docker_snapshot_covers_all_migrated_tables():
    tables=sorted(schema_state.BASELINE_TABLES|{"alembic_version","recipe_catalog","shelf_life_rules"})
    db,queries=_sql_db(tables,[HEAD])
    snap=db.snapshot()
    assert snap["revision"]==HEAD and set(snap["counts"])==set(tables)
    count=[q for q in queries if q.startswith("SELECT json_build_object(")][0]
    assert 'public."recipe_catalog"' in count and 'public."shelf_life_rules"' in count


@pytest.mark.parametrize("tables,versions",[
    (sorted(schema_state.BASELINE_TABLES|{"alembic_version"}),["0001"] if HEAD!="0001" else ["9999"]),
    (sorted((schema_state.BASELINE_TABLES-{"users"})|{"alembic_version"}),[HEAD]),
    (sorted(schema_state.BASELINE_TABLES|{"alembic_version",'x"; DROP TABLE users; --'}),[HEAD]),
    (sorted(schema_state.BASELINE_TABLES|{"alembic_version"}),[HEAD,"0001"]),
])
def test_docker_snapshot_rejects_bad_schema_state(tables,versions):
    db,queries=_sql_db(tables,versions)
    with pytest.raises(b.BackupError): db.snapshot()
    assert not [q for q in queries if q.startswith("SELECT json_build_object(")]


class _Conn:
    def __init__(self,versions): self.versions=versions
    def __enter__(self): return self
    def __exit__(self,*a): return False
    def scalars(self,q): return iter(self.versions)
    def scalar(self,q): return "PostgreSQL 16"


@pytest.mark.parametrize("extra,versions,ok",[
    ({"recipe_catalog"},[HEAD],True),
    ({"recipe_catalog","shelf_life_rules"},[HEAD],True),
    (set(),["0001"] if HEAD!="0001" else ["9999"],False),
])
def test_check_db_accepts_migrated_tables_and_requires_head(monkeypatch,capsys,extra,versions,ok):
    from scripts import check_db
    tables=sorted(schema_state.BASELINE_TABLES|{"alembic_version"}|extra)
    monkeypatch.setattr(check_db,"engine",lambda: type("E",(),{"connect":lambda self:_Conn(versions)})())
    monkeypatch.setattr(check_db,"inspect",lambda conn: type("I",(),{"get_table_names":lambda self,schema:tables})())
    if ok:
        check_db.main()
        out=capsys.readouterr().out
        assert HEAD in out and all(t in out for t in extra)
    else:
        with pytest.raises(AssertionError): check_db.main()


def test_check_db_rejects_missing_baseline(monkeypatch):
    from scripts import check_db
    tables=sorted((schema_state.BASELINE_TABLES-{"users"})|{"alembic_version"})
    monkeypatch.setattr(check_db,"engine",lambda: type("E",(),{"connect":lambda self:_Conn([HEAD])})())
    monkeypatch.setattr(check_db,"inspect",lambda conn: type("I",(),{"get_table_names":lambda self,schema:tables})())
    with pytest.raises(AssertionError,match="users"): check_db.main()
