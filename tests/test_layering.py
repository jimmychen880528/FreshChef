"""Architecture rules for the bounded-context layout: kernel and integrations stay at the bottom, domain layers
stay pure, and a context reaches another only through its api module."""
import ast
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1] / "backend"


def test_kernel_depends_on_nothing_outside_kernel():
    """kernel is the bottom layer: no feature module, no ORM models, no parent-package imports."""
    kernel = BACKEND / "kernel"
    local = {f.stem for f in kernel.glob("*.py")}
    for file in kernel.glob("*.py"):
        for node in ast.walk(ast.parse(file.read_text(encoding="utf-8"))):
            if isinstance(node, ast.ImportFrom) and node.level:
                assert node.level == 1, f"kernel/{file.name} imports from outside kernel: {'.' * node.level}{node.module}"
                assert (node.module or "").split(".")[0] in local | {""}, f"kernel/{file.name} imports {node.module}"


def test_backend_root_has_only_the_composition_modules():
    """Every feature lives in a bounded-context package; the root keeps the app factory and the model registry."""
    stray = sorted(f.name for f in BACKEND.glob("*.py") if f.name not in {"__init__.py", "main.py", "models.py"})
    assert stray == [], f"modules left at backend/ root: {stray}"


def test_integrations_depend_only_on_kernel_and_themselves():
    """integrations are adapters for contexts to call; they must never import a business context."""
    root = BACKEND / "integrations"
    for file in root.rglob("*.py"):
        package_depth = len(file.relative_to(BACKEND).parts) - 1  # folders between backend/ and the file
        for node in ast.walk(ast.parse(file.read_text(encoding="utf-8"))):
            if isinstance(node, ast.ImportFrom) and node.level > package_depth:
                top = (node.module or "").split(".")[0]
                assert node.level == package_depth + 1 and top in {"kernel", "integrations"}, (
                    f"{file.relative_to(BACKEND).as_posix()} imports {'.' * node.level}{node.module}")


FORBIDDEN_IN_DOMAIN = {"fastapi", "sqlalchemy", "pydantic", "starlette", "httpx", "psycopg"}


def test_domain_layers_are_pure():
    """A context's domain/ may use the standard library, kernel, its own domain and food_knowledge.api."""
    for file in BACKEND.glob("*/domain/*.py"):
        context = file.relative_to(BACKEND).parts[0]
        for node in ast.walk(ast.parse(file.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Import):
                names = [a.name.split(".")[0] for a in node.names]
            elif isinstance(node, ast.ImportFrom) and not node.level:
                names = [(node.module or "").split(".")[0]]
            elif isinstance(node, ast.ImportFrom):
                # level 1 = this domain package; level 3 = backend; anything else crosses a layer
                top = (node.module or "").split(".")[0]
                # level 3 = backend: kernel, and the upstream vocabulary food_knowledge.api (a conformist
                # relationship every domain may rely on; see the DDD plan, section 2.3)
                allowed = node.level == 1 or (node.level == 3 and (top == "kernel" or node.module == "food_knowledge.api"))
                assert allowed, f"{context}/domain/{file.name} imports {'.' * node.level}{node.module}"
                continue
            else:
                continue
            assert not FORBIDDEN_IN_DOMAIN & set(names), f"{context}/domain/{file.name} imports {names}"


NOT_CONTEXTS = {"kernel", "integrations", "m2", "data", "__pycache__"}


def contexts():
    return {d.name for d in BACKEND.iterdir() if d.is_dir() and (d / "__init__.py").exists() and d.name not in NOT_CONTEXTS}


def cross_context_imports():
    """(file, line, target) for every import of another context that does not go through its api module."""
    known = contexts()
    found = []
    for file in sorted(BACKEND.rglob("*.py")):
        parts = file.relative_to(BACKEND).parts
        if parts[0] not in known:
            continue
        own = parts[0]
        package = list(parts[:-1])
        for node in ast.walk(ast.parse(file.read_text(encoding="utf-8"))):
            if not (isinstance(node, ast.ImportFrom) and node.level):
                continue
            base = package[: len(package) - (node.level - 1)]
            target = base + (node.module.split(".") if node.module else [])
            if not target or target[0] not in known or target[0] == own:
                continue
            if len(target) == 1:                       # "from ..other import api"
                imported = {a.name for a in node.names}
                ok = imported == {"api"}
            else:
                ok = target[1] == "api" and len(target) == 2
            if not ok:
                found.append(f"{file.relative_to(BACKEND).as_posix()}:{node.lineno} -> {'.'.join(target)}")
    return found


def test_contexts_talk_only_through_api_modules():
    """Another context's domain, infrastructure, models or router are private to that context."""
    assert cross_context_imports() == []


def test_the_cross_context_rule_catches_violations():
    bad = BACKEND / "identity" / "_probe_violation.py"
    bad.write_text("from ..household.models import FamilySettings" + chr(10), encoding="utf-8")
    try:
        assert any("_probe_violation" in line for line in cross_context_imports())
    finally:
        bad.unlink()


def context_dependencies():
    """{context: {contexts it imports}} from every relative import inside the context packages."""
    known = contexts()
    graph = {name: set() for name in known}
    for file in BACKEND.rglob("*.py"):
        parts = file.relative_to(BACKEND).parts
        if parts[0] not in known:
            continue
        package = list(parts[:-1])
        for node in ast.walk(ast.parse(file.read_text(encoding="utf-8"))):
            if isinstance(node, ast.ImportFrom) and node.level:
                base = package[: len(package) - (node.level - 1)]
                target = base + (node.module.split(".") if node.module else [])
                if target and target[0] in known and target[0] != parts[0]:
                    graph[parts[0]].add(target[0])
    return graph


def find_cycle(graph):
    state, path = {}, []

    def visit(node):
        state[node] = 1
        path.append(node)
        for nxt in sorted(graph[node]):
            if state.get(nxt) == 1:
                return path[path.index(nxt):] + [nxt]
            if nxt not in state:
                found = visit(nxt)
                if found:
                    return found
        state[node] = 2
        path.pop()
        return None

    for name in sorted(graph):
        if name not in state:
            found = visit(name)
            if found:
                return found
    return None


def test_contexts_do_not_depend_on_each_other_in_a_cycle():
    """A cycle means two contexts cannot change independently; break it with an event or a callback."""
    assert find_cycle(context_dependencies()) is None, find_cycle(context_dependencies())


def test_cycle_detector_finds_a_cycle():
    assert find_cycle({"a": {"b"}, "b": {"c"}, "c": {"a"}}) == ["a", "b", "c", "a"]
    assert find_cycle({"a": {"b"}, "b": set(), "c": {"b"}}) is None


def test_import_linter_contracts_hold():
    """The same architecture rules, enforced by import-linter (.importlinter) as a second, independent tool."""
    import shutil
    import subprocess
    import sys
    import pytest
    exe = shutil.which("lint-imports", path=str(Path(sys.executable).parent))
    if exe is None:
        pytest.skip("import-linter is not installed")
    result = subprocess.run([exe], cwd=BACKEND.parent, capture_output=True, text=True, encoding="utf-8")
    assert result.returncode == 0, result.stdout[-2500:] + result.stderr[-500:]
