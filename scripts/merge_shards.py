"""Merge sharded end-to-end eval runs of one model into one summary and report.

The recorded k=3 runs were split into parallel shards with `intake eval-e2e --cases ... --name
<run>-s<N>`; this script joins them with the eval's own aggregation (`intake_eval.e2e_eval`).

Usage (from the repo root):
  uv run python scripts/merge_shards.py <out> <run> [<run> ...] [--rerun <run> <case>:<trial> ...]

Each <run> names the shard folders results/<run>-s*/. Runs are joined in order, and each later
run's trials are renumbered after the earlier ones: a one-trial run followed by a two-trial run
gives trials 1, 2, 3. `--rerun` replaces a merged trial with that rerun's run of the case (an
infrastructure rerun, e.g. a provider timeout); the replacement is listed under `replaced`.
All runs must be on the same commit, agent model and simulator model.

Writes results/<out>/summary.json and report.md (or under --out-dir). Cases whose correct
result needs a Board appeal (`role` out_of_scope) are never run; they are listed in `not_run`.

Examples (the recorded results):
  uv run python scripts/merge_shards.py k3-haiku55 v2-haiku55 v2k3-haiku55
  uv run python scripts/merge_shards.py k3-gptoss-120b v3-gptoss-120b
  uv run python scripts/merge_shards.py k3-deepseek v2-deepseek v2k3-deepseek \\
      --rerun v2k3r-deepseek oth_one_of_two:3 delgado:3
"""

import argparse
import json
from collections import Counter
from pathlib import Path

from agent.investigation.cases import load_cases
from intake_eval import e2e_eval
from intake_eval.evaluate import RESULTS_DIR


def load(tag: str) -> tuple[list[Path], list[dict]]:
    parts = sorted(RESULTS_DIR.glob(f"{tag}-s*/summary.json"))
    if not parts:
        raise SystemExit(f"no shard summaries for {tag} under {RESULTS_DIR}")
    return parts, [json.loads(p.read_text()) for p in parts]


def merge(out_tag: str, runs: list[str], rerun: list[str] | None = None) -> dict:
    loaded = [load(t) for t in runs]
    rerun_tag, replace = (
        (rerun[0], {c: int(t) for c, t in (a.split(":") for a in rerun[1:])})
        if rerun
        else (None, {})
    )
    p3, s3 = load(rerun_tag) if rerun_tag else ([], [])
    every = [x for _, ss in loaded for x in ss] + s3
    for key in ("model", "simulator_model"):
        vals = {x.get(key) for x in every}
        if len(vals) != 1:
            raise SystemExit(f"{key} differs across runs: {vals}")
    commits = sorted({x.get("settings", {}).get("commit") for x in every})
    if len(commits) != 1:
        raise SystemExit(f"commits differ: {commits}")

    scores, offset = [], 0
    for tag, (_, ss) in zip(runs, loaded):
        trials = {x.get("trials", 1) for x in ss}
        if len(trials) != 1:
            raise SystemExit(f"{tag}: shards differ in trials per case: {trials}")
        scores += [dict(s, trial=s.get("trial", 1) + offset) for x in ss for s in x["scores"]]
        offset += trials.pop()

    reruns = {s["case"]: s for x in s3 for s in x["scores"]}
    replaced = []
    for case, trial in replace.items():
        if case not in reruns:
            raise SystemExit(f"{rerun_tag} has no run of {case}")
        idx = [i for i, s in enumerate(scores) if s["case"] == case and s.get("trial", 1) == trial]
        if len(idx) != 1:
            raise SystemExit(f"expected one {case} trial {trial}, found {len(idx)}")
        old, new = scores[idx[0]], reruns[case]
        scores[idx[0]] = dict(
            new, trial=trial, rerun_of=f"{case} trial {trial} ({old.get('end')}, infrastructure)"
        )
        replaced.append(
            f"{case} t{trial}: {old.get('end')} {old.get('checks_passed')}/{old.get('checks_total')}"
            f" -> {new.get('end')} {new.get('checks_passed')}/{new.get('checks_total')}"
        )

    short = {c: n for c, n in Counter(s["case"] for s in scores).items() if n != offset}
    if short:
        print(f"WARNING: cases without {offset} trials: {short}")

    ran = {s["case"] for s in scores}
    out_of_scope = {ic.case_id for ic in load_cases() if e2e_eval.role(ic) == "out_of_scope"} - ran
    filing = [s for s in scores if s.get("role", "file") == "file"]
    splits = sorted({s.get("split", "heldout") for s in filing})
    first = every[0]
    return {
        "name": out_tag,
        "label": out_tag,
        "model": first.get("model"),
        "simulator_model": first.get("simulator_model"),
        "settings": first.get("settings"),
        "commits": commits,
        "shards": [p.parent.name for ps, _ in loaded for p in ps] + [p.parent.name for p in p3],
        "replaced": replaced,
        "trials": offset,
        "max_cost": sum(x.get("max_cost") or 0 for x in every),
        "stopped_at_cost": any(x.get("stopped_at_cost") for x in every),
        "aggregate": e2e_eval.aggregate(filing),
        "by_split": {
            sp: e2e_eval.aggregate([s for s in filing if s.get("split", "heldout") == sp])
            for sp in splits
        },
        "stop_cases": e2e_eval.stop_aggregate(scores),
        "not_run": sorted({c for x in every for c in x.get("not_run", [])} | out_of_scope),
        "scores": sorted(scores, key=lambda s: (s["case"], s.get("trial", 1))),
    }


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("out", help="name of the merged results folder")
    ap.add_argument("runs", nargs="+", help="run names; shards are results/<run>-s*/")
    ap.add_argument("--rerun", nargs="+", metavar="ARG", help="<run> <case>:<trial> ...")
    ap.add_argument(
        "--out-dir", type=Path, default=RESULTS_DIR, help="where to write <out>/ (default results/)"
    )
    args = ap.parse_args()
    merged = merge(args.out, args.runs, args.rerun)
    out = args.out_dir / args.out
    out.mkdir(parents=True, exist_ok=True)
    (out / "summary.json").write_text(json.dumps(merged, indent=2, default=str))
    (out / "report.md").write_text(e2e_eval.render_report(args.out, merged))
    a = merged["aggregate"]
    print(
        f"{args.out}: {len(merged['scores'])} runs ({a['runs']} filing) from {len(merged['shards'])} shards, "
        f"commit {merged['commits'][0]}; check pass rate {a.get('check_pass_rate')}, stop correct "
        f"{merged['stop_cases']['correct_end']}/{merged['stop_cases']['runs']}, not run {len(merged['not_run'])}"
    )
    for r in merged["replaced"]:
        print(f"replaced (infrastructure rerun): {r}")
    print(f"Report: {out / 'report.md'}")


if __name__ == "__main__":
    main()
