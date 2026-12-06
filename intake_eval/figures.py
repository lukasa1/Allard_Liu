"""The report's figures from eval results (results/<name>/summary.json).

    uv run --with matplotlib python -m intake_eval.figures <result dir> [<result dir> ...] [--out figures/]

One result directory per model: an `intake eval-e2e` run (the end-to-end eval) or an
`intake eval-investigation` run; its `--label` names it in the figures, else the model slug. Writes:

  cost-breakdown.pdf   the agents' mean cost per case, stacked by agent, one bar per model (the
                       simulated veteran is left out, as in accuracy-cost.pdf)
  accuracy-cost.pdf    accuracy against the mean cost per case, one point per model: the check
                       pass rate (end to end, with the standard deviation across runs as error
                       bars), or pass^1 (claims investigation alone)

Colors: the first three slots of a validated categorical palette (blue, orange, aqua), in a fixed
order by agent; each segment and point is labeled, since two slots sit below 3:1 contrast on white.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

SERIES = ["#257de0", "#f47230", "#00b894", "#f2a600", "#8e5cd9", "#d6457a", "#7a8a99"]  # fixed order, never cycled
TEXT, TEXT_2, GRID = "#191919", "#666666", "#e6e6e6"
AGENT_ORDER = ["intake", "claims_prep", "investigation", "orchestrator", "support"]


def load(dirs: list[Path]) -> list[dict]:
    out = []
    for d in dirs:
        s = json.loads((d / "summary.json").read_text())
        a = s.get("aggregate") or {}
        if not a:
            continue
        out.append({"label": s.get("label") or s.get("model") or d.name, "agg": a})
    return out


def _style(ax) -> None:
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(GRID)
    ax.tick_params(colors=TEXT_2, labelsize=8)
    ax.yaxis.grid(True, color=GRID, linewidth=0.6)
    ax.set_axisbelow(True)


def cost_breakdown(runs: list[dict], path: Path) -> None:
    import matplotlib.pyplot as plt

    agents = [a for a in AGENT_ORDER if a != "simulator" and any(r["agg"]["cost_by_agent_usd"].get(a) for r in runs)]
    agents += sorted({a for r in runs for a in r["agg"]["cost_by_agent_usd"]} - set(agents) - {"simulator"})
    fig, ax = plt.subplots(figsize=(3.4, 2.4))
    x = range(len(runs))
    bottom = [0.0] * len(runs)
    for i, agent in enumerate(agents):
        vals = [r["agg"]["cost_by_agent_usd"].get(agent, 0.0) for r in runs]
        ax.bar(x, vals, width=0.55, bottom=bottom, color=SERIES[i % len(SERIES)], label=agent,
               edgecolor="white", linewidth=1.0)  # a 2px-ish surface gap between segments
        bottom = [b + v for b, v in zip(bottom, vals)]
    for xi, total in zip(x, bottom):
        ax.text(xi, total, f"${total:.2f}", ha="center", va="bottom", fontsize=7, color=TEXT)
    ax.set_xticks(list(x), [r["label"] for r in runs], fontsize=8, color=TEXT)
    ax.set_ylabel("cost per case (USD)", fontsize=8, color=TEXT_2)
    ax.set_ylim(0, max(bottom + [0.01]) * 1.15)
    _style(ax)
    if len(agents) > 1:  # above the plot, so it never covers a bar
        ax.legend(frameon=False, fontsize=7, loc="lower center", bbox_to_anchor=(0.5, 1.0), ncol=len(agents),
                  labelcolor=TEXT, handlelength=1.0)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)


def accuracy_cost(runs: list[dict], path: Path) -> None:
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots(figsize=(3.4, 2.4))
    e2e = all("check_pass_rate" in r["agg"] for r in runs)
    xs = [(r["agg"].get("agent_cost_usd") if e2e else r["agg"]["cost_per_case_usd"]) or 0.0 for r in runs]
    ys = [100 * ((r["agg"].get("check_pass_rate") if e2e else r["agg"].get("pass_1", r["agg"].get("reward"))) or 0.0)
          for r in runs]  # mixed result kinds: pass^1 (an e2e run's "every check right" is its reward)
    if e2e:
        err = [100 * (r["agg"].get("check_pass_rate_sd") or 0.0) for r in runs]
        ax.errorbar(xs, ys, yerr=err, fmt="none", ecolor=TEXT_2, elinewidth=0.8, capsize=2, zorder=2)
    ax.scatter(xs, ys, s=36, color=SERIES[0], edgecolors="white", linewidths=1.2, zorder=3)
    for x, y, r in zip(xs, ys, runs):
        recall = r["agg"].get("condition_recall")
        note = f"{r['label']}" + (f"\nrecall {100 * recall:.0f}%" if recall is not None else "")
        ax.annotate(note, (x, y), xytext=(5, 4), textcoords="offset points", fontsize=7, color=TEXT)
    ax.set_xlabel("cost per case (USD)", fontsize=8, color=TEXT_2)
    ax.set_ylabel("check pass rate (%)" if e2e else "pass^1 (%)", fontsize=8, color=TEXT_2)
    ax.set_ylim(-5, 105)
    ax.set_xlim(0, max(xs + [0.01]) * 1.35)
    _style(ax)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("results", nargs="+", type=Path)
    p.add_argument("--out", type=Path, default=Path("figures"))
    args = p.parse_args(argv)
    runs = load(args.results)
    if not runs:
        raise SystemExit("no result with completed runs")
    args.out.mkdir(parents=True, exist_ok=True)
    cost_breakdown(runs, args.out / "cost-breakdown.pdf")
    accuracy_cost(runs, args.out / "accuracy-cost.pdf")
    print(f"wrote {args.out / 'cost-breakdown.pdf'} and {args.out / 'accuracy-cost.pdf'}")


if __name__ == "__main__":
    main()
