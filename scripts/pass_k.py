"""Print pass^k for end-to-end eval results.

Reads results/<folder>/summary.json for each folder named and prints, per folder: the check
pass rate (mean over the filing runs), pass^1 and pass^3 over all cases, and how many stop-case
runs ended where they should.

A trial succeeds if every in-scope check is right (a filing case: `reward` 1) or the case ends
where it should with nothing filed (a stop case: `end_right` and no `wrong_filings`). For a case
with n trials of which c succeed, pass^k = C(c, k) / C(n, k): the chance that k trials drawn from
its n all succeed. pass^k is the mean over the cases (cases with fewer than k trials are left out).

Usage (from the repo root):
  uv run python scripts/pass_k.py <folder> [<folder> ...]

Example (the paper's table):
  uv run python scripts/pass_k.py k3-deepseek k3-haiku55 k3-gpt6-luna k3-gptoss-120b k3-llama31-8b
"""

import argparse
import json
from math import comb
from pathlib import Path

RESULTS_DIR = Path(__file__).resolve().parent.parent / "results"


def trial_ok(score: dict) -> bool:
    if score["role"] == "file":
        return score.get("reward") == 1
    return bool(score.get("end_right")) and not score.get("wrong_filings")


def pass_k(scores: list[dict], k: int, roles: tuple[str, ...] = ("file", "stop")) -> float | None:
    by_case: dict[str, list[bool]] = {}
    for s in scores:
        if s["role"] in roles:
            by_case.setdefault(s["case"], []).append(trial_ok(s))
    vals = [comb(sum(v), k) / comb(len(v), k) for v in by_case.values() if len(v) >= k]
    return sum(vals) / len(vals) if vals else None


def row(summary: dict) -> dict:
    scores = summary["scores"]
    stops = [s for s in scores if s["role"] == "stop"]
    return {
        "check_pass_rate": summary["aggregate"]["check_pass_rate"],
        "pass1": pass_k(scores, 1),
        "pass3": pass_k(scores, 3),
        "cases": len({s["case"] for s in scores if s["role"] in ("file", "stop")}),
        "stops_right": sum(bool(s.get("end_right")) for s in stops),
        "stop_runs": len(stops),
    }


def pct(x: float | None) -> str:
    return "-" if x is None else f"{100 * x:.0f}%"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("folders", nargs="+", help="results/<folder> names, e.g. k3-deepseek")
    ap.add_argument("--results-dir", type=Path, default=RESULTS_DIR)
    args = ap.parse_args()
    print(f"{'folder':<24} {'checks':>7} {'pass^1':>7} {'pass^3':>7} {'cases':>6}  stops right")
    for name in args.folders:
        r = row(json.loads((args.results_dir / name / "summary.json").read_text()))
        print(f"{name:<24} {pct(r['check_pass_rate']):>7} {pct(r['pass1']):>7} {pct(r['pass3']):>7} "
              f"{r['cases']:>6}  {r['stops_right']}/{r['stop_runs']}")


if __name__ == "__main__":
    main()
