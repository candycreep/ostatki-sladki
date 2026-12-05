"""Rule check of the traceability matrix (docs/testing/strategy.md), run by CI.

1. Every Must requirement names a check. Planned acceptance is identified explicitly.
   A Must requirement without code may only be «Записано» or «Спроектировано».
2. Every file and every test the matrix names exists. Found in lab 5: the matrix
   pointed to tests deleted in lab 4B, and the requirements looked checked.

    uv run python scripts/check_traceability.py
"""

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MATRIX = ROOT / "docs" / "traceability.md"
NOT_BUILT = ("Записано", "Спроектировано")
EMPTY = {"", "—", "-"}


def _rows() -> list[list[str]]:
    rows = []
    for line in MATRIX.read_text(encoding="utf-8").splitlines():
        cells = [c.strip() for c in line.split("|")[1:-1]]
        if len(cells) == 8 and re.fullmatch(r"`(FR|NFR)-\d+`", cells[0]):
            rows.append(cells)
    return rows


def _file_exists(name: str) -> bool:
    return any((base / name).exists() for base in (ROOT, ROOT / "src" / "ostatki"))


def _test_names() -> set[str]:
    names: set[str] = set()
    for path in (ROOT / "tests").rglob("test_*.py"):
        names.update(re.findall(r"def (test_\w+)", path.read_text(encoding="utf-8")))
    return names


def main() -> int:
    problems: list[str] = []
    tests = _test_names()
    for req, _title, priority, _source, _decision, code, check, state in _rows():
        if priority == "Must":
            if check in EMPTY:
                problems.append(f"{req}: Must, has no check")
            if code in EMPTY and not state.startswith(NOT_BUILT):
                problems.append(f"{req}: Must, no code, but the state is «{state}»")
        for token in re.findall(r"`([^`]+)`", code + " " + check):
            if re.fullmatch(r"[\w./*-]+\.(py|sql|js)", token) and "*" not in token:
                if not _file_exists(token):
                    problems.append(f"{req}: no file {token}")
            elif re.fullmatch(r"test_\w+", token) and token not in tests:
                problems.append(f"{req}: no test {token}")
    for problem in problems:
        print(problem)
    not_built = [r[0] for r in _rows() if r[2] == "Must" and r[5] in EMPTY]
    print(f"Must not built yet (backlog, not a gap of checks): {', '.join(not_built) or 'none'}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
