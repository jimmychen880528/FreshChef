"""Cloud container entrypoint: migrate then serve; provider supplies TLS ingress."""
import os, sys, subprocess
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backend.kernel.settings import pages_origin
from backend.kernel.security import key
from backend.identity.avatar import directory, image_url

if __name__ == '__main__':
    if not pages_origin():
        raise SystemExit('Set FRESHCHEF_PAGES_ORIGIN')
    if os.getenv('POSTGRES_SSLMODE') not in ('verify-full', 'verify-ca', 'require'):
        raise SystemExit('Set PostgreSQL TLS mode')
    key()
    if not image_url('probe.jpg').startswith('https://'):
        raise SystemExit('Set HTTPS AVATAR_PUBLIC_BASE_URL')
    directory().mkdir(parents=True, exist_ok=True)
    subprocess.run([sys.executable, '-m', 'alembic', 'upgrade', 'head'], cwd=ROOT, check=True)
    subprocess.run([sys.executable, 'scripts/check_db.py'], cwd=ROOT, check=True)
    port = int(os.getenv('PORT', '8000'))
    os.execv(sys.executable, [sys.executable, '-m', 'uvicorn', 'backend.main:app', '--host', '0.0.0.0', '--port', str(port), '--no-proxy-headers', '--no-access-log', '--log-config', 'deploy/logging.json'])
