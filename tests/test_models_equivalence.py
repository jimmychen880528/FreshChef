"""The ORM split across bounded contexts must leave the database schema unchanged."""
import json
from pathlib import Path

from scripts import models_snapshot

EXPECTED = json.loads(Path(models_snapshot.SNAPSHOT).read_text(encoding="utf-8"))


def test_same_tables():
    live = models_snapshot.build()
    assert sorted(live["tables"]) == sorted(EXPECTED["tables"])
    assert live["table_count"] == EXPECTED["table_count"]


def test_each_table_identical():
    live = models_snapshot.build()["tables"]
    for name, expected in EXPECTED["tables"].items():
        assert live[name] == expected, f"schema of {name} changed"


def test_importing_models_registers_every_table():
    """A context's models must be reachable from backend.models, or Alembic-less tooling misses tables."""
    from backend.models import Base
    assert len(Base.metadata.tables) == EXPECTED["table_count"]
