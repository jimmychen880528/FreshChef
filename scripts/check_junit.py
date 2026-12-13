"""CI 完整驗收專用：拒絕零測試、fail/error 或 skip，避免綠燈掩蓋未執行 PG 測試。"""
import argparse
from pathlib import Path
from xml.etree import ElementTree


def check(path: Path) -> tuple[int, int, int, int, int]:
    root = ElementTree.parse(path).getroot()
    cases = list(root.iter("testcase"))
    return (
        len(cases),
        sum(c.find("failure") is not None for c in cases),
        sum(c.find("error") is not None for c in cases),
        sum(c.find("skipped") is not None for c in cases),
        sum(c.attrib.get("classname", "").split(".")[-1].startswith("test_pg_")
            and not any(c.find(tag) is not None for tag in ("failure", "error", "skipped"))
            for c in cases),
    )


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("report", type=Path)
    p.add_argument("--require-pg", type=int, default=0, help="要求至少指定數量的 PG 成功測試")
    args = p.parse_args()
    try:
        total, failures, errors, skipped, pg_passed = check(args.report)
    except (OSError, ElementTree.ParseError):
        print("FAIL JUnit 報告缺少或損毀")
        return 1
    print(f"JUnit total={total} failures={failures} errors={errors} skipped={skipped} pg_passed={pg_passed}")
    return int(not total or failures > 0 or errors > 0 or skipped > 0 or pg_passed < args.require_pg)


if __name__ == "__main__":
    raise SystemExit(main())
