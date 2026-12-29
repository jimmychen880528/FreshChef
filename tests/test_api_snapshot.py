"""Guard for the structure refactor: routes, their order and the OpenAPI document must not drift."""
import json
from pathlib import Path

from scripts import api_snapshot

SNAPSHOT = json.loads(Path(api_snapshot.SNAPSHOT).read_text(encoding="utf-8"))


def test_route_table_and_order_unchanged():
    live = api_snapshot.build()["routes"]
    expected = SNAPSHOT["routes"]
    assert [r["path"] for r in live] == [r["path"] for r in expected], "route order or paths changed"
    assert live == expected


def test_openapi_document_unchanged():
    assert api_snapshot.build()["openapi_sha256"] == SNAPSHOT["openapi_sha256"], (
        "generated OpenAPI changed; if intentional run: uv run python scripts/api_snapshot.py --write")
