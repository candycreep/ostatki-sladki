"""Coverage.py's --fail-under includes statements. Check the branch fraction separately."""

import json
import sys
from pathlib import Path

if __name__ == "__main__":
    totals = json.loads(Path(sys.argv[1]).read_text())["totals"]
    covered, possible = totals["covered_branches"], totals["num_branches"]
    print(f"Covered branches: {covered}/{possible}; required: 70%")
    sys.exit(0 if possible > 0 and 100 * covered >= 70 * possible else 1)
