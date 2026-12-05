"""Compare a run's events.csv with hand-labelled ground truth.

    python -m anpr.tools.evaluate GROUND_TRUTH.csv [--events EVENTS.csv]

Without --events the newest run under data/output/ is scored. Both files need a
`plate` column. Plates are compared as upper-case letters and digits.
"""

import argparse
import csv
import re
import sys
from dataclasses import dataclass
from pathlib import Path

from anpr.config import REPO_ROOT


def latest_events(output_dir: Path = REPO_ROOT / "data" / "output") -> Path:
    runs = sorted(output_dir.glob("*/events.csv"), key=lambda p: p.stat().st_mtime)
    if not runs:
        raise FileNotFoundError(f"no runs found under {output_dir}; run `make run` first")
    return runs[-1]


def normalise(plate: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", plate.upper())


def edit_distance(a: str, b: str) -> int:
    previous = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        current = [i]
        for j, cb in enumerate(b, 1):
            current.append(min(previous[j] + 1, current[-1] + 1, previous[j - 1] + (ca != cb)))
        previous = current
    return previous[-1]


@dataclass
class Score:
    expected: int
    reported: int
    exact: int
    char_accuracy: float
    extra: int  # reported plates that matched nothing exactly


def score(predicted: list[str], truth: list[str]) -> Score:
    predicted = [normalise(p) for p in predicted]
    truth = [normalise(t) for t in truth]
    remaining = list(predicted)
    exact = 0
    for t in truth:
        if t in remaining:
            remaining.remove(t)
            exact += 1
    # Character accuracy: each expected plate against its closest reading.
    errors = sum(min((edit_distance(p, t) for p in predicted), default=len(t)) for t in truth)
    total = sum(len(t) for t in truth)
    accuracy = max(0.0, 1 - errors / total) if total else 0.0
    return Score(len(truth), len(predicted), exact, accuracy, len(remaining))


def _plates(path: str) -> list[str]:
    with open(path, newline="") as f:
        return [row["plate"] for row in csv.DictReader(f)]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("truth", help="hand-labelled csv")
    parser.add_argument("--events", help="events.csv (default: newest run)")
    args = parser.parse_args(argv)
    events = args.events or latest_events()
    print(f"scoring         : {events}")
    s = score(_plates(events), _plates(args.truth))
    print(f"expected plates : {s.expected}")
    print(f"reported plates : {s.reported}")
    print(f"exact matches   : {s.exact}/{s.expected}")
    print(f"char accuracy   : {s.char_accuracy:.1%}")
    print(f"wrong or extra  : {s.extra}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
