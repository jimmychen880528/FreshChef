"""Batch 10：repo 與依賴鎖檔前置檢查；不連 DB、不讀本機 .env、不修改檔案。"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path, PurePosixPath
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
REQUIRED = (
    "README.md", ".env.example", ".gitignore", ".gitattributes", ".python-version", ".nvmrc",
    "pyproject.toml", "frontend/package.json", "backend/main.py",
    "database/001_schema.sql", "database/seed.sql", "alembic/versions/0001_baseline.py",
    "frontend/index.html", "frontend/admin.html", "docs/FreshChef_API_V1.3.5.yaml",
    "compose.yaml", "compose.test.yaml", ".github/workflows/ci.yml",
    "compose.full.yaml", ".dockerignore", "deploy/api.Dockerfile", "deploy/web.Dockerfile",
    "deploy/nginx.conf", "deploy/docker_runtime.py", "scripts/check_docker.py", "docs/BATCH11_DOCKER.md",
    "compose.e2e.yaml", "requirements-e2e.txt", "scripts/run_browser_e2e.py",
    "e2e/browser_fixture.py", "e2e/browser_workflow.py", "e2e/postgres_server.py",
    "tests/test_e2e_support.py", "docs/BATCH12_E2E.md", "docs/BATCH12_ENDPOINT_CHECKLIST.md",
    "compose.restore.yaml", "scripts/backup_restore.py", "scripts/schema_state.py", "scripts/backup_ci_fixture.py",
    "tests/test_backup_restore.py", "docs/BATCH13_SECURITY_BACKUP.md",
    "backend/observability.py", "backend/ops.py", "deploy/logging.json",
    "frontend/src/admin_status.ts", "tests/test_observability.py", "docs/BATCH14_OBSERVABILITY.md",
    "scripts/check_observability_runtime.py",
    "compose.demo.yaml", "scripts/demo_init.py", "scripts/demo_environment.py",
    "scripts/release_acceptance.py", "scripts/release_pg_preflight.py", "scripts/check_release_manifest.py",
    "tests/test_release.py", "docs/BATCH15_RELEASE.md", "docs/BATCH15_DEMO.md",
    "docs/BATCH15_USER_GUIDE.md", "docs/BATCH15_RELEASE_GATES.md", "RELEASE_MANIFEST.sha256",
)
PRIVATE_DIRS = {".venv", "node_modules", "dist", "instance", "backups", "test-results",
                "__pycache__", ".pytest_cache", ".local-data", ".idea", ".vscode", ".git"}
PRIVATE_EXTENSIONS = {".pem", ".key", ".dump", ".pgdump", ".sqlite", ".sqlite3",
                      ".zip", ".pyc", ".log"}


def forbidden_path(name: str) -> bool:
    p = PurePosixPath(name)
    leaf = p.name.casefold()
    return (any(part.casefold() in PRIVATE_DIRS for part in p.parts)
            or any(part.startswith((".freshchef-backup-", ".freshchef-restore-")) for part in p.parts)
            or (leaf.startswith(".env.") and leaf != ".env.example")
            or leaf in {".env", ".envrc"}
            or p.suffix.casefold() in PRIVATE_EXTENSIONS
            or leaf in {".ds_store", "thumbs.db"})


def load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def check_npm_lock(root: Path) -> None:
    manifest = load_json(root / "frontend/package.json")
    lock = load_json(root / "frontend/package-lock.json")
    if lock.get("lockfileVersion") != 3 or not isinstance(lock.get("packages"), dict):
        raise ValueError("npm lock 格式非本專案預期的 v3")
    packages = lock["packages"]
    top = packages.get("", {})
    for key in ("name", "version", "dependencies", "devDependencies", "optionalDependencies"):
        if top.get(key) != manifest.get(key):
            raise ValueError(f"npm lock root 與 manifest 的 {key} 不一致")
    for name, data in packages.items():
        if not name:
            continue
        # 本 repo 無本機 workspace/連結依賴：外部依賴須有 HTTPS registry 來源及 SRI。
        url = urlsplit(data.get("resolved", ""))
        if (url.scheme != "https" or url.hostname != "registry.npmjs.org"
                or url.username or url.password or url.query or url.fragment
                or not str(data.get("integrity", "")).startswith("sha512-")):
            raise ValueError(f"npm lock 非預期 registry 或 integrity：{name}")
    if len(packages) <= 1:
        raise ValueError("npm lock 缺少依賴解析")


def check_uv_lock(root: Path) -> None:
    manifest = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))
    lock = tomllib.loads((root / "uv.lock").read_text(encoding="utf-8"))
    project = manifest["project"]
    packages = lock.get("package", [])
    matches = [p for p in packages if p.get("name") == project["name"]]
    if (lock.get("version") != 1 or lock.get("requires-python") != project["requires-python"]
            or len(matches) != 1 or matches[0].get("version") != project["version"]
            or len(packages) <= 1):
        raise ValueError("uv lock 根專案／Python 需求或解析內容不一致")
    for p in packages:
        if p is matches[0]:
            continue
        url = urlsplit(p.get("source", {}).get("registry", ""))
        if (url.scheme != "https" or url.hostname != "pypi.org"
                or url.username or url.password or url.query or url.fragment):
            raise ValueError(f"uv lock 非預期 registry：{p.get('name')}")
        # 只允許正式 PyPI 發行檔與 hash；uv lock --check / sync 才是解析一致性的權威檢查。
        artifacts = ([p["sdist"]] if "sdist" in p else []) + p.get("wheels", [])
        if not artifacts:
            raise ValueError(f"uv lock 缺發行檔：{p.get('name')}")
        for a in artifacts:
            u = urlsplit(a.get("url", ""))
            if (u.scheme != "https" or u.hostname != "files.pythonhosted.org"
                    or u.username or u.password or u.query or u.fragment
                    or not str(a.get("hash", "")).startswith("sha256:")):
                raise ValueError(f"uv lock 發行檔來源或 hash 錯誤：{p.get('name')}")


def tracked_paths(root: Path) -> list[str] | None:
    git = shutil.which("git")
    if not git:
        return None
    result = subprocess.run([git, "-C", str(root), "rev-parse", "--show-toplevel"],
                            capture_output=True, check=False)
    if result.returncode or Path(result.stdout.decode("utf-8", errors="surrogateescape").strip()).resolve() != root.resolve():
        return None
    result = subprocess.run([git, "-C", str(root), "ls-files", "-z"],
                            capture_output=True, check=True)
    return [n.decode("utf-8", errors="surrogateescape") for n in result.stdout.split(b"\0") if n]


def inspect(root: Path, require_locks: bool = False, require_git: bool = False) -> tuple[list[str], list[str]]:
    notes, errors = [], []
    for rel in REQUIRED:
        if not (root / rel).is_file():
            errors.append(f"缺必要檔案：{rel}")
    if errors:
        return notes, errors
    notes.append("PASS 單一 repo 必要路徑")
    for rel, checker in (("uv.lock", check_uv_lock), ("frontend/package-lock.json", check_npm_lock)):
        if not (root / rel).is_file():
            (errors if require_locks else notes).append(f"缺鎖檔：{rel}")
            continue
        try:
            checker(root)
            notes.append(f"PASS {rel} 基本結構與來源檢查")
        except (ValueError, KeyError, TypeError, OSError, AttributeError) as exc:
            errors.append(f"{rel} 檢查失敗：{type(exc).__name__}")
    names = tracked_paths(root)
    if names is None:
        (errors if require_git else notes).append("未初始化此專案的 Git repository（ZIP 正常）")
    else:
        bad = sorted(n for n in names if forbidden_path(n))
        # Never print paths that could themselves include private data.
        if bad:
            errors.append(f"Git 已追蹤/暫存 {len(bad)} 個禁止提交的路徑；請本機執行 git status 核對")
        else:
            notes.append("PASS Git 追蹤路徑未包含禁止項")
        if require_locks:
            for rel in ("uv.lock", "frontend/package-lock.json"):
                if rel not in names:
                    errors.append(f"鎖檔未由 Git 追蹤：{rel}")
    return notes, errors


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--require-locks", action="store_true", help="缺鎖檔時回傳失敗")
    parser.add_argument("--require-git", action="store_true", help="CI/提交前要求專案根目錄是 Git repo")
    args = parser.parse_args()
    notes, errors = inspect(ROOT, args.require_locks, args.require_git)
    for line in notes:
        print(line)
    for line in errors:
        print("FAIL " + line, file=sys.stderr)
    if not errors:
        print("Repository policy PASS（非 DB/API 實機或完整資安掃描）")
    return int(bool(errors))


if __name__ == "__main__":
    sys.exit(main())
