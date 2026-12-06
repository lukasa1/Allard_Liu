"""Tally claims investigation's errors across eval results, for the error analysis.

    uv run python -m intake_eval.investigation_errors <result dir> [<result dir> ...] [--csv out.csv]

Reads each results/<name>/summary.json (an `intake eval-investigation` run) and prints, per run
label, the count of each error kind (investigation_score.py) and the items it hit most, plus the
runs that failed before filing (a crash, the step limit, a stall). `--csv` writes one row per error
(label, case, trial, kind, item, detail) for a closer look.
"""

from __future__ import annotations

import argparse
import csv
import json
from collections import Counter
from pathlib import Path


def rows(dirs: list[Path]) -> tuple[list[dict], list[dict]]:
    errors, failures = [], []
    for d in dirs:
        summary = json.loads((d / "summary.json").read_text())
        label = summary.get("label") or summary.get("model") or d.name
        for s in summary["scores"]:
            if s.get("failure"):
                failures.append({"label": label, "case": s["case"], "trial": s.get("trial", 1), "failure": s["failure"]})
            for e in s.get("errors", []):
                errors.append({"label": label, "case": s["case"], "trial": s.get("trial", 1), **e})
    return errors, failures


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("results", nargs="+", type=Path)
    p.add_argument("--csv", type=Path, default=None)
    args = p.parse_args(argv)
    errors, failures = rows(args.results)
    for label in dict.fromkeys(e["label"] for e in errors + failures):
        mine = [e for e in errors if e["label"] == label]
        print(f"\n## {label}: {len(mine)} errors")
        for kind, n in Counter(e["kind"] for e in mine).most_common():
            items = Counter(e["item"] for e in mine if e["kind"] == kind).most_common(4)
            print(f"  {kind:<24} {n:>4}   " + ", ".join(f"{i} ({c})" for i, c in items))
        for f in (f for f in failures if f["label"] == label):
            print(f"  run failed: {f['case']} trial {f['trial']}: {f['failure']}")
    if args.csv:
        with args.csv.open("w", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=["label", "case", "trial", "kind", "item", "detail"])
            w.writeheader()
            w.writerows(errors)
        print(f"\nwrote {args.csv}")


if __name__ == "__main__":
    main()
