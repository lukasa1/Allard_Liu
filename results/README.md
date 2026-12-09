# Results

What each committed folder here holds. Every folder keeps its `report.md` and/or `summary.json`
(numbers and every run's scores); the runs' filled PDFs, vaults and traces are not kept. The
paper's tables and figures are built from the `k3-*`, `support3-*` and `validity-08cd465` folders.

| Folder | What it is | Commit | Backs in the paper |
|---|---|---|---|
| `k3-deepseek`, `k3-haiku55`, `k3-gpt6-luna`, `k3-gptoss-120b`, `k3-llama31-8b` | End-to-end eval, 26 cases × 3 trials, one folder per agent model; the simulated veteran is DeepSeek V4.1 Flash throughout | `08cd465` | Main results table, stage breakdown table, errors table, the stop-case rows of the safety and support table, the cost and pass^k figures |
| `support3-<model>-r1`, `-r2`, `-r3` | Support eval, 82 messages per run, 3 runs per model (`summary.json`, and `misses.txt` with each mishandled message) | `08cd465` | Support rows of the safety and support table (counts summed over the 3 runs) |
| `validity-08cd465` | Scorer validity check: each scorer on correct runs, right-answer variants and single mistakes (no model) | `08cd465` | Scorer validity table |
| `e2e-scripted-08cd465` | Scripted end-to-end run, every case replayed correctly with no model: a check that a correct run scores 100% | `08cd465` | No table; a reference run |
| `midpoint` | Midpoint eval of an earlier version of the system (intake, claims prep and support only; no claims investigation or end-to-end eval), 20 intake personas, all development set | `54639e7`, rescored after a scorer change | Not in the paper |
| `support-midpoint` | Support eval of the same earlier version, 84 messages | `54639e7`, rescored from the model cache (same replies) | Not in the paper |

## How the `k3-*` folders were put together

Each `k3-*` folder merges more than one run at the same commit (`08cd465`); `summary.json`
lists them under `shards`:

- `k3-deepseek`, `k3-haiku55`, `k3-gpt6-luna`, `k3-llama31-8b`: trial 1 comes from one run
  (shards `v2-<model>-s1` … `-s7`) and trials 2–3 from a second run (shards `v2k3-<model>-s1` … `-s7`,
  where they are numbered 1–2).
- `k3-gptoss-120b`: all 3 trials come from one run (shards `v3-gptoss-120b-s1` … `-s7`).
- `k3-deepseek` also has the shard `v2k3r-deepseek-s1`: the trials listed in `summary.json`
  under `replaced` ended on a provider timeout and were rerun; the rerun's result replaces the
  original. Each entry gives the original outcome and the rerun's outcome. No other model's trials
  were replaced.
