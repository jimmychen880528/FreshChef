"""無 Docker 的工具單元測試；PGDMP 假檔僅用來驗證檔案流程，非真實 pg_restore。"""
from copy import deepcopy
from pathlib import Path
import json
import pytest
import yaml
from scripts import backup_restore as b

NAME = "a"*48 + ".jpg"
OTHER = "b"*48 + ".jpg"


class FakeDB:
    def __init__(self, restore=False):
        self.restore = restore
        self.project = b.RESTORE_PREFIX+"-test" if restore else b.SOURCE_DEFAULT
        self.state = {"counts": {t: 0 for t in b.TABLES}, "avatars": [NAME]}
        self.state["counts"]["users"] = 1
        self.empty = True
        self.dumped = False
        self.restored = False
        self.revoked = False
        self.connected = False

    def quiescent(self):
        b.require(not self.connected, "active connection")

    def snapshot(self):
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
