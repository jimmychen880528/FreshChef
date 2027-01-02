"""The SRS under docs/features must stay consistent with the PRD requirement tables and have no dead links."""
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FEATURES = ROOT / "docs" / "features"
PRD = ROOT / "docs" / "product" / "PRD.md"
FR_ROW = re.compile(r"^\| (FR-[A-Z0-9]+-\d+) \| (P\d)[^|]*\| .*?\| ([^|]*)\| ", re.M)
HEADING = re.compile(r"^#### (FR-[A-Z0-9]+-\d+)\b", re.M)
CELL_SPLIT = re.compile(r"(?<!\\)\|")   # a pipe that is not escaped as \|
LINK = re.compile(r"(?<!\!)\[[^\]]*\]\(([^)\s]+)\)")


def prd_requirements():
    """{id: priority} from the FR tables of PRD section 6."""
    text = PRD.read_text(encoding="utf-8")
    section = text[text.index("## 6. 功能需求"):text.index("## 7. 非功能需求")]
    return {m.group(1): m.group(2) for m in re.finditer(r"^\| (FR-[A-Z0-9]+-\d+) \| (P\d)", section, re.M)}


def srs_blocks():
    """{id: (file, attributes)} for every requirement heading in chapter 4."""
    blocks = {}
    for path in sorted((FEATURES / "04-system-features").glob("*.md")):
        lines = path.read_text(encoding="utf-8").splitlines()
        for i, line in enumerate(lines):
            match = re.match(r"^#### (FR-[A-Z0-9]+-\d+)\b", line)
            if match:
                attrs = {}
                for row in lines[i + 1:i + 14]:
                    cells = [c.strip() for c in CELL_SPLIT.split(row.strip().strip("|"))]
                    if len(cells) == 2:
                        attrs[cells[0]] = cells[1]
                assert match.group(1) not in blocks, f"{match.group(1)} appears twice"
                blocks[match.group(1)] = (path, attrs)
    return blocks


def test_every_prd_requirement_is_specified_exactly_once():
    prd, srs = prd_requirements(), srs_blocks()
    assert prd, "no requirement rows found in the PRD"
    assert not set(prd) - set(srs), f"in the PRD but not the SRS: {sorted(set(prd) - set(srs))}"
    assert not set(srs) - set(prd), f"in the SRS but not the PRD: {sorted(set(srs) - set(prd))}"


def test_priority_matches_the_prd():
    prd = prd_requirements()
    wrong = {i: (a.get("優先級"), prd[i]) for i, (_, a) in srs_blocks().items() if i in prd and not a.get("優先級", "").startswith(prd[i])}
    assert not wrong, f"priority differs from the PRD (SRS, PRD): {wrong}"


def test_status_keyword_matches_the_prd():
    text = PRD.read_text(encoding="utf-8")
    section = text[text.index("## 6. 功能需求"):text.index("## 7. 非功能需求")]
    prd = {}
    for line in section.splitlines():
        cells = [c.strip() for c in CELL_SPLIT.split(line.strip().strip("|"))]
        if cells and re.match(r"^FR-[A-Z0-9]+-\d+$", cells[0]) and len(cells) >= 6:
            prd[cells[0]] = next((k for k in ("完成", "部分", "未做") if cells[5].startswith(k)), cells[5])
    wrong = {i: (a.get("狀態"), prd[i]) for i, (_, a) in srs_blocks().items()
             if i in prd and not a.get("狀態", "").startswith(prd[i])}
    assert not wrong, f"status differs from the PRD (SRS, PRD): {wrong}"


def test_every_requirement_block_has_the_required_attributes():
    missing = {i: [k for k in ("優先級", "狀態", "PRD", "介面", "實作", "驗證") if k not in a]
               for i, (_, a) in srs_blocks().items()}
    assert not {i: m for i, m in missing.items() if m}, f"attribute rows missing: { {i: m for i, m in missing.items() if m} }"


def test_nfr_ids_match_the_prd():
    prd = PRD.read_text(encoding="utf-8")
    section = prd[prd.index("## 7. 非功能需求"):prd.index("## 8. 成功指標")]
    expected = set(re.findall(r"^\| (NFR-[A-Z]+-\d+) \|", section, re.M))
    actual = set(re.findall(r"^\| (NFR-[A-Z]+-\d+) \|", (FEATURES / "05-nonfunctional-requirements.md").read_text(encoding="utf-8"), re.M))
    assert expected == actual


def test_relative_links_resolve():
    broken = []
    for path in FEATURES.rglob("*.md"):
        if "archive" in path.relative_to(FEATURES).parts:
            continue
        for target in LINK.findall(path.read_text(encoding="utf-8")):
            if re.match(r"^(https?:|mailto:|#)", target):
                continue
            file = (path.parent / target.split("#")[0]).resolve()
            if not file.exists():
                broken.append(f"{path.relative_to(ROOT).as_posix()} -> {target}")
    assert not broken, "dead links:\n" + "\n".join(broken)


def test_traceability_matrix_is_current():
    result = subprocess.run([sys.executable, str(ROOT / "scripts" / "build_srs_matrix.py"), "--check"],
                            capture_output=True, text=True, encoding="utf-8", cwd=ROOT)
    assert result.returncode == 0, result.stdout + result.stderr
