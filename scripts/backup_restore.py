"""Batch 13：本機 Docker PostgreSQL + 頭像冷備份、完整性驗證、隔離還原。
不讀或備份 .env、不使用 shell 重導向二進位檔、不覆蓋來源 DB。
只接受操作者自己信任的備份。驗證 checksum 不是簽章或防竄改保證。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.schema_state import MIGRATION_TABLE, alembic_head, known_revision, table_problem  # noqa: E402
VERSION = "freshchef-modern-backup-v1"
SOURCE_DEFAULT = "freshchef-modern"
RESTORE_PREFIX = "freshchef-modern-restore"
NAME = re.compile(r"[a-z0-9][a-z0-9_-]{0,62}\Z")
AVATAR = re.compile(r"[0-9a-f]{48}\.jpg\Z")
SHA = re.compile(r"[0-9a-f]{64}\Z")
MAX_AVATAR = 5 * 1024 * 1024
# 表清單取自實際 DB（含 0002 以後 migration 新增的表）；revision 須為 alembic head，且 0001 基線表不可缺。
TABLE_SQL = "SELECT COALESCE(json_agg(tablename ORDER BY tablename),'[]'::json) FROM pg_tables WHERE schemaname='public'"
REVISION_SQL = f"SELECT COALESCE(json_agg(version_num ORDER BY version_num),'[]'::json) FROM public.{MIGRATION_TABLE}"
AVATAR_SQL = "SELECT COALESCE(json_agg(DISTINCT avatar_url ORDER BY avatar_url),'[]'::json) FROM public.users WHERE avatar_url IS NOT NULL"
ID_SQL = "SELECT json_build_object('db',current_database(),'role',current_user,'major',current_setting('server_version_num')::int / 10000)"
CONNECTION_SQL = "SELECT count(*) FROM pg_stat_activity WHERE datname=current_database() AND pid<>pg_backend_pid() AND backend_type='client backend'"
# 包含非系統 schema、relations、function 等。禁止在既有 DB 還原；不使用 --clean/--create。
EMPTY_SQL = """SELECT (SELECT count(*) FROM pg_namespace WHERE nspname NOT IN ('pg_catalog','information_schema','public') AND nspname NOT LIKE 'pg_%')
+ (SELECT count(*) FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname='public')
+ (SELECT count(*) FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace WHERE n.nspname='public')
+ (SELECT count(*) FROM pg_type t JOIN pg_namespace n ON n.oid=t.typnamespace WHERE n.nspname='public')
+ (SELECT count(*) FROM pg_extension WHERE extname<>'plpgsql')"""
REVOKE_SQL = """BEGIN;
UPDATE public.user_sessions SET revoked_at=now() WHERE revoked_at IS NULL;
UPDATE public.admin_sessions SET revoked_at=now() WHERE revoked_at IS NULL;
UPDATE public.password_resets SET revoked_at=now() WHERE revoked_at IS NULL;
COMMIT;"""
# 僅在容器內展開 POSTGRES 密碼；不印出、不透過 host command args。
# PGHOSTADDR/PGSERVICE 等隱含參數由容器內清除，強制 local Unix socket。
PG_WRAPPER = '''unset PGHOST PGHOSTADDR PGSERVICE PGSERVICEFILE PGPORT PGDATABASE PGUSER PGOPTIONS PGPASSFILE
export PGPASSWORD="$POSTGRES_PASSWORD"
test "$POSTGRES_DB" = "$1"
shift
exec "$@"'''
PSQL_WRAPPER = PG_WRAPPER.replace('exec "$@"','exec psql -X -q -A -t -v ON_ERROR_STOP=1 -w -h /var/run/postgresql -p 5432 -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "$1"')
DUMP_WRAPPER = PG_WRAPPER.replace('exec "$@"','exec pg_dump -w -h /var/run/postgresql -p 5432 -U "$POSTGRES_USER" -d "$POSTGRES_DB" --format=custom --lock-wait-timeout=10s')
RESTORE_WRAPPER = PG_WRAPPER.replace('exec "$@"','test "$POSTGRES_USER" = freshchef_restore\nexec pg_restore -w -h /var/run/postgresql -p 5432 -U "$POSTGRES_USER" -d "$POSTGRES_DB" --no-owner --no-privileges --single-transaction --exit-on-error')

class BackupError(RuntimeError):
    pass


def require(condition, message):
    if not condition:
        raise BackupError(message)


def check_project(project, restore=False):
    require(isinstance(project,str) and NAME.fullmatch(project), "Compose project 名稱不合法")
    is_restore = project == RESTORE_PREFIX or project.startswith(RESTORE_PREFIX+"-")
    require(is_restore == restore, "來源／還原 project 必須分開；還原名稱須為 freshchef-modern-restore 或其 -後綴")
    return project


def regular(path, directory=False):
    """拒絕 symlink、Windows junction/reparse point、特殊檔案；不跟隨父層連結。"""
    p = Path(os.path.abspath(path))
    for q in [*reversed(p.parents),p]:
        info = q.lstat()
        if stat.S_ISLNK(info.st_mode) or getattr(info,"st_file_attributes",0) & getattr(stat,"FILE_ATTRIBUTE_REPARSE_POINT",0x400):
            raise BackupError("不接受連結／junction 的備份或頭像路徑")
    info=p.lstat()
    require(stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode),"備份路徑不是預期的正常檔案／目錄")
    return p


def file_info(path):
    p=regular(path)
    h=hashlib.sha256()
    size=0
    with p.open("rb") as f:
        for chunk in iter(lambda:f.read(1024*1024),b""):
            size+=len(chunk);h.update(chunk)
    return {"size":size,"sha256":h.hexdigest()}


def avatar_names(urls):
    require(isinstance(urls,list),"頭像清單格式錯誤")
    names=set()
    for url in urls:
        require(isinstance(url,str),"頭像 URL 格式錯誤")
        try:
            u=urlsplit(url)
            filename=u.path.removeprefix("/media/avatars/")
            scheme_ok=u.scheme=="https" or (u.scheme=="http" and u.hostname in ("localhost","127.0.0.1","::1"))
            valid=scheme_ok and u.hostname and u.username is None and u.password is None and not u.query and not u.fragment and u.path=="/media/avatars/"+filename and AVATAR.fullmatch(filename)
            _=u.port
        except ValueError:
            valid=False
        require(valid,"資料庫含未預期的頭像網址；不猜測檔案位置")
        names.add(filename)
    return sorted(names)


def check_tables(names):
    problem=table_problem(names)
    require(not problem,problem or "資料表清單錯誤")
    return sorted(names)


def count_sql(tables):
    # 名稱已經 check_tables 限制為小寫識別字；仍加雙引號。
    return "SELECT json_build_object(" + ",".join(f"'{t}', (SELECT count(*) FROM public.\"{t}\")" for t in check_tables(tables)) + ")"


def table_counts(counts, tables=None):
    require(isinstance(counts,dict) and all(type(n) is int and n>=0 for n in counts.values()),"資料表筆數格式錯誤")
    check_tables(list(counts))
    if tables is not None: require(set(counts)==set(tables),"資料表筆數與實際表清單不符")
    return counts


def check_revision(revision, expected=None):
    require(isinstance(revision,str) and known_revision(revision),"Alembic revision 不在本 repo 的 migration 鏈上")
    if expected is not None: require(revision==expected,f"Alembic revision 不符：DB 為 {revision}，預期 {expected}")
    return revision


def manifest_for(folder, project, snapshot):
    files={"database.dump":file_info(folder/"database.dump")}
    for name in snapshot["avatars"]:
        files["avatars/"+name]=file_info(folder/"avatars"/name)
    return {"format":VERSION,"created_at":datetime.now(timezone.utc).isoformat(),
            "project":project,"database":"freshchef","server_major":16,"revision":snapshot["revision"],
            "counts":snapshot["counts"],"avatars":snapshot["avatars"],"files":files}


def verify_bundle(folder):
    folder=regular(folder,True)
    path=regular(folder/"manifest.json")
    require(path.stat().st_size<=16*1024*1024,"manifest 過大")
    def no_duplicates(pairs):
        d={}
        for k,v in pairs:
            require(k not in d,"manifest 重複欄位")
            d[k]=v
        return d
    try:
        m=json.loads(path.read_text(encoding="utf-8"),object_pairs_hook=no_duplicates)
    except (ValueError,UnicodeError) as exc:
        raise BackupError("manifest JSON 格式錯誤") from exc
    require(isinstance(m,dict) and m.get("format")==VERSION and m.get("database")=="freshchef" and m.get("server_major")==16,"不支援的備份版本")
    check_revision(m.get("revision"))
    check_project(m.get("project"))
    table_counts(m.get("counts"))
    names=m.get("avatars")
    require(isinstance(names,list) and all(isinstance(n,str) and AVATAR.fullmatch(n) for n in names) and names==sorted(set(names)),"manifest 頭像檔名不合法")
    require(len(names)<=m["counts"]["users"],"頭像數超出會員數")
    files=m.get("files")
    expected={"database.dump",*("avatars/"+n for n in names)}
    require(isinstance(files,dict) and set(files)==expected,"manifest 檔案清單錯誤")
    require(set(p.name for p in folder.iterdir())=={"database.dump","avatars","manifest.json"},"備份根目錄含非預期項目")
    avatars=regular(folder/"avatars",True)
    require(set(p.name for p in avatars.iterdir())==set(names),"頭像檔案缺漏或多餘")
    for rel in sorted(expected):
        info=files[rel]
        require(isinstance(info,dict) and set(info)=={"size","sha256"} and type(info["size"]) is int and info["size"]>=0 and isinstance(info["sha256"],str) and SHA.fullmatch(info["sha256"]),"manifest 雜湊格式不合法")
        p=regular(folder/rel)
        require(p.stat().st_size==info["size"],"備份檔案大小不符")
        if rel.startswith("avatars/"):
            require(0<info["size"]<=MAX_AVATAR,"頭像大小超限")
            with p.open("rb") as f: require(f.read(2)==b"\xff\xd8","頭像不是 JPEG 檔")
        else:
            with p.open("rb") as f: require(f.read(5)==b"PGDMP","不是 pg_dump custom archive")
        require(file_info(p)==info,"SHA256 完整性驗證失敗")
    return m


class DockerDB:
    """在本機 Docker context 使用明確 project 與 compose service；拒絕遠端 context。"""
    def __init__(self, project, restore=False):
        self.project=check_project(project,restore)
        self.restore=restore
        self.db="freshchef_restore" if restore else "freshchef"
        self.service="restore_db" if restore else "postgres"
        self.compose_file="compose.restore.yaml" if restore else "compose.yaml"
        self.context=self.run_raw(["docker","context","show"]).decode().strip()
        require(bool(re.fullmatch(r"[A-Za-z0-9_.-]+",self.context)),"Docker context 名稱不合法")
        endpoint=self.run_raw(["docker","context","inspect",self.context,"--format","{{.Endpoints.docker.Host}}"]).decode().strip()
        require(endpoint.startswith(("unix:///","npipe:////./pipe/")),"拒絕遠端 Docker context，請使用本機 Docker Desktop")
        self.docker=["docker","--context",self.context]
        self.compose=[*self.docker,"compose","-p",self.project,"-f",str(ROOT/self.compose_file)]
        ids=self.run_raw([*self.compose,"ps","-q",self.service]).decode().split()
        require(len(ids)==1 and re.fullmatch(r"[0-9a-f]{12,64}",ids[0]),"找不到唯一執行中的指定 PostgreSQL 容器")
        self.container=ids[0]
        self.guard_container()
        self.identity()

    @staticmethod
    def run_raw(cmd, stdin=None, stdout=None):
        try:
            # stderr 不輸出（可能含環境變數或資料列）；傳遞簡短錯誤類型。
            r=subprocess.run(cmd,stdin=stdin if stdin is not None else subprocess.DEVNULL,
                             stdout=stdout if stdout is not None else subprocess.PIPE,
                             stderr=subprocess.PIPE,cwd=ROOT,check=True)
            return r.stdout or b""
        except (OSError,subprocess.CalledProcessError) as exc:
            raise BackupError("Docker/PostgreSQL 指令失敗；請核對專用容器、密碼、狀態及指令版本（未顯示敏感 stderr）") from exc

    def guard_container(self):
        fmt="{{json .Config.Labels}}\n{{json .HostConfig.NetworkMode}}\n{{json .HostConfig.PortBindings}}\n{{json .Mounts}}\n{{json .HostConfig.Privileged}}"
        raw=self.run_raw([*self.docker,"inspect","--format",fmt,self.container]).decode().splitlines()
        require(len(raw)==5,"不能確認容器隔離設定")
        labels,network,ports,mounts,privileged=map(json.loads,raw)
        require(isinstance(labels,dict) and labels.get("com.docker.compose.project")==self.project and labels.get("com.docker.compose.service")==self.service,"Docker project/service 標籤不符")
        volume=self.project+("_restore_data" if self.restore else "_pg_data")
        require(isinstance(mounts,list) and len(mounts)==1 and mounts[0].get("Type")=="volume" and mounts[0].get("Name")==volume and mounts[0].get("Destination")=="/var/lib/postgresql/data","不接受非原專案指定的 PG volume 或其他 mount")
        if self.restore:
            require(network=="none" and not ports and not privileged,"還原容器不是無網路、無對外 port 的隔離容器")

    def exec(self, script, *args, stdin=None, stdout=None):
        # 使用已驗證容器 ID；避免 project 重建後寫到另一個容器。
        return self.run_raw([*self.docker,"exec","-i",self.container,"sh","-ec",script,"sh",self.db,*args],stdin,stdout)

    def sql(self, sql):
        return self.exec(PSQL_WRAPPER,sql).decode("utf-8").strip()

    def identity(self):
        ident=json.loads(self.sql(ID_SQL))
        require(ident["db"]==self.db and ident["major"]==16,"DB 名稱或 PostgreSQL major 不符")
        if self.restore: require(ident["role"]=="freshchef_restore","還原角色不符")

    def quiescent(self):
        require(self.sql(CONNECTION_SQL)=="0","仍有其他 DB 連線；請先停止全部 API、工作排程與其他寫入者")

    def snapshot(self, revision=None):
        """revision 預設為目前程式的 alembic head（備份來源）；還原時改用 manifest 記錄的版本。"""
        tables=check_tables(json.loads(self.sql(TABLE_SQL)))
        versions=json.loads(self.sql(REVISION_SQL))
        require(isinstance(versions,list) and len(versions)==1,"alembic_version 必須恰好一筆")
        rev=check_revision(versions[0],revision or alembic_head())
        return {"revision":rev,"counts":table_counts(json.loads(self.sql(count_sql(tables))),tables),"avatars":avatar_names(json.loads(self.sql(AVATAR_SQL)))}

    def dump(self, path):
        with path.open("xb") as f:
            self.exec(DUMP_WRAPPER,stdout=f)
        with path.open("rb") as f:
            self.exec('test "$POSTGRES_DB" = "$1"; exec pg_restore --list',stdin=f)

    def ensure_empty(self):
        require(self.restore,"禁止還原至來源 project")
        self.guard_container()
        self.identity()
        self.quiescent()
        require(self.sql(EMPTY_SQL)=="0","還原 DB 不是全新空白；不會清除或覆寫")

    def restore_dump(self,path):
        self.ensure_empty()
        with regular(path).open("rb") as f:
            self.exec(RESTORE_WRAPPER,stdin=f)

    def revoke(self):
        require(self.restore,"禁止撤銷來源 session")
        self.guard_container()
        self.identity()
        self.quiescent()
        self.sql(REVOKE_SQL)
        active="+".join(f"(SELECT count(*) FROM public.{t} WHERE revoked_at IS NULL)" for t in ("user_sessions","admin_sessions","password_resets"))
        require(self.sql("SELECT "+active)=="0","隔離 DB 尚有有效 session 或重設憑證")


def make_backup(db, avatars, output):
    require(not db.restore,"不可將還原容器作為來源")
    source=regular(avatars,True)
    output=Path(os.path.abspath(output))
    require(output!=source and source not in output.parents and output not in source.parents,"備份與頭像路徑須分開")
    require(not output.exists() and not output.is_symlink(),"備份目錄已存在；請使用新名稱")
    parent=regular(output.parent,True)
    require(output.parent==parent,"備份 parent 非預期目錄")
    db.quiescent()
    start=db.snapshot()
    staging=Path(tempfile.mkdtemp(prefix=".freshchef-backup-",dir=parent))
    try:
        (staging/"avatars").mkdir(mode=0o700)
        db.dump(staging/"database.dump")
        for n in start["avatars"]:
            p=regular(source/n)
            require(p.stat().st_size<=MAX_AVATAR,"頭像大小異常")
            with p.open("rb") as f, (staging/"avatars"/n).open("xb") as out: shutil.copyfileobj(f,out)
            require(file_info(p)==file_info(staging/"avatars"/n),"備份期間頭像檔案改變")
        db.quiescent()
        require(db.snapshot()==start,"備份期間 DB 狀態改變；請確認停機")
        m=manifest_for(staging,db.project,start)
        (staging/"manifest.json").write_text(json.dumps(m,ensure_ascii=False,indent=2),encoding="utf-8")
        verify_bundle(staging)
        require(not output.exists() and not output.is_symlink(),"備份目的地已存在")
        # 檔案由 mkdtemp 的私有 parent 保護；Windows 仍須使用受保護的資料夾與磁碟。
        staging.rename(output)
        return m
    finally:
        if staging.exists(): shutil.rmtree(staging)


def restore_bundle(db, backup, output):
    require(db.restore,"禁止還原至來源 project")
    backup=regular(backup,True)
    m=verify_bundle(backup)
    require(db.project!=m["project"],"來源與還原 project 相同")
    output=Path(os.path.abspath(output))
    require(output!=backup and backup not in output.parents and output not in backup.parents,"還原頭像與備份路徑須分開")
    require(not output.exists() and not output.is_symlink(),"還原頭像目的地已存在；不會覆寫")
    regular(output.parent,True)
    db.ensure_empty()
    # 私有 staging copy；再次核對完整性後才寫 DB。避免直接讀可被替換的來源。
    staging=Path(tempfile.mkdtemp(prefix=".freshchef-restore-",dir=output.parent))
    try:
        copy=staging/"bundle"; copy.mkdir(mode=0o700)
        (copy/"avatars").mkdir(mode=0o700)
        for rel in ("manifest.json","database.dump",*("avatars/"+n for n in m["avatars"])):
            with regular(backup/rel).open("rb") as f, (copy/rel).open("xb") as out: shutil.copyfileobj(f,out)
        require(verify_bundle(copy)==m,"備份在驗證後被修改")
        db.restore_dump(copy/"database.dump")
        expected={"revision":m["revision"],"counts":m["counts"],"avatars":m["avatars"]}
        require(db.snapshot(m["revision"])==expected,"還原後資料表、筆數或頭像關聯不符；保留隔離 DB 供檢查")
        db.revoke()  # 還原的 token / reset 不應重新有效
        require(db.snapshot(m["revision"])==expected,"撤銷 session 後資料筆數異常")
        require(not output.exists() and not output.is_symlink(),"還原頭像目的地已存在")
        (copy/"avatars").rename(output)
        return m
    finally:
        shutil.rmtree(staging)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    sub=parser.add_subparsers(dest="command",required=True)
    b=sub.add_parser("backup"); b.add_argument("--source-project",default=SOURCE_DEFAULT); b.add_argument("--avatars",type=Path,required=True); b.add_argument("--output",type=Path,required=True); b.add_argument("--confirm-quiesced",action="store_true")
    v=sub.add_parser("verify"); v.add_argument("--backup",type=Path,required=True)
    r=sub.add_parser("restore"); r.add_argument("--restore-project",default=RESTORE_PREFIX); r.add_argument("--backup",type=Path,required=True); r.add_argument("--avatars-output",type=Path,required=True); r.add_argument("--confirm-trusted-backup",action="store_true")
    args=parser.parse_args()
    try:
        if args.command=="verify":
            m=verify_bundle(args.backup)
        elif args.command=="backup":
            require(args.confirm_quiesced,"請先停止所有寫入者並確認 --confirm-quiesced")
            m=make_backup(DockerDB(args.source_project),args.avatars,args.output)
        else:
            require(args.confirm_trusted_backup,"只還原自己信任的備份，需 --confirm-trusted-backup")
            m=restore_bundle(DockerDB(args.restore_project,restore=True),args.backup,args.avatars_output)
        print(f"PASS {args.command}：Alembic {m['revision']}，{len(m['counts'])} 張表（含 Alembic），{len(m['avatars'])} 個關聯頭像")
        if args.command=="verify": print("文件與 checksum 已核對；尚不代表 pg_restore 實際通過。")
        return 0
    except (BackupError,OSError,ValueError,KeyError,TypeError) as exc:
        print("FAIL "+(str(exc) if isinstance(exc,BackupError) else type(exc).__name__),file=sys.stderr)
        return 1

if __name__=="__main__":
    sys.exit(main())
