"""Build docs/features/appendix-a-traceability-matrix.md from the requirement blocks of the SRS.

Usage:
    python scripts/build_srs_matrix.py          # rewrite the appendix
    python scripts/build_srs_matrix.py --check  # exit 1 if the appendix is out of date
"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FEATURES = ROOT / "docs" / "features"
OUTPUT = FEATURES / "appendix-a-traceability-matrix.md"
HEADING = re.compile(r"^#### (FR-[A-Z0-9]+-\d+)\s+(.*)$")
CELL_SPLIT = re.compile(r"(?<!\\)\|")   # a pipe that is not escaped as \|
KEYS = ("優先級", "狀態", "PRD", "介面", "實作", "驗證")


def requirements(path):
    """Yield (id, title, attributes) for each requirement block in one system-feature file."""
    lines = path.read_text(encoding="utf-8").splitlines()
    for i, line in enumerate(lines):
        match = HEADING.match(line)
        if not match:
            continue
        attrs = {}
        for row in lines[i + 1:i + 14]:
            if row.startswith("#"):
                break
            cells = [c.strip() for c in CELL_SPLIT.split(row.strip().strip("|"))]
            if len(cells) == 2 and cells[0] in KEYS:
                attrs[cells[0]] = cells[1]
        yield match.group(1), match.group(2).strip(), attrs


def section_title(path):
    first = path.read_text(encoding="utf-8").splitlines()[0]
    return first.lstrip("# ").strip()


def render():
    files = sorted((FEATURES / "04-system-features").glob("*.md"))
    out = ["# 附錄 A　需求追溯矩陣", "",
           "> 本檔由 `scripts/build_srs_matrix.py` 從第 4 章各節的需求區塊產生，請勿手改；修改需求後重新執行該腳本。",
           "> 追溯方向：需求 → 介面（API）→ 實作 → 驗證。使用者故事與需求的對應見 [PRD 附錄 B](../product/PRD.md)。", ""]
    totals = {}
    for path in files:
        rows = list(requirements(path))
        if not rows:
            continue
        out += [f"## {section_title(path)}", "",
                f"來源：[{path.name}](04-system-features/{path.name})", "",
                "| 需求 | 標題 | 優先級 | 狀態 | 介面 | 實作 | 驗證 |", "|---|---|---|---|---|---|---|"]
        for ident, title, a in rows:
            status = a.get("狀態", "")
            keyword = next((k for k in ("完成", "部分", "未做") if status.startswith(k)), status)
            totals[keyword] = totals.get(keyword, 0) + 1
            out.append("| " + " | ".join([ident, title, a.get("優先級", ""), status, a.get("介面", ""),
                                          a.get("實作", ""), a.get("驗證", "")]).replace("\n", " ") + " |")
        out.append("")
    count = sum(totals.values())
    summary = "、".join(f"{k} {v}" for k, v in sorted(totals.items()))
    out[4:4] = [f"共 {count} 項功能需求：{summary}。", ""]
    return "\n".join(out).rstrip("\n") + "\n"


def main():
    text = render()
    if "--check" in sys.argv:
        current = OUTPUT.read_text(encoding="utf-8") if OUTPUT.exists() else ""
        if current != text:
            print("appendix-a-traceability-matrix.md 已過期；請執行 python scripts/build_srs_matrix.py")
            return 1
        print("PASS 追溯矩陣為最新")
        return 0
    OUTPUT.write_text(text, encoding="utf-8", newline="\n")
    print("wrote", OUTPUT.relative_to(ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
