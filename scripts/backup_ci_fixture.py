"""只供 GitHub hosted CI 的合成備份驗收；禁止接入日常開發或正式 DB。"""
import os
import sys
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))


def main():
    expected={"CI":"true","GITHUB_ACTIONS":"true",
              "POSTGRES_HOST":"127.0.0.1","POSTGRES_PORT":"15435",
              "POSTGRES_DB":"freshchef","POSTGRES_USER":"freshchef_app",
              "POSTGRES_PASSWORD":"isolated_backup_ci_only"}
    if any(os.environ.get(k)!=v for k,v in expected.items()) or not os.environ.get("SOURCE_PROJECT","").startswith("freshchef-backup-ci-"):
        raise SystemExit("拒絕：此 fixture 只能執行於獨立 GitHub hosted CI")
    if (ROOT/".env").exists():
        raise SystemExit("拒絕：CI 不應有開發 .env")
    if Path(os.environ.get("AVATAR_DIRECTORY","")).resolve()!=ROOT/"instance/backup-ci-avatars":
        raise SystemExit("拒絕：非 CI 頭像目錄")
    from fastapi.testclient import TestClient
    from backend.main import create_app
    from backend.kernel.db import engine
    from scripts.check_docker import synthetic_png
    creds={"email":"backup-ci@example.test","password":"Synthetic-Backup-Only-123!"}
    try:
        with TestClient(create_app()) as c:
            r=c.post("/api/v1/auth/register",json={**creds,"display_name":"備份合成測試"})
            assert r.status_code==201
            r=c.post("/api/v1/auth/login",json=creds)
            assert r.status_code==200
            token=r.json()["data"]["access_token"]
            r=c.post("/api/v1/users/me/avatar",headers={"Authorization":"Bearer "+token},
                     files={"file":("fixture.png",synthetic_png(),"image/png")})
            assert r.status_code==200
            assert len(list((ROOT/"instance/backup-ci-avatars").glob("*.jpg")))==1
        print("PASS 合成會員、登入 session、頭像")
    finally:
        engine().dispose()


if __name__=="__main__":
    main()
