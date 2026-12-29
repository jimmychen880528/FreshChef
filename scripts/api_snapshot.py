"""Dump the HTTP surface (route order, methods, operation ids, OpenAPI hash) to JSON.

The structure refactor must not change any API path, operation id, route order or the generated
OpenAPI document. tests/test_api_snapshot.py compares the live app against the committed
tests/fixtures/api_snapshot.json; regenerate it only for an intentional API change:

    uv run python scripts/api_snapshot.py --write
"""
import argparse
import hashlib
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SNAPSHOT = ROOT / "tests/fixtures/api_snapshot.json"


def flatten(routes):
    """Expand include_router() wrappers (newer FastAPI keeps them lazy) into declaration order."""
    for route in routes:
        inner = getattr(route, "original_router", None)
        if inner is not None:
            yield from flatten(inner.routes)
        else:
            yield route


def build():
    sys.path.insert(0, str(ROOT))
    os.environ.setdefault("JWT_SECRET_KEY", "snapshot-only-key-0123456789abcdef0123456789abcdef")
    from backend.main import create_app
    app = create_app(m2_service=lambda *_a, **_k: None)
    routes = [{"path": r.path, "methods": sorted(getattr(r, "methods", None) or []),
               "name": getattr(r, "name", None), "operation_id": getattr(r, "operation_id", None)}
              for r in flatten(app.routes)]
    spec = json.dumps(app.openapi(), sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return {"routes": routes, "route_count": len(routes),
            "openapi_sha256": hashlib.sha256(spec.encode("utf-8")).hexdigest()}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--write", action="store_true", help="overwrite the committed snapshot")
    args = parser.parse_args()
    data = build()
    text = json.dumps(data, indent=1, ensure_ascii=False) + "\n"
    if args.write:
        SNAPSHOT.write_text(text, encoding="utf-8", newline="\n")
        print(f"wrote {SNAPSHOT.relative_to(ROOT)}: {data['route_count']} routes")
    else:
        print(text)


if __name__ == "__main__":
    main()
