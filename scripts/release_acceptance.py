"""Batch 15：可重現的離線候選驗收、獨立 PostgreSQL 驗收與本機唯讀 smoke。

只輸出固定步驟狀態、計數與退出碼；報告沒有 request/response/secret/原始日誌。
任何 profile 都不是正式發布授權。預設不讀 .env、不連 DB 或外部服務。
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
from urllib.parse import urlsplit
from xml.etree import ElementTree

ROOT=Path(__file__).resolve().parents[1]
TEST_TARGET=("127.0.0.1",5434,"freshchef_test","freshchef_test")
STEPS=(
    "manifest", "repository", "contract", "pytest_offline", "uvicorn_http",
    "frontend_logic", "frontend_build", "postgres_integration",
    "docker_http_readonly", "docker_demo_stack", "browser_fixture", "browser_postgres",
    "backup_restore", "external_services", "team_signoff"
)
OFFLINE_STEPS=STEPS[:7]


def safe_env(profile="offline", password=None):
    env={k:v for k,v in os.environ.items()
         if not k.startswith(("PG","POSTGRES_","AI_","SMTP_","FRESHCHEF_","JWT_","AVATAR_","DOCKER_AVATAR_","PYTEST_","UVICORN_","VITE_"))
         and k not in ("PYTHONOPTIMIZE","PYTHONPATH","PYTHONHOME","NODE_OPTIONS")}
    env.update(PYTHON_DOTENV_DISABLED="1", AI_ENABLED="0", AI_API_KEY="", AI_BASE_URL="",
               AI_TEXT_MODEL="", AI_VISION_MODEL="", SMTP_HOST="", SMTP_FROM="", SMTP_USER="",
               SMTP_PASSWORD="", POSTGRES_HOST="127.0.0.1", POSTGRES_PORT="1",
               POSTGRES_DB="never_connect",POSTGRES_USER="never_connect",POSTGRES_PASSWORD="replace_me",
               FRESHCHEF_PG_TEST="0",JWT_SECRET_KEY="synthetic_release_only_no_real_key_123456")
    if profile=="postgres":
        if not password or password=="replace_me":
            raise ValueError("請設定獨立測試密碼 FRESHCHEF_TEST_PASSWORD")
        host,port,db,user=TEST_TARGET
        env.update(POSTGRES_HOST=host,POSTGRES_PORT=str(port),POSTGRES_DB=db,POSTGRES_USER=user,
                   POSTGRES_PASSWORD=password,FRESHCHEF_PG_TEST="1")
    return env


def parse_junit(path, pg=False):
    root=ElementTree.parse(path).getroot()
    cases=list(root.iter("testcase"))
    def is_pg(case): return case.get("classname","").split(".")[-1].startswith("test_pg_")
    def bad(case): return case.find("failure") is not None or case.find("error") is not None
    def skipped(case): return case.find("skipped") is not None
    fail=sum(bad(c) for c in cases)
    skip=sum(skipped(c) for c in cases)
    pg_ok=sum(is_pg(c) and not bad(c) and not skipped(c) for c in cases)
    pg_skip=sum(is_pg(c) and skipped(c) for c in cases)
    total=len(cases)
    info={"testcases":total,"failures_or_errors":fail,"skipped":skip,"pg_passed":pg_ok,"pg_skipped":pg_skip}
    # 只允許精確預期的十個 PG skip；其他 skip 不可被視為完成。
    valid=(total>skip and not fail and ((pg and pg_ok>=10 and skip==0) or
                                    (not pg and pg_ok==0 and skip==pg_skip==10)))
    return valid,info


def local_base(value):
    u=urlsplit(value)
    if (u.scheme!="http" or u.hostname!="127.0.0.1" or not u.port or
        u.username or u.password or u.path not in ("","/") or u.query or u.fragment):
        raise ValueError("只允許 http://127.0.0.1:port")
    return value.rstrip("/")


def run_step(name, cmd, env, cwd=ROOT, timeout=600):
    started=time.monotonic()
    result={"status":"FAIL"}
    try:
        # 不留 stdout/stderr/junit 私密內容至公開報告，只留 exits 與數量。
        with tempfile.TemporaryFile() as log:
            r=subprocess.run(cmd,env=env,cwd=cwd,stdout=log,stderr=log,timeout=timeout,check=False)
        result.update(status="PASS" if r.returncode==0 else "FAIL",exit_code=r.returncode)
    except subprocess.TimeoutExpired:
        result["reason"]="timeout"
    except OSError:
        result["reason"]="command_unavailable"
    result["duration_seconds"]=round(time.monotonic()-started,2)
    print(f"{result['status']} {name}",flush=True)
    return result


def python_step(name, *args, env, timeout=600):
    return run_step(name,[sys.executable,*args],env,timeout=timeout)


def pytest_step(name, env, pg):
    with tempfile.TemporaryDirectory(prefix="freshchef-release-") as d:
        report=Path(d)/"pytest.xml"
        result=python_step(name,"-m","pytest","-q","-rs",f"--junitxml={report}",env=env,timeout=900)
        try:
            valid,info=parse_junit(report,pg=pg)
            result.update(info)
            if not valid: result["status"]="FAIL"
        except (OSError,ElementTree.ParseError):
            result["status"]="FAIL";result["reason"]="junit_missing_or_invalid"
        print(f"{result['status']} {name}（JUnit 檢查）",flush=True)
        return result


def blank_report(profile):
    return {"version":"1.3.5","candidate":"Batch15-RC1","profile":profile,
            "generated_at":datetime.now(timezone.utc).isoformat(),
            "checks":{name:{"status":"NOT_RUN"} for name in STEPS},
            "release_ready":False,
            "note":"本次執行結果不等同正式發布授權；未執行項目不可視為通過。"}


def offline(report, env):
    r=report["checks"]
    r["manifest"]=python_step("manifest","scripts/check_release_manifest.py",env=env)
    r["repository"]=python_step("repository","scripts/check_repository.py","--require-locks",env=env)
    r["contract"]=python_step("contract","scripts/check_structure.py",env=env)
    r["pytest_offline"]=pytest_step("pytest_offline",env,False)
    r["uvicorn_http"]=python_step("uvicorn_http","scripts/check_observability_runtime.py",env=env)
    r["frontend_logic"]=python_step("frontend_logic","scripts/check_frontend.py",env=env)
    npm=shutil.which("npm.cmd" if os.name=="nt" else "npm")
    if any(p.name!=".env.example" for p in (ROOT/"frontend").glob(".env*")):
        r["frontend_build"]={"status":"FAIL","reason":"frontend_local_env_present"}
    elif npm:
        r["frontend_build"]=run_step("frontend_build",[npm,"run","build"],env,cwd=ROOT/"frontend")
    else:
        r["frontend_build"]={"status":"FAIL","reason":"npm_unavailable"}
    return all(r[n]["status"]=="PASS" for n in OFFLINE_STEPS)


def postgres(report, env):
    r=report["checks"]
    preflight=python_step("postgres_preflight","scripts/release_pg_preflight.py",env=env)
    if preflight["status"]!="PASS":
        r["postgres_integration"]={"status":"FAIL","reason":"isolated_preflight_failed"}
        return False
    r["postgres_integration"]=pytest_step("postgres_integration",env,True)
    return r["postgres_integration"]["status"]=="PASS"


def save_report(report):
    folder=ROOT/"test-results"
    folder.mkdir(exist_ok=True)
    import stat
    info=folder.lstat()
    if not stat.S_ISDIR(info.st_mode) or (getattr(info,"st_file_attributes",0)&getattr(stat,"FILE_ATTRIBUTE_REPARSE_POINT",0x400)):
        raise RuntimeError("拒絕非正常報告目錄")
    # 不覆寫一份以前的驗收報告。
    name="release-"+report["profile"]+"-"+datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")+".json"
    with (folder/name).open("x",encoding="utf-8") as f:
        json.dump(report,f,ensure_ascii=False,indent=2)
    print("報告：test-results/"+name)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile",choices=("offline","postgres","live"),default="offline")
    parser.add_argument("--confirm-isolated-test",action="store_true")
    parser.add_argument("--base",default="http://127.0.0.1:5173")
    args=parser.parse_args()
    report=blank_report(args.profile)
    try:
        if args.profile=="offline":
            ok=offline(report,safe_env())
        elif args.profile=="postgres":
            if not args.confirm_isolated_test:
                raise ValueError("拒絕：須確認獨立 compose.test.yaml 測試 DB")
            ok=postgres(report,safe_env("postgres",os.getenv("FRESHCHEF_TEST_PASSWORD")))
        else:
            report["checks"]["docker_http_readonly"]=python_step("docker_http_readonly",
                "scripts/check_docker.py","--base",local_base(args.base),"--wait","60",env=safe_env(),timeout=100)
            ok=report["checks"]["docker_http_readonly"]["status"]=="PASS"
        report["profile_passed"]=ok
        # 清單摘要指向本次來源版本；報告不包含清單內容或本機路徑。
        import hashlib
        if (ROOT/"RELEASE_MANIFEST.sha256").is_file():
            report["manifest_sha256"]=hashlib.sha256((ROOT/"RELEASE_MANIFEST.sha256").read_bytes()).hexdigest()
        save_report(report)
        print("本次 profile 通過；正式發布仍需其餘門檻。" if ok else "本次 profile 未通過。請分項排查。")
        return 0 if ok else 1
    except (OSError,ValueError,RuntimeError) as exc:
        print("FAIL release acceptance："+type(exc).__name__,file=sys.stderr)
        return 1


if __name__=="__main__":
    sys.exit(main())
