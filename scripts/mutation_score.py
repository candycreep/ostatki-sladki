"""Mutation score of the last `mutmut run`, from its cache; fails below the threshold.

    uv run python scripts/mutation_score.py 70

Score = killed / (all - skipped). Timeouts and suspicious ones count as killed: the
suite noticed the change. Equivalent mutants that are not skipped by mutmut_config.py
count as survivors here — the gate is stricter than docs/testing/metrics.md, where
they are subtracted by hand after a review.
"""

import sqlite3
import sys
from collections import Counter

KILLED = {"ok_killed", "bad_timeout", "ok_suspicious"}


def main() -> int:
    threshold = float(sys.argv[1]) if len(sys.argv) > 1 else 70.0
    with sqlite3.connect(".mutmut-cache") as db:
        statuses = Counter(status for (status,) in db.execute("SELECT status FROM Mutant"))
    considered = sum(statuses.values()) - statuses["skipped"]
    if statuses["untested"] or considered == 0:
        print(f"the run is not finished: {dict(statuses)}")
        return 1
    killed = sum(statuses[s] for s in KILLED)
    score = 100 * killed / considered
    print(f"mutants: {dict(statuses)}")
    print(f"score: {killed}/{considered} = {score:.1f} % (threshold {threshold:.0f} %)")
    return 0 if score >= threshold else 1


if __name__ == "__main__":
    sys.exit(main())
