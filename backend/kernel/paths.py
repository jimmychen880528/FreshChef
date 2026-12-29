"""Single source for repository-relative paths; avoids parents[N] arithmetic per module."""
from pathlib import Path

REPO_ROOT=Path(__file__).resolve().parents[2]
BACKEND_DIR=REPO_ROOT/"backend"
DATA_DIR=BACKEND_DIR/"data"
