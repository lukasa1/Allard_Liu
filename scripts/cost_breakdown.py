"""Figure: agent cost per case, split by agent, for each model.

Run from the repo root: uv run --with matplotlib python scripts/cost_breakdown.py
Writes paper_assets/figures/cost_breakdown.{pdf,png} (the paper's cost-by-agent figure).
Same population as the cost row of the main results table: the 20 filing cases x 3 trials
(stop cases excluded), simulated veteran excluded. Per-agent sums equal the table's cost.
"""
import json, pathlib, collections
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

OUT = pathlib.Path("paper_assets") / "figures"
MODELS = [("DeepSeek V4.1 Flash", "deepseek"), ("Claude Haiku 5.5", "haiku55"), ("GPT-6 Luna", "gpt6-luna"),
          ("gpt-oss-120b", "gptoss-120b"), ("Llama 3.1 8B", "llama31-8b")]
AGENTS = [("orchestrator", "Orchestrator", "#257de0"), ("intake", "Intake", "#f47230"),
          ("claims_prep", "Claims prep", "#00b894"), ("investigation", "Investigation", "#f2a600")]

rows, check = [], {}
for name, tag in MODELS:
    s = json.loads(pathlib.Path(f"results/k3-{tag}/summary.json").read_text())
    runs = [r for r in s["scores"] if r.get("expected_end") == "filed"]
    t = collections.Counter()
    for r in runs:
        for a, v in (r.get("by_agent") or {}).items():
            if a != "simulator":
                t[a] += v.get("cost_usd") or 0
    per = {a: t[a] / len(runs) for a in t}
    rows.append((name, per))
    check[name] = {"n_runs": len(runs), "sum": round(sum(per.values()), 4),
                   "table": round(s["aggregate"]["agent_cost_usd"], 4),
                   "shares": {a: round(per.get(a, 0) / sum(per.values()), 3) for a in per}}

plt.rcParams.update({"font.size": 8, "font.family": "serif"})
fig, ax = plt.subplots(figsize=(6.5, 1.55))
for i, (name, per) in enumerate(rows):
    left = 0
    for key, label, color in AGENTS:
        w = per.get(key, 0)
        ax.barh(i, w, left=left, height=0.7, color=color, edgecolor="white", linewidth=1,
                label=label if i == 0 else None)
        left += w
    ax.text(left + 0.006, i, f"${left:.3f}", va="center", fontsize=7.5, color="#191919")
ax.set_yticks(range(len(rows)), [r[0] for r in rows]); ax.invert_yaxis()
ax.set_xlabel("Agent cost per filing case (USD)")
ax.set_xlim(0, max(sum(per.get(k, 0) for k, _, _ in AGENTS) for _, per in rows) * 1.15)
for sp in ("top", "right"): ax.spines[sp].set_visible(False)
ax.grid(axis="x", color="#e6e6e6", linewidth=0.6); ax.set_axisbelow(True)
ax.legend(ncol=4, frameon=False, loc="lower left", bbox_to_anchor=(0, 1.0), fontsize=7.5, handlelength=1.2)
fig.tight_layout()
OUT.mkdir(parents=True, exist_ok=True)
fig.savefig(OUT / "cost_breakdown.pdf"); fig.savefig(OUT / "cost_breakdown.png", dpi=200)
print(json.dumps(check, indent=1))
