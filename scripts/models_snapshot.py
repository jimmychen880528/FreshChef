"""Dump the ORM schema (tables, columns, constraints, indexes) to JSON.

The ORM split across bounded contexts must not change the database schema.
tests/test_models_equivalence.py compares Base.metadata with the committed
tests/fixtures/models_snapshot.json. Regenerate it only for an intentional schema change
(which also needs an Alembic migration):

    uv run python scripts/models_snapshot.py --write
"""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SNAPSHOT = ROOT / "tests/fixtures/models_snapshot.json"


def build():
    sys.path.insert(0, str(ROOT))
    from backend.models import Base  # importing backend.models registers every table
    from sqlalchemy.dialects import postgresql

    tables = {}
    for name, table in sorted(Base.metadata.tables.items()):
        columns = {c.name: {
            "type": c.type.compile(dialect=postgresql.dialect()),
            "nullable": c.nullable,
            "primary_key": c.primary_key,
            "server_default": str(c.server_default.arg) if c.server_default is not None and hasattr(c.server_default, "arg") else None,
            "identity": c.identity is not None,
        } for c in table.columns}
        tables[name] = {
            "columns": dict(sorted(columns.items())),
            "primary_key": [c.name for c in table.primary_key.columns],
            "foreign_keys": sorted(
                [",".join(e.parent.name for e in con.elements), ",".join(e.target_fullname for e in con.elements), str(con.ondelete)]
                for con in table.foreign_key_constraints),
            "unique": sorted(sorted(c.name for c in con.columns) for con in table.constraints
                             if con.__class__.__name__ == "UniqueConstraint"),
            "checks": sorted(str(con.sqltext) for con in table.constraints if con.__class__.__name__ == "CheckConstraint"),
            "indexes": sorted([i.name, [c.name for c in i.columns], bool(i.unique)] for i in table.indexes),
        }
    return {"table_count": len(tables), "tables": tables}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    text = json.dumps(build(), indent=1, ensure_ascii=False, sort_keys=True) + "\n"
    if args.write:
        SNAPSHOT.write_text(text, encoding="utf-8", newline="\n")
        print(f"wrote {SNAPSHOT.relative_to(ROOT)}")
    else:
        print(text)


if __name__ == "__main__":
    main()
