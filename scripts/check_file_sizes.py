"""Enforce module size limits to prevent monolithic files from creeping back in.

Uses only the standard library so it can run before dependency installation.
Vendored FlowKit sources under src/agentflow/_vendor/ are excluded.
"""

import sys
from pathlib import Path

SRC_LIMIT = 500
TEST_LIMIT = 600
SCRIPT_LIMIT = 400


def _line_count(path: Path) -> int:
    return len(path.read_text(encoding="utf-8").splitlines())


def check_file_sizes(
    root: Path = Path("."),
    src_limit: int = SRC_LIMIT,
    test_limit: int = TEST_LIMIT,
    script_limit: int = SCRIPT_LIMIT,
) -> tuple[int, list[str]]:
    """Return (checked_file_count, violation_messages)."""
    groups = [
        (root / "src" / "agentflow", src_limit, True),
        (root / "tests", test_limit, False),
        (root / "scripts", script_limit, False),
    ]
    checked = 0
    violations: list[str] = []
    for base, limit, skip_vendor in groups:
        if not base.is_dir():
            continue
        for path in sorted(base.rglob("*.py")):
            rel = path.relative_to(root).as_posix()
            if skip_vendor and "/_vendor/" in f"/{rel}":
                continue
            if "__pycache__" in path.parts:
                continue
            checked += 1
            lines = _line_count(path)
            if lines > limit:
                violations.append(f"{rel}: {lines} lines (limit {limit})")
    return checked, violations


def main() -> int:
    checked, violations = check_file_sizes()
    for item in violations:
        print(f"File size limit exceeded: {item}", file=sys.stderr)
    print(
        f"Checked {checked} Python files; {len(violations)} failures "
        f"(limits: src<={SRC_LIMIT}, tests<={TEST_LIMIT}, scripts<={SCRIPT_LIMIT})."
    )
    return 1 if violations else 0


if __name__ == "__main__":
    sys.exit(main())
