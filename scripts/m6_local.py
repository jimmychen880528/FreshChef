"""Windows local M6 preview, isolated from the team and M7 databases."""
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import threading
import time
import webbrowser
from urllib.request import urlopen

import psycopg
import uvicorn
from fastapi.staticfiles import StaticFiles

ROOT = Path(__file__).resolve().parents[1]
LOCAL = ROOT.parent / ".runtime" / "m6local"
BIN = ROOT.parent / ".check/node_modules/@embedded-postgres/windows-x64/native/bin"
PG = LOCAL / "data"
URL = "http://127.0.0.1:8016/"


def run(*args):
    subprocess.run(args, check=True, cwd=ROOT)


def secret(name):
    path = LOCAL / name
    if not path.exists():
        path.write_text(secrets.token_hex(32), encoding="ascii")
    return path.read_text(encoding="ascii").strip()


def open_page():
    for _ in range(60):
        try:
            with urlopen(URL+"m6-ready", timeout=1) as r:
                if r.read() == b'"m6-local"':
                    webbrowser.open(URL+"#16")
                    return
        except OSError:
            time.sleep(.5)


def ensure_ollama():
    def online():
        try:
            with urlopen("http://127.0.0.1:11434/api/version", timeout=2) as response:
                return response.status == 200
        except OSError:
            return False

    if online():
        return
    exe = Path(os.environ["LOCALAPPDATA"]) / "Programs/Ollama/ollama.exe"
    if exe.is_file():
        subprocess.Popen([exe, "serve"], creationflags=subprocess.CREATE_NO_WINDOW,
                         env=dict(os.environ, OLLAMA_HOST="127.0.0.1:11434"),
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(15):
            time.sleep(1)
            if online():
                return
    print("Ollama is not ready. Rule-based planning is available.")


def sync_catalog():
    """Reuse main's converters while keeping rated rows and existing IDs intact."""
    from sqlalchemy.dialects.postgresql import insert
    from backend.kernel.db import transaction
    from backend.models import RecipeCatalog
    from scripts import import_official_recipes as official, import_recipe_library as library

    with transaction() as session:
        for source in (official, library):
            rows = source.load()
            errors = source.validate(rows)
            if errors:
                raise ValueError(errors[:5])
            for start in range(0, len(rows), 100):
                batch = [{k: row[k] for k in source.FIELDS} for row in rows[start:start+100]]
                stmt = insert(RecipeCatalog).values(batch)
                session.execute(stmt.on_conflict_do_update(
                    index_elements=["source", "external_id"],
                    set_={k: getattr(stmt.excluded, k) for k in source.FIELDS if k not in ("source","external_id")}))
            print(f"M6 catalog: {len(rows)} {rows[0]['source']}", flush=True)


def main():
    LOCAL.mkdir(parents=True, exist_ok=True)
    os.chdir(ROOT)
    with socket.socket() as sock:
        if sock.connect_ex(("127.0.0.1", 8016)) == 0:
            with urlopen(URL+"m6-ready", timeout=2) as r:
                if r.read() != b'"m6-local"':
                    raise RuntimeError("Port 8016 is in use")
            webbrowser.open(URL+"#16")
            return
    os.environ.update(M6_MARKET_CACHE=str(LOCAL/"markets"), POSTGRES_DB="freshchef_m6", POSTGRES_USER="m6_local",
        POSTGRES_HOST="127.0.0.1", POSTGRES_PORT="55448",
        POSTGRES_PASSWORD=secret("pg.key"), JWT_SECRET_KEY=secret("jwt.key"),
        OLLAMA_BASE_URL="http://127.0.0.1:11434", OLLAMA_MODEL="qwen2.5:7b",
        OLLAMA_TIMEOUT_SECONDS="60")
    ensure_ollama()
    subprocess.run(["node","node_modules/vite/bin/vite.js","build"],cwd=ROOT/"frontend",check=True)
    if not (PG/"PG_VERSION").exists():
        run(BIN/"initdb.exe", "-D", PG, "-U", "m6_local", "-A", "scram-sha-256",
            "--pwfile="+str(LOCAL/"pg.key"), "--locale=C", "-E", "UTF8")
    ctl = [BIN/"pg_ctl.exe", "-D", PG]
    started = subprocess.run([*ctl,"status"],stdout=subprocess.DEVNULL).returncode != 0
    if started:
        run(*ctl, "-l", LOCAL/"postgres.log", "-o", "-p 55448 -h 127.0.0.1", "-w", "start")
    try:
        with psycopg.connect(host="127.0.0.1",port=55448,user="m6_local",dbname="postgres",
                             password=os.environ["POSTGRES_PASSWORD"],autocommit=True) as db:
            if not db.execute("SELECT 1 FROM pg_database WHERE datname='freshchef_m6'").fetchone():
                db.execute("CREATE DATABASE freshchef_m6")
        run(sys.executable, "-m", "alembic", "upgrade", "head")
        from backend.kernel.db import transaction
        from backend.main import app
        from backend.pricing.infrastructure.price_cache import live_prices
        live_prices()
        if not (LOCAL/"seeded").exists():
            with transaction() as s:
                s.connection().exec_driver_sql((ROOT/"database/seed.sql").read_text(encoding="utf8").replace("%","%%"))
            (LOCAL/"seeded").touch()

        if not (LOCAL/"catalog-seeded").exists():
            run(sys.executable, "-X", "utf8", "scripts/import_curated_recipes.py", "--apply")
            (LOCAL/"catalog-seeded").touch()

        if not (LOCAL/"official-f843c84").exists():
            sync_catalog()
            (LOCAL/"official-f843c84").touch()

        @app.get("/m6-ready", include_in_schema=False)
        def ready():
            return "m6-local"

        app.mount("/", StaticFiles(directory=ROOT/"frontend/dist",html=True))
        if "--no-browser" not in sys.argv:
            threading.Thread(target=open_page,daemon=True).start()
        print("M6  "+URL+"#16   Ctrl+C to stop",flush=True)
        uvicorn.run(app, host="127.0.0.1", port=8016)
    finally:
        if started:
            run(*ctl,"-m","fast","-w","stop")


if __name__ == "__main__":
    main()
