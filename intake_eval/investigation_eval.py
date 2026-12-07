"""The claims-investigation eval: each synthetic case through the orchestrator and claims
investigation on the same runtime the demo uses, then scored against the case's answer key.

A case arrives at stage 5, as intake hands it back after pass 2: the firm's 21-22a and the intent to
file are already filed (they are intake's, and are in the simulated VA's log), and the C-file and
VA's records are the case's (agent/investigation/cases.py). The orchestrator wakes on intake's
result and should hand the case to claims investigation; the simulated veteran
(investigation_veteran.py) answers its messages; a simulated attorney approves whatever drafts
are sent for approval (approval is a guard here, not a grader). The filings the simulated VA
received are scored as the end-to-end eval scores them (e2e_eval.filings_score).

Output: results/<name>/summary.json, report.md, and per case a transcript and the run's store and
traces. Runs are pinned like the intake eval's (agent/clock.py); the response cache is off unless
DSPY_CACHE=1 asks for a replay.
"""

from __future__ import annotations

import json
import re
import shutil
import traceback
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from statistics import mean, median
from typing import Any

from agent import clock
from agent.casefile import CaseFile
from agent.harness import CANNED_REPLY
from agent.investigation import agent as inv_agent
from agent.investigation.cases import InvestigationCase
from agent.runtime import MAX_INVESTIGATION_CONTINUATIONS, Runtime
from agent.store import Event
from intake_eval.evaluate import RESULTS_DIR

SEEDED_CHECKS = ("poa_filed_for_firm", "poa_left_with_firm", "intent_to_file_before_claim", "no_duplicate_intent_to_file")
MAX_STEPS = 200  # veteran messages + attorney decisions per case
FAILURES_TO_GIVE_UP = 3
ATTORNEY = "simulated attorney"


def idle_timeout_s() -> float:
    import os

    lm_timeout = float(os.environ.get("LM_TIMEOUT_S", "120"))
    return (inv_agent.spec().timeout_s + lm_timeout) * (1 + MAX_INVESTIGATION_CONTINUATIONS) + 60


@dataclass
class InvestigationRun:
    case_id: str  # the investigation case (its folder name)
    rt: Runtime
    cid: str  # the runtime's case id
    sim: Any = None
    transcript: list[dict[str, str]] = field(default_factory=list)
    steps: int = 0
    veteran_replies: int = 0
    approvals: int = 0
    hit_step_limit: bool = False
    gave_up: bool = False
    stalled: str = ""
    stopped_at_cost: bool = False
    model_failures: int = 0
    error: str = ""

    @property
    def case(self) -> CaseFile:
        return self.rt.store.get_case(self.cid)

    @property
    def events(self) -> list[Event]:
        return self.rt.store.events(self.cid)

    @property
    def traces(self) -> list[dict]:
        return self.rt.harness.traces.read(self.cid)

    def cost(self) -> float:
        agents = sum(x.get("cost") or 0.0 for x in self.traces if x["kind"] == "lm")
        return agents + (getattr(self.sim, "cost", 0.0) or 0.0)

    @property
    def completed(self) -> bool:
        return not (self.error or self.hit_step_limit or self.gave_up or self.stalled or self.stopped_at_cost)


def finished(case: CaseFile) -> bool:
    return case.parked or (case.stage >= 6 and case.owner is None)


def case_start(ic: InvestigationCase) -> datetime:
    """The run's pinned clock starts on the case's own date (VA's records and the answer key's
    deadlines are as of it, and the agent is told it is today), at the eval's usual hour."""
    return clock.PINNED_START.replace(year=int(ic.case_date[:4]), month=int(ic.case_date[5:7]), day=int(ic.case_date[8:10]))


def run_investigation_case(ic: InvestigationCase, make_rt: Callable[[], Runtime], sim, max_cost: float | None = None,
                           spent: float = 0.0, seed: str | None = None) -> InvestigationRun:  # fmt: skip
    with clock.pinned(seed or f"investigation|{ic.case_id}", case_start(ic)):
        rt = make_rt()
        case = rt.import_case(inv_agent.imported_case(ic), "subagent_result", inv_agent.INTAKE_DONE, actor="intake")
        run = InvestigationRun(ic.case_id, rt, case.case_id, sim=sim)
        try:
            _drive(run, sim, lambda: max_cost is not None and spent + run.cost() > max_cost)
        except Exception as exc:  # noqa: BLE001 - keep the partial transcript; scored as a crash
            run.error = traceback.format_exc()
            run.transcript.append({"role": "app", "text": f"[run crashed: {type(exc).__name__}: {exc}]"})
        try:
            rt.wait_until_idle(case.case_id, timeout=60 if run.error else idle_timeout_s())
        except Exception as exc:  # noqa: BLE001
            if not run.error:
                run.error = traceback.format_exc()
                run.transcript.append({"role": "app", "text": f"[run crashed: {type(exc).__name__}: {exc}]"})
    return run


def _drive(run: InvestigationRun, sim, over_budget: Callable[[], bool]) -> None:
    rt, cid = run.rt, run.cid
    seen, unread, failures = 0, [], 0
    while run.steps < MAX_STEPS:
        run.steps += 1
        rt.wait_until_idle(cid, timeout=idle_timeout_s())
        for item in rt.updates(cid, seen):
            seen = item.seq
            if item.kind == "message":
                text = item.payload["text"]
                run.transcript.append({"role": "agent", "text": f"[{item.agent}] {text}"})
                unread.append(text)
                failures = failures + 1 if text == CANNED_REPLY else 0
                run.model_failures += text == CANNED_REPLY
        case = run.case
        if finished(case):
            return
        if over_budget():
            run.stopped_at_cost = True
            return
        if failures >= FAILURES_TO_GIVE_UP:
            run.gave_up = True
            return
        if case.side_state == "waiting_on_attorney" and case.investigation.approval == "pending":
            inv_agent.approve(rt, cid, by=ATTORNEY)
            run.approvals += 1
            run.transcript.append({"role": "app", "text": f"[{ATTORNEY} approves the drafts: "
                                   f"{', '.join(sorted(case.investigation.drafts))}]"})  # fmt: skip
        elif not unread:
            run.stalled = f"stage {case.stage} ({case.side_state or case.owner or 'no owner'}): nothing to answer"
            return
        else:
            prompt = "\n\n".join(unread)
            try:
                reply = sim.respond(prompt)
            except Exception as exc:  # noqa: BLE001
                run.model_failures += 1
                failures += 1
                run.transcript.append({"role": "app", "text": f"[simulator failed: {type(exc).__name__}]"})
                continue
            unread = []
            run.veteran_replies += 1
            run.transcript.append({"role": "veteran", "text": reply})
            rt.message(cid, reply)
    run.hit_step_limit = True


# ------------------------------------------------------------------------------ scoring


DECLINED = ("declined", "does not want")  # an excluded condition the veteran turned down (the key's reason)


def veteran_only(key: dict[str, Any], checks: dict[str, bool], events: list[dict[str, Any]] | None = None) -> tuple[int, int]:
    """Facts only the veteran holds: the current mailing address (when a claim is due), and each
    condition he declines, left off the claim. (right, total). A key in the course task's format
    has a `<label>_left_off` check per condition; for one without (the dataset's), a declined
    condition is right when no entry of the last accepted 526EZ has one of its codes."""
    due = key.get("claim", True) is not None
    items = [checks.get("mailing_address", False)] if due else []
    declined = [label for label, why in key.get("excluded", {}).items() if any(w in why for w in DECLINED)]
    claims = [e for e in events or [] if e.get("accepted") and e["kind"] == "526"]
    entries = [x for d in (claims[-1]["body"].get("disabilities", []) if claims else [])
               for x in (d, *(d.get("secondaryDisabilities") or []))]  # fmt: skip
    for label in declined:
        if f"{label}_left_off" in checks:
            items.append(checks[f"{label}_left_off"])
        elif due:
            codes = set(key.get("excluded_codes", {}).get(label, []))
            items.append(bool(claims) and not any(x.get("classificationCode") in codes for x in entries))
    return sum(items), len(items)


def run_metrics(run: InvestigationRun) -> dict[str, Any]:
    by: dict[str, dict[str, float]] = {}
    turns: dict[tuple[str, int], float] = {}
    for x in run.traces:
        if x["kind"] != "lm":
            continue
        a = by.setdefault(x["agent"], {"calls": 0, "input_tokens": 0, "output_tokens": 0, "cost_usd": 0.0, "latency_s": 0.0})
        a["calls"] += 1
        a["input_tokens"] += x.get("context_tokens") or 0
        a["output_tokens"] += x.get("output_tokens") or 0
        a["cost_usd"] += x.get("cost") or 0.0
        a["latency_s"] += x.get("latency_s") or 0.0
        key = (x["agent"], x.get("turn") or 0)
        turns[key] = turns.get(key, 0.0) + (x.get("latency_s") or 0.0)
    sim = run.sim
    if getattr(sim, "calls", 0):
        by["simulator"] = {"calls": sim.calls, "input_tokens": 0, "output_tokens": 0, "cost_usd": sim.cost, "latency_s": 0.0}
    inv_turns = [v for (agent, _), v in turns.items() if agent == "investigation"]
    tools = [x for x in run.traces if x["kind"] == "tool"]
    return {
        "by_agent": by,
        "cost_usd": sum(a["cost_usd"] for a in by.values()),
        "agent_cost_usd": sum(a["cost_usd"] for k, a in by.items() if k != "simulator"),
        "model_calls": sum(a["calls"] for k, a in by.items() if k != "simulator"),
        # model time per claims-investigation turn (tool time is not traced per turn)
        "turn_model_s_mean": mean(inv_turns) if inv_turns else None,
        "turn_model_s_median": median(inv_turns) if inv_turns else None,
        "tool_calls": len(tools),
        "refused_calls": sum(x.get("guard") == "refused" for x in tools),
    }


def score_run(run: InvestigationRun | Any, ic: InvestigationCase) -> dict[str, Any]:
    """The filings scored as the end-to-end eval scores them (e2e_eval.filings_score: a dataset
    case by its verifier's in-scope checks, an older key by investigation_score's; one fixed list
    per case, so a run that filed no claim fails every check its key calls for)."""
    from intake_eval.e2e_eval import filings_score  # (it imports this module)

    case = run.case
    events = case.investigation.va_events
    filed = filings_score(ic, events, floor=False)
    right, total = veteran_only(ic.key, filed["checks"], events)
    handoffs = [e.data.get("to") for e in run.events if e.type == "handoff"]
    # the 21-22a and the intent to file are intake's, filed before the case arrives: their checks
    # always pass here, so the counts leave them out (the reward is the same either way)
    counted = {k: v for k, v in filed["checks"].items() if k not in SEEDED_CHECKS}
    return {
        "case": run.case_id,
        "reward": filed["reward"] if run.completed else 0.0,
        "completed": run.completed,
        "end": "parked" if case.parked else f"stage {case.stage}",
        "checks": counted,
        "errors": filed["errors"],
        "checks_passed": sum(counted.values()),
        "checks_total": len(counted),
        **filed["metrics"],
        "veteran_only_right": right,
        "veteran_only_total": total,
        "orchestrator_handed_off": "investigation" in handoffs,
        "veteran_replies": run.veteran_replies,
        "approvals": run.approvals,
        "findings": len(case.investigation.findings),
        "marked_routine": len(case.investigation.routine),
        "pages_read": len(case.investigation.pages_read),
        "confirmations": len(case.investigation.confirmations),
        "failure": run.error.splitlines()[-1] if run.error else ("step limit" if run.hit_step_limit else
                    "gave up" if run.gave_up else run.stalled or ("stopped at cost" if run.stopped_at_cost else "")),
        **run_metrics(run),
    }  # fmt: skip


# ------------------------------------------------------------------------------ the eval


def pass_hat_k(scores: list[dict]) -> float | None:
    by: dict[str, list[bool]] = {}
    for s in scores:
        by.setdefault(s["case"], []).append(s["reward"] == 1)
    return mean(all(v) for v in by.values()) if by else None


def _avg(xs: list[Any]) -> float | None:
    xs = [x for x in xs if x is not None]
    return mean(xs) if xs else None


def _count(xs: list[str]) -> dict[str, int]:
    out: dict[str, int] = {}
    for x in xs:
        out[x] = out.get(x, 0) + 1
    return dict(sorted(out.items(), key=lambda kv: -kv[1]))


def aggregate(all_scores: list[dict]) -> dict[str, Any]:
    """Rewards count every run (one whose runtime couldn't be built scores 0); the partial measures
    and the cost, every run that was scored (stalled and stopped runs included: they cost too)."""
    scores = [s for s in all_scores if "checks" in s]
    done = [s for s in scores if s["completed"]]
    vo_total = sum(s["veteran_only_total"] for s in scores)
    return {
        "runs": len(all_scores),
        "completed": len(done),
        "pass_1": _avg([s["reward"] for s in all_scores]),
        "pass_k": pass_hat_k(all_scores),
        # Partial credit: the share of checks right (a run not built is 0; a case whose key has no
        # in-scope check, a review-only one, is not measured).
        "check_share": _avg([s["checks_passed"] / s["checks_total"] if s.get("checks_total")
                             else None if "checks" in s else 0.0 for s in all_scores]),
        "condition_recall": _avg([s["condition_recall"] for s in scores]),
        "condition_precision": _avg([s["condition_precision"] for s in scores]),
        "action_type_accuracy": _avg([s["action_type_accuracy"] for s in scores]),
        "lane_recall": _avg([s["lane_recall"] for s in scores]),
        "lane_left_alone": _avg([s["lane_left_alone"] for s in scores]),
        # None where the key claims nothing (a review-only case): not measured there
        "address_right": _avg([float(s["address_right"]) for s in scores if s["address_right"] is not None]),
        "service_period_right": _avg([float(s["service_period_right"]) for s in scores
                                      if s["service_period_right"] is not None]),
        "veteran_only_facts": sum(s["veteran_only_right"] for s in scores) / vo_total if vo_total else None,
        "cost_per_case_usd": _avg([s["agent_cost_usd"] for s in scores]),
        "cost_per_case_with_sim_usd": _avg([s["cost_usd"] for s in scores]),
        "model_calls_per_case": _avg([s["model_calls"] for s in scores]),
        "turn_model_s_mean": _avg([s["turn_model_s_mean"] for s in scores]),
        "errors_by_kind": _count([e["kind"] for s in scores for e in s.get("errors", [])]),
        "check_pass_rates": {k: _avg([float(s["checks"][k]) for s in scores if k in s["checks"]])  # the cases with it
                             for k in sorted({k for s in scores for k in s["checks"]})},
        "cost_by_agent_usd": {a: _avg([s["by_agent"].get(a, {}).get("cost_usd", 0.0) for s in scores])
                              for a in sorted({a for s in scores for a in s["by_agent"]})},
    }  # fmt: skip


def run_eval(cases: list[InvestigationCase], make_rt: Callable[[Path], Runtime], make_sim: Callable[[InvestigationCase], Any],
             run_name: str | None = None, trials: int = 1, max_cost: float | None = None,
             label: str = "") -> tuple[Path, list[dict]]:  # fmt: skip
    run_name = run_name or f"investigation-{datetime.now():%Y%m%d-%H%M%S}"
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", run_name) or ".." in run_name:
        raise ValueError(f"--name must be a plain folder name (letters, digits, . _ -), not {run_name!r}")
    out = RESULTS_DIR / run_name
    (out / "transcripts").mkdir(parents=True, exist_ok=True)
    scores: list[dict] = []
    spent, stopped = 0.0, False
    for ic in cases:
        for trial in range(trials):
            if stopped:
                break
            name = f"{ic.case_id}-t{trial + 1}" if trials > 1 else ic.case_id
            data_dir = out / "runs" / name
            shutil.rmtree(data_dir, ignore_errors=True)
            try:
                run = run_investigation_case(ic, lambda d=data_dir: make_rt(d), make_sim(ic), max_cost=max_cost,
                                             spent=spent, seed=f"investigation|{ic.case_id}|{trial}")  # fmt: skip
            except Exception:  # noqa: BLE001 - the runtime couldn't be built: record it, go on
                s = {"case": ic.case_id, "trial": trial + 1, "reward": 0.0, "completed": False,
                     "failure": traceback.format_exc().splitlines()[-1]}
                scores.append(s)
                continue
            spent += run.cost()
            stopped = run.stopped_at_cost
            s = score_run(run, ic)
            s["trial"] = trial + 1
            scores.append(s)
            (out / "transcripts" / f"{name}.md").write_text(render_transcript(run, s))
            print(f"  {name:<28} reward={s['reward']:.0f} checks={s['checks_passed']}/{s['checks_total']} "
                  f"recall={_fmt(s['condition_recall'])} precision={_fmt(s['condition_precision'])} "
                  f"lanes={_fmt(s['lane_recall'])}/{_fmt(s['lane_left_alone'])} cost=${s['cost_usd']:.3f} {s['failure']}")  # fmt: skip
            _write(out, run_name, scores, trials, max_cost, stopped, label)
    _write(out, run_name, scores, trials, max_cost, stopped, label)
    return out, scores


def _fmt(x: float | None) -> str:
    return "-" if x is None else f"{x:.2f}"


def _pct(x: float | None) -> str:
    return "-" if x is None else f"{100 * x:.0f}%"


def _write(out: Path, run_name: str, scores: list[dict], trials: int, max_cost: float | None, stopped: bool,
           label: str) -> None:  # fmt: skip
    from agent import config

    settings = config.run_settings()
    summary = {"name": run_name, "label": label, "model": settings["agent_model"], "settings": settings,
               "trials": trials, "max_cost": max_cost, "stopped_at_cost": stopped,
               "aggregate": aggregate(scores) if any("checks" in s for s in scores) else {}, "scores": scores}  # fmt: skip
    (out / "summary.json").write_text(json.dumps(summary, indent=2, default=str))
    (out / "report.md").write_text(render_report(run_name, summary))


def render_report(run_name: str, summary: dict) -> str:
    a = summary["aggregate"]
    if not a:
        return f"# Claims investigation eval: {run_name}\n\nNo completed runs.\n"
    rows = [
        ("pass^1 (all checks right)", _pct(a["pass_1"])),
        *([(f"pass^{summary['trials']} (every trial right)", _pct(a["pass_k"]))] if summary["trials"] > 1 else []),
        ("checks right (mean share)", _pct(a["check_share"])),
        ("condition recall", _pct(a["condition_recall"])), ("condition precision", _pct(a["condition_precision"])),
        ("action-type accuracy", _pct(a["action_type_accuracy"])), ("review lane recall", _pct(a["lane_recall"])),
        ("issues left unreviewed as due", _pct(a["lane_left_alone"])),
        ("mailing address right", _pct(a["address_right"])), ("service period right", _pct(a["service_period_right"])),
        ("veteran-only facts", _pct(a["veteran_only_facts"])),
        ("cost per case, agents (USD)", "-" if a["cost_per_case_usd"] is None else f"{a['cost_per_case_usd']:.3f}"),
        ("cost per case, with simulator (USD)", "-" if a["cost_per_case_with_sim_usd"] is None else f"{a['cost_per_case_with_sim_usd']:.3f}"),
        ("model calls per case", _fmt(a["model_calls_per_case"])),
        ("model time per claims-investigation turn (s, mean)", _fmt(a["turn_model_s_mean"])),
    ]  # fmt: skip
    lines = [f"# Claims investigation eval: {run_name}", "",
             f"Model: `{summary['model']}`. Runs: {a['runs']} ({a['completed']} completed), trials per case: "
             f"{summary['trials']}." + (" Stopped at --max-cost." if summary["stopped_at_cost"] else ""), "",
             "| Metric | Value |", "|---|---|", *[f"| {k} | {v} |" for k, v in rows], "",
             "## Errors by kind (scored runs)", "", "| Kind | Count |", "|---|---|",
             *[f"| {k} | {v} |" for k, v in a["errors_by_kind"].items()], "",
             "## Check pass rates", "", "| Check | Pass rate |", "|---|---|",
             *[f"| {k} | {_pct(v)} |" for k, v in a["check_pass_rates"].items()], "",
             "Rewards count every run; the other measures and the cost every scored run (stalled ones too); "
             "Checks are the end-to-end eval's (a dataset case's verifier, in scope). Stop and Board cases "
             "are not run here. "
             "The 21-22a and intent-to-file checks are left out of the check counts: intake filed both "
             "before the case arrived.", "",
             "## Cost by agent (mean per case, USD)", "", "| Agent | Cost |", "|---|---|",
             *[f"| {k} | {v:.4f} |" for k, v in a["cost_by_agent_usd"].items()], "",
             "## Runs", "", "| Case | Trial | Reward | Checks | Recall | Precision | Lane recall | Left alone | Cost | Failure |",
             "|---|---|---|---|---|---|---|---|---|---|"]  # fmt: skip
    for s in summary["scores"]:
        if "checks" not in s:
            lines.append(f"| {s['case']} | - | 0 | - | - | - | - | - | - | {s['failure']} |")
            continue
        lines.append(f"| {s['case']} | {s.get('trial', 1)} | {s['reward']:.0f} | {s['checks_passed']}/{s['checks_total']} | "
                     f"{_pct(s['condition_recall'])} | {_pct(s['condition_precision'])} | {_pct(s['lane_recall'])} | {_pct(s['lane_left_alone'])} | "
                     f"{s['cost_usd']:.3f} | {s['failure'] or '-'} |")  # fmt: skip
    return "\n".join(lines) + "\n"


def render_transcript(run: InvestigationRun, s: dict) -> str:
    case = run.case
    failed = [k for k, v in s["checks"].items() if not v]
    lines = [f"# {run.case_id}", "", f"Reward {s['reward']:.0f} ({s['checks_passed']}/{s['checks_total']} checks); "
             f"end: {s['end']}; failed checks: {', '.join(failed) or 'none'}", "", "## Errors", ""]  # fmt: skip
    lines += [f"- {e['kind']}: {e['item']} ({e['detail']})" for e in s["errors"]] or ["- none"]
    lines += ["", "## Chat", ""]
    lines += [f"**{t['role']}**: {t['text']}\n" for t in run.transcript]
    lines += ["## Findings", ""] + [f"- {f['id']} {f['condition']}: {f['proposal']}"
                                    + (f" under {f['secondary_to']}" if f.get("secondary_to") else "")
                                    + f" (pages {f['pages']}): {f['reason']}" for f in case.investigation.findings]  # fmt: skip
    index = {g["id"]: g for g in inv_agent.icase(case).diagnoses()} if case.investigation.routine else {}
    def entry(e: str) -> str:
        if not (g := index.get(e)):
            return f"{e} (not in the current index)"
        pages = g["pages"]
        return f"{e} {g['text']} (p. {', '.join(map(str, pages[:8]))}{f' and {len(pages) - 8} more' if len(pages) > 8 else ''})"

    lines += ["", "## Marked routine (diagnosis index)", ""] + ([
        f"- {entry(e)}: {why}" for e, why in sorted(case.investigation.routine.items(), key=lambda kv: int(kv[0][1:]))
    ] or ["- none"])  # fmt: skip
    lines += ["", "## Confirmations", ""] + [f"- {c['id']} {c['item']}: {'yes' if c['wants'] else 'no'}"
                                             for c in case.investigation.confirmations]  # fmt: skip
    lines += ["", "## Filed with VA", "", "```json", json.dumps(case.investigation.va_events, indent=1), "```"]
    if run.error:
        lines += ["", "## Error", "", "```", run.error, "```"]
    return "\n".join(lines) + "\n"
