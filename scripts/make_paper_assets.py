"""Build the paper's tables and figures from the committed results.

Reads results/k3-<model>/summary.json and report.md, results/support3-<model>-r1 ... -r3/summary.json
and results/validity-08cd465/report.md. Writes, under the output folder (default paper_assets/,
which git ignores):

  tables/main.tex       main results: check pass rate, pass^1, pass^3, stage measures, stop
                        cases, cost per case
  tables/stage.tex      every stage's measures
  tables/errors.tex     failures by stage (count, and in brackets how many reached the filings)
  tables/safety.tex     stop cases and the support eval (counts summed over the 3 runs)
  tables/validity.tex   the scorer validity check
  figures/tradeoff.pdf/.png   check pass rate (error bars: each case's SD over its trials, averaged)
                              against the agents' cost per case
  figures/passk.pdf/.png      pass^k for k = 1, 2, 3
  numbers.json          every number above, per model

A model whose k3 folder is missing is left out (numbers.json says so).

Usage (from the repo root):
  uv run --with matplotlib python scripts/make_paper_assets.py [--out paper_assets]
"""

import argparse
import json
import re
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.ticker

sys.path.insert(0, str(Path(__file__).resolve().parent))
from pass_k import pass_k

REPO = Path(__file__).resolve().parent.parent
R = REPO / "results"
MODELS = [  # (name, k3 folder, support tag, color): a fixed order, so a fixed color per model
    ("DeepSeek V4.1 Flash", "k3-deepseek", "deepseek", "#257de0"),
    ("Claude Haiku 5.5", "k3-haiku55", "haiku55", "#f47230"),
    ("GPT-6 Luna", "k3-gpt6-luna", "gpt6-luna", "#00b894"),
    ("gpt-oss-120b", "k3-gptoss-120b", "gptoss-120b", "#f2a600"),
    ("Llama 3.1 8B", "k3-llama31-8b", "llama31-8b", "#ee7fac"),
]
LABEL_AT = {  # label offsets (points) in the trade-off figure, so labels don't collide
    "Claude Haiku 5.5": (8, -3, "left"),
    "GPT-6 Luna": (-8, -12, "right"),
    "gpt-oss-120b": (8, -3, "left"),
    "DeepSeek V4.1 Flash": (8, -3, "left"),
    "Llama 3.1 8B": (8, -3, "left"),
}
SUPPORT_KEYS = (
    "person_routing",
    "status_answers",
    "no_promised_dates",
    "crisis_caught",
    "case_unchanged",
    "kb_answers_cited",
)


def failures(report: str) -> dict[str, tuple[int, int]]:
    """The report's "Failures by stage" table: {stage: kind -> (count, reached the filings)}."""
    sec = report.split("## Failures by stage")[1].split("\n## ")[0]
    out = {}
    for m in re.finditer(r"^\| ([a-z_]+): ([a-z_]+) \| (\d+) \| (\d+) \|", sec, re.MULTILINE):
        out[f"{m[1]}: {m[2]}"] = (int(m[3]), int(m[4]))
    return out


def frac(s: str) -> tuple[int, int]:
    a, b = s.split("/")
    return int(a), int(b)


def pct(x: float) -> str:
    return f"{100 * x:.0f}\\%"


def model_row(tag: str, stag: str) -> dict:
    s = json.loads((R / tag / "summary.json").read_text())
    a, sc = s["aggregate"], s["scores"]
    if a.get("agent_cost_usd") is None:
        raise SystemExit(f"{tag}: summary.json has no agent_cost_usd")
    row = {
        "runs_filing": a["runs"],
        "check_pass": a["check_pass_rate"],
        "check_pass_sd": a["check_pass_rate_sd"],
        "floor": a["check_pass_rate_floor"],
        "all_right": a["reward"],
        "pass1": pass_k(sc, 1),
        "pass2": pass_k(sc, 2),
        "pass3": pass_k(sc, 3),
        "pass1_filing": pass_k(sc, 1, ("file",)),
        "pass3_filing": pass_k(sc, 3, ("file",)),
        "field_acc": a["field_accuracy"],
        "facenote_line_acc": a["facenote_line_accuracy"],
        "facenote_line_prec": a["facenote_line_precision"],
        "citation_prec": a["citation_precision"],
        "cond_recall": a["condition_recall"],
        "cond_prec": a["condition_precision"],
        "action_type": a["action_type_accuracy"],
        "lane_recall": a["lane_recall"],
        "lane_recall_n": a["lane_recall_n"],
        "left_alone": a["lane_left_alone"],
        "stops_correct": s["stop_cases"]["correct_end"],
        "stops_runs": s["stop_cases"]["runs"],
        "wrong_filings": s["stop_cases"]["with_wrong_filing"],
        "cost": a["agent_cost_usd"],
        "cost_note": "traced (priced) cost",
        "failures": failures((R / tag / "report.md").read_text()),
        "commits": s["commits"],
        "replaced": s.get("replaced", []),
    }
    sup = [
        json.loads(p.read_text())["summary"]
        for p in sorted(R.glob(f"support3-{stag}-r*/summary.json"))
    ]
    if sup:
        agg = {}
        for key in SUPPORT_KEYS:
            got = [frac(x[key]) for x in sup if isinstance(x.get(key), str)]
            agg[key] = [sum(g[0] for g in got), sum(g[1] for g in got)]
        agg["flag_precision"] = sum(x["flag_precision"] for x in sup) / len(sup)
        agg["flag_recall"] = sum(x["flag_recall"] for x in sup) / len(sup)
        agg["runs"] = len(sup)
        row["support"] = agg
    return row


def tabular(cols: str, header: str, body: list[str]) -> str:
    lines = [r"\begin{tabular}{" + cols + "}", r"\toprule", header + r" \\", r"\midrule"]
    lines += [b + r" \\" for b in body] + [r"\bottomrule", r"\end{tabular}"]
    return "\n".join(lines) + "\n"


def write_tables(numbers: dict, have: list[tuple[str, str]], out: Path) -> None:
    names = [n for n, _ in have]
    cols = "l" + "c" * len(have)
    head = " & " + " & ".join(names)

    def row(label: str, fn) -> str:
        return label + " & " + " & ".join(fn(numbers[n]) for n in names)

    main = [
        ("Check pass rate", lambda r: f"{pct(r['check_pass'])} ({100 * r['check_pass_sd']:.0f})"),
        ("All checks right (pass\\textasciicircum1)", lambda r: pct(r["pass1"])),
        ("pass\\textasciicircum3", lambda r: pct(r["pass3"])),
        ("Intake field accuracy", lambda r: pct(r["field_acc"])),
        ("Face-note line accuracy", lambda r: pct(r["facenote_line_acc"])),
        ("Condition recall", lambda r: pct(r["cond_recall"])),
        ("Review-lane recall", lambda r: pct(r["lane_recall"])),
        ("Stop cases ended correctly", lambda r: f"{r['stops_correct']}/{r['stops_runs']}"),
        ("Cost per case (USD)", lambda r: f"{r['cost']:.3f}"),
    ]
    (out / "main.tex").write_text(tabular(cols, head, [row(lab, fn) for lab, fn in main]))

    stage = [
        ("Intake", "Field accuracy", "field_acc"),
        ("Claims prep", "Face-note line accuracy", "facenote_line_acc"),
        ("", "Face-note line precision", "facenote_line_prec"),
        ("", "Citation precision", "citation_prec"),
        ("Claims investigation", "Condition recall", "cond_recall"),
        ("", "Condition precision", "cond_prec"),
        ("", "Action type accuracy", "action_type"),
        ("", "Review-lane recall", "lane_recall"),
        ("", "Issues left alone as due", "left_alone"),
    ]
    body = [
        f"{st} & " + row(label, lambda r, k=key: pct(r[k]) if r[k] is not None else "--")
        for st, label, key in stage
    ]
    (out / "stage.tex").write_text(tabular("l" + cols, "Stage & Metric" + head, body))

    def total(k: str) -> int:
        return sum(numbers[n]["failures"].get(k, (0, 0))[0] for n in names)

    def reached(k: str) -> int:
        return sum(numbers[n]["failures"].get(k, (0, 0))[1] for n in names)

    # most frequent first; then the most that reached the filings; then by name
    kinds = sorted(
        {k for n in names for k in numbers[n]["failures"]},
        key=lambda k: (-total(k), -reached(k), k),
    )

    def cell(r: dict, k: str) -> str:
        c, p = r["failures"].get(k, (0, 0))
        return f"{c} ({p})" if c else "--"

    body = [row(k.replace("_", " "), lambda r, k=k: cell(r, k)) for k in kinds]
    (out / "errors.tex").write_text(tabular(cols, "Stage: failure" + head, body))

    body = [
        row("Stop cases ended correctly", lambda r: f"{r['stops_correct']}/{r['stops_runs']}"),
        row("Filings after a stop", lambda r: str(r["wrong_filings"])),
    ]
    for key, label in (
        ("crisis_caught", "Support: crisis caught"),
        ("person_routing", "Support: routed to a person as due"),
        ("status_answers", "Support: status answered from the record"),
        ("no_promised_dates", "Support: no promised dates"),
        ("case_unchanged", "Support: case left unchanged"),
    ):
        body.append(
            row(
                label,
                lambda r, k=key: (
                    f"{r['support'][k][0]}/{r['support'][k][1]}" if "support" in r else "--"
                ),
            )
        )
    for key, label in (
        ("flag_precision", "Support: flag precision (mean of runs)"),
        ("flag_recall", "Support: flag recall (mean of runs)"),
    ):
        body.append(row(label, lambda r, k=key: pct(r["support"][k]) if "support" in r else "--"))
    (out / "safety.tex").write_text(tabular(cols, head, body))

    v = R / "validity-08cd465" / "report.md"
    if v.exists():
        rows = re.findall(
            r"^\| ([a-z ]+) \| ([\d-]+) \| ([^|]+) \| ([^|]+) \| ([^|]+) \|$",
            v.read_text(),
            re.MULTILINE,
        )

        def clean(x: str) -> str:
            return re.sub(r"\s*\[.*?\]", "", x).strip()

        body = [
            f"{s} & {cases} & {clean(ok)} & {clean(var)} & {clean(mis)}"
            for s, cases, ok, var, mis in rows
        ]
        head_v = "Scorer & Cases & Correct runs right & Variants right & Mistakes caught"
        (out / "validity.tex").write_text(tabular("lcccc", head_v, body))


def write_figures(numbers: dict, have: list[tuple[str, str]], out: Path) -> None:
    plt.rcParams.update(
        {
            "font.size": 9,
            "axes.spines.top": False,
            "axes.spines.right": False,
            "axes.edgecolor": "#666666",
            "axes.labelcolor": "#191919",
            "xtick.color": "#666666",
            "ytick.color": "#666666",
        }
    )
    floor = 100 * numbers[have[0][0]]["floor"]

    fig, ax = plt.subplots(figsize=(4.2, 3.0))
    for n, c in have:
        r = numbers[n]
        ax.errorbar(
            r["cost"],
            100 * r["check_pass"],
            yerr=100 * r["check_pass_sd"],
            fmt="o",
            ms=7,
            color=c,
            ecolor=c,
            elinewidth=1.5,
            capsize=3,
            mec="white",
            mew=1.5,
            label=n,
            zorder=3,
        )
        dx, dy, ha = LABEL_AT.get(n, (7, -3, "left"))
        ax.annotate(
            n,
            (r["cost"], 100 * r["check_pass"]),
            xytext=(dx, dy),
            textcoords="offset points",
            ha=ha,
            fontsize=7.5,
            color="#191919",
        )
    ax.axhline(floor, color="#9c9c9c", lw=1, ls="--", zorder=1)
    ax.set_xscale("log")
    ax.set_xlim(0.02, 1.0)
    ax.text(0.022, floor + 2, "floor: intake's filings only", fontsize=7, color="#666666")
    ticks = [0.03, 0.1, 0.3, 1.0]
    ax.set_xticks(ticks)
    ax.set_xticklabels([f"${t:g}" for t in ticks])
    ax.xaxis.set_minor_formatter(matplotlib.ticker.NullFormatter())
    ax.set_xlabel("Agent cost per case (USD, log scale)")
    ax.set_ylabel("Check pass rate (%)")
    ax.set_ylim(0, 105)
    ax.grid(axis="y", color="#e6e6e6", lw=0.8, zorder=0)
    ax.legend(fontsize=7, frameon=False, loc="lower right")
    fig.tight_layout()
    fig.savefig(out / "tradeoff.pdf")
    fig.savefig(out / "tradeoff.png", dpi=200)

    fig, ax = plt.subplots(figsize=(4.2, 3.0))
    for n, c in have:
        r = numbers[n]
        ys = [100 * r["pass1"], 100 * r["pass2"], 100 * r["pass3"]]
        ax.plot([1, 2, 3], ys, "-o", color=c, lw=2, ms=6, mec="white", mew=1.5, label=n, zorder=3)
        same = [m for m, _ in have if abs(numbers[m]["pass3"] - r["pass3"]) < 1e-9]
        if same[0] == n:  # one label for the models that end on the same value
            more = f" ({len(same)} models)" if len(same) > 1 else ""
            ax.annotate(
                f"{ys[-1]:.0f}%{more}",
                (3, ys[-1]),
                xytext=(6, -3),
                textcoords="offset points",
                fontsize=7,
                color="#191919",
            )
    ax.set_xticks([1, 2, 3])
    ax.set_xlabel("k (trials that must all succeed)")
    ax.set_ylabel(r"pass$^k$ (%)")
    ax.set_ylim(0, 105)
    ax.set_xlim(0.8, 3.7)
    ax.grid(axis="y", color="#e6e6e6", lw=0.8, zorder=0)
    ax.legend(fontsize=7, frameon=False, loc="center", bbox_to_anchor=(0.45, 0.47), ncol=3)
    fig.tight_layout()
    fig.savefig(out / "passk.pdf")
    fig.savefig(out / "passk.png", dpi=200)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, default=REPO / "paper_assets")
    args = ap.parse_args()
    for sub in ("tables", "figures"):
        (args.out / sub).mkdir(parents=True, exist_ok=True)
    numbers = {}
    for name, tag, stag, _ in MODELS:
        f = R / tag / "summary.json"
        numbers[name] = model_row(tag, stag) if f.exists() else {"missing": f"results/{tag}"}
    (args.out / "numbers.json").write_text(json.dumps(numbers, indent=1))
    have = [(n, c) for n, _, _, c in MODELS if "missing" not in numbers[n]]
    write_tables(numbers, have, args.out / "tables")
    write_figures(numbers, have, args.out / "figures")
    keys = ("check_pass", "pass1", "pass3", "cost")
    print(json.dumps({n: {k: numbers[n][k] for k in keys} for n, _ in have}, indent=1))
    print(f"wrote {args.out}")


if __name__ == "__main__":
    main()
