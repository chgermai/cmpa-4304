"""Check the procedure data file without starting the server.

Usage (from the repo root):
    python -m backend.validate [path]

Defaults to data/procedures.json. Prints "OK: <n> procedures" and exits 0, or
lists every problem and exits 1.
"""

import json
import sys
from pathlib import Path

from backend.models import ProcedureDataError, parse_procedures

DEFAULT_PATH = Path("data/procedures.json")


def load_procedures_file(path: Path):
    """Read and validate a procedures JSON file. Raises ProcedureDataError."""
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise ProcedureDataError(str(path), ["file not found"]) from None
    except json.JSONDecodeError as exc:
        raise ProcedureDataError(
            str(path), [f"not valid JSON: {exc.msg} (line {exc.lineno}, column {exc.colno})"]
        ) from None
    return parse_procedures(raw, source=str(path))


def main(argv: list[str]) -> int:
    path = Path(argv[1]) if len(argv) > 1 else DEFAULT_PATH
    try:
        procedures = load_procedures_file(path)
    except ProcedureDataError as exc:
        print(exc, file=sys.stderr)
        return 1
    print(f"OK: {len(procedures)} procedures")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
