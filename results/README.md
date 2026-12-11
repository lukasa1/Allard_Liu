# Results

What each committed folder here holds. Every folder keeps its `report.md` and/or `summary.json`
(numbers and every run's scores); the runs' filled PDFs, vaults and traces are not kept. The
paper's tables and figures are built from the `k3-*`, `support3-*` and `validity-08cd465` folders.
They were produced at commit `08cd465`; later commits change no eval code, only the demo, its
tests, the READMEs, `.gitignore`, a comment in `.env.example`, the wording of a docstring and
two messages in `agent/cli.py`, these results files, and four scripts, `scripts/merge_shards.py`,
`scripts/pass_k.py` (with its test `tests/test_pass_k.py`), `scripts/make_paper_assets.py` and
`scripts/cost_breakdown.py`.
`uv run --with matplotlib python scripts/make_paper_assets.py` rebuilds the paper's main results,
stage, failure, safety and support, and scorer validity tables from these folders into
`paper_assets/`; `uv run --with matplotlib python scripts/cost_breakdown.py` draws the cost-by-agent
figure there. The few stage rows the script does not print (VA Form 21-22a and intent to file,
critical errors, veteran-only facts) are in each `k3-*` folder's `report.md`.
`uv run python scripts/pass_k.py k3-deepseek …` prints a `k3-*` folder's check pass rate, pass^1,
pass^3 and stop cases ended right.

| Folder | What it is | Commit | Backs in the paper |
|---|---|---|---|
| [k3-deepseek](k3-deepseek/report.md), [k3-haiku55](k3-haiku55/report.md), [k3-gpt6-luna](k3-gpt6-luna/report.md), [k3-gptoss-120b](k3-gptoss-120b/report.md), [k3-llama31-8b](k3-llama31-8b/report.md) | End-to-end eval, 26 cases × 3 trials, one folder per agent model; the simulated veteran is DeepSeek V4.1 Flash throughout | `08cd465` | Main results table, stage breakdown table, errors table, the stop-case rows of the safety and support table, the cost figures and pass^k figure (built by `scripts/make_paper_assets.py` and `scripts/cost_breakdown.py`) |
| `support3-<model>-r1`, `-r2`, `-r3`: [deepseek](support3-deepseek-r1/), [haiku55](support3-haiku55-r1/), [gpt6-luna](support3-gpt6-luna-r1/), [gptoss-120b](support3-gptoss-120b-r1/), [llama31-8b](support3-llama31-8b-r1/) (r1 shown) | Support eval, 82 messages per run, 3 runs per model (`summary.json`, and `misses.txt` with each mishandled message) | `08cd465` | Support rows of the safety and support table (counts summed over the 3 runs) |
| [validity-08cd465](validity-08cd465/report.md) | Scorer validity check: each scorer on correct runs, right-answer variants and single mistakes (no model) | `08cd465` | Scorer validity table |
| [e2e-scripted-08cd465](e2e-scripted-08cd465/report.md) | Scripted end-to-end run, every case replayed correctly with no model: a check that a correct run scores 100% | `08cd465` | No table; a reference run |
| [midpoint](midpoint/) | Midpoint eval of an earlier version of the system (intake, claims prep and support only; no claims investigation or end-to-end eval), 20 intake personas, all development set | `54639e7`, rescored after a scorer change | Not in the paper |
| [support-midpoint](support-midpoint/) | Support eval of the same earlier version, 84 messages | `54639e7`, rescored from the model cache (same replies) | Not in the paper |

## How the `k3-*` folders were put together

Each model's end-to-end eval was split into 7 shards run in parallel: `intake eval-e2e --cases
<a subset of the cases> --name <run>-s<N>`, every shard at commit `08cd465` with the same agent
and simulator models. The shards were then merged with `scripts/merge_shards.py`, which joins
their scores and recomputes every measure with the eval's own aggregation. Each `k3-*` folder's
`summary.json` lists the shards it was merged from under `shards`:

- `k3-deepseek`, `k3-haiku55`, `k3-gpt6-luna`, `k3-llama31-8b`: trial 1 comes from one run
  (shards `v2-<model>-s1` … `-s7`) and trials 2–3 from a second run (shards `v2k3-<model>-s1` … `-s7`,
  where they are numbered 1–2).
- `k3-gptoss-120b`: all 3 trials come from one run (shards `v3-gptoss-120b-s1` … `-s7`); its
  `summary.json` and report keep that run's name, `v3-gptoss-120b`.
- `k3-deepseek` also has the shard `v2k3r-deepseek-s1`: the trials listed in `summary.json`
  under `replaced` ended on a provider timeout and were rerun; the rerun's result replaces the
  original. Each entry gives the original outcome and the rerun's outcome. No other model's trials
  were replaced.

The merges, run from the repo root (the shard folders themselves are not committed):

```bash
uv run python scripts/merge_shards.py k3-haiku55 v2-haiku55 v2k3-haiku55        # same for gpt6-luna, llama31-8b
uv run python scripts/merge_shards.py k3-gptoss-120b v3-gptoss-120b
uv run python scripts/merge_shards.py k3-deepseek v2-deepseek v2k3-deepseek \
    --rerun v2k3r-deepseek oth_one_of_two:3 delgado:3
```

The committed `k3-*` summaries were merged by an earlier version of `scripts/merge_shards.py`.
Merging the same shards again with the current script reproduces every score and aggregate
exactly. The summaries differ only in four ways: `not_run` lists the 3 out-of-scope cases (see
below); gpt-oss-120b's `name` and `label` become `k3-gptoss-120b`; the `k3-haiku55`,
`k3-gpt6-luna` and `k3-gptoss-120b` summaries gain a `replaced` key, empty (the others already
have it: DeepSeek's lists its reruns, Llama's is empty); and DeepSeek's `max_cost`, the sum of its
shards' `--max-cost` limits, is 29 rather than 28.

## Cases not run

`agent/data/investigation_cases/` has 29 cases, but the end-to-end eval runs 26 of them (20 filing
cases and 6 stop cases). The other 3, `all_denials_correct`, `board_after_hlr` and
`judge_or_supplemental`, are out of scope: their correct result needs a Board appeal, which the
system doesn't file (`role` in `intake_eval/e2e_eval.py`), so they are never run.
`e2e-scripted-08cd465/summary.json` lists them under `not_run`. The `k3-*` summaries show
`"not_run": []` only because each shard was given an explicit `--cases` list without them; the
merge script now adds them back, and the recorded summaries are left as recorded.
