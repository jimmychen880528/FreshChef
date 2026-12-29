"""Batch 11 容器配置/入口的無 Docker 單元測試；整合測試見 CI docker-smoke。"""
import io
import os
import re
from pathlib import Path
from unittest.mock import patch

import pytest
import yaml
from PIL import Image

from deploy import docker_runtime as runtime
from scripts import check_docker as smoke

ROOT = Path(__file__).resolve().parents[1]


def read(name):
    return (ROOT / name).read_text(encoding="utf-8")


def overlay():
    return yaml.safe_load(read("compose.full.yaml"))["services"]


def test_shared_db_and_dependencies():
    base = yaml.safe_load(read("compose.yaml"))
    s = overlay()
    assert base["name"] == "freshchef-modern"
    assert base["services"]["postgres"]["volumes"] == ["pg_data:/var/lib/postgresql/data"]
    assert "postgres" not in s
    assert "volumes" not in yaml.safe_load(read("compose.full.yaml"))
    assert "M2_USAGE_PATH" not in s["api"]["environment"]
    assert s["migrate"]["depends_on"]["postgres"]["condition"] == "service_healthy"
    assert s["api"]["depends_on"]["migrate"]["condition"] == "service_completed_successfully"
    assert s["web"]["depends_on"]["api"]["condition"] == "service_healthy"
    for name in ("migrate", "api"):
        assert s[name]["environment"]["POSTGRES_HOST"] == "postgres"
        assert s[name]["environment"]["POSTGRES_PORT"] == "5432"
    assert "JWT_SECRET_KEY" not in s["migrate"]["environment"]
    assert "AI_API_KEY" not in s["migrate"]["environment"]


def test_local_ports_and_avatar_persistence():
    s = overlay()
    for name in ("api", "web"):
        assert s[name]["ports"][0].startswith("127.0.0.1:")
    mount = next(volume for volume in s["api"]["volumes"] if isinstance(volume, dict))
    assert mount["source"] == "${DOCKER_AVATAR_HOST_DIRECTORY:-./instance/avatars}"
    assert mount["bind"]["create_host_path"] is False
    assert mount["target"] == s["api"]["environment"]["AVATAR_DIRECTORY"]
    for config in s.values():
        assert config["read_only"] is True and config["cap_drop"] == ["ALL"]


def test_docker_images_locked_nonroot():
    api, web = read("deploy/api.Dockerfile"), read("deploy/web.Dockerfile")
    assert "uv sync --locked --no-dev" in api
    assert "USER 10001:10001" in api
    assert "npm ci" in web and "npm run build" in web and "USER nginx" in web
    ignore = read(".dockerignore")
    assert "**/.env*" in ignore and "**/instance/**" in ignore
    assert "!uv.lock" in ignore and "!frontend/package-lock.json" in ignore


def test_proxy_route_configuration():
    conf = read("deploy/nginx.conf")
    regex = re.search(r"location ~ (\S+) \{", conf).group(1)
    for path in ("/api/v1/health", "/api/v1/auth/register", "/media/avatars/a.jpg",
                 "/docs", "/docs/oauth2-redirect", "/redoc", "/openapi.json", "/openapi.yaml"):
        assert re.match(regex, path)
    for path in ("/", "/admin.html", "/assets/index.js", "/openapixjson", "/docs-other"):
        assert not re.match(regex, path)
    assert "proxy_pass http://freshchef_api;" in conf
    assert "server api:8000 resolve;" in conf
    assert "client_max_body_size 8m;" in conf


def test_runtime_migrate_only():
    with patch.object(runtime, "check_database_env"), patch.object(runtime, "run_script") as run, \
            patch.object(runtime.sys, "argv", ["docker_runtime.py", "migrate"]), patch.object(runtime.os, "chdir"):
        runtime.main()
        assert [c.args for c in run.call_args_list] == [
            ("-m", "alembic", "upgrade", "head"), ("scripts/check_db.py",)]


def test_runtime_serve_preflight():
    with patch.object(runtime, "check_database_env"), patch.object(runtime, "check_api_env") as check, \
            patch.object(runtime, "run_script") as run, patch.object(runtime.os, "execv") as execv, \
            patch.object(runtime.sys, "argv", ["docker_runtime.py", "serve"]), patch.object(runtime.os, "chdir"):
        runtime.main()
        check.assert_called_once()
        run.assert_called_once_with("scripts/check_db.py")
        assert "--no-proxy-headers" in execv.call_args.args[1]
        assert "backend.main:app" in execv.call_args.args[1]


def test_api_preflight_preserves_files(tmp_path, monkeypatch):
    monkeypatch.setenv("JWT_SECRET_KEY", "x" * 32)
    monkeypatch.setenv("AVATAR_PUBLIC_BASE_URL", "http://127.0.0.1:8000")
    monkeypatch.setenv("AVATAR_DIRECTORY", str(tmp_path))
    old = tmp_path / "existing.jpg"
    old.write_bytes(b"existing")
    runtime.check_api_env()
    assert list(tmp_path.iterdir()) == [old] and old.read_bytes() == b"existing"
    monkeypatch.setenv("JWT_SECRET_KEY", "")
    with pytest.raises(RuntimeError, match="JWT"):
        runtime.check_api_env()


def test_missing_avatar_directory(tmp_path, monkeypatch):
    monkeypatch.setenv("JWT_SECRET_KEY", "x" * 32)
    monkeypatch.setenv("AVATAR_PUBLIC_BASE_URL", "http://127.0.0.1:8000")
    folder = tmp_path / "missing"
    monkeypatch.setenv("AVATAR_DIRECTORY", str(folder))
    with pytest.raises(RuntimeError, match="頭像目錄不存在"):
        runtime.check_api_env()
    assert not folder.exists()


def test_ci_synthetic_guard_and_test_image(monkeypatch):
    monkeypatch.delenv("CI", raising=False)
    with pytest.raises(RuntimeError, match="禁止"):
        smoke.write_synthetic("http://127.0.0.1:15173")
    with Image.open(io.BytesIO(smoke.synthetic_png())) as img:
        img.load()
        assert img.size == (2, 2)


def test_api_receives_feature_switch_env():
    """.env values for LLM / web recipes must reach the container (they were silently dropped before)."""
    env = overlay()["api"]["environment"]
    for name in ("GEMINI_LLM_ENABLED", "OLLAMA_BASE_URL", "OLLAMA_MODEL", "MEALDB_ENABLED",
                 "WEB_RECIPES_ENABLED", "TAVILY_API_KEY", "M2_DAILY_USER_LIMIT", "M2_DAILY_GLOBAL_LIMIT"):
        assert name in env, name
    # Defaults stay off so an unconfigured .env keeps the previous behaviour.
    assert env["GEMINI_LLM_ENABLED"].endswith(":-0}") and env["WEB_RECIPES_ENABLED"].endswith(":-0}")
    assert env["MEALDB_ENABLED"].endswith(":-0}")
