"""The end-to-end eval: each claims-investigation case's veteran goes through the whole system, from
his first chat message to the claims filed with VA, and every output is scored.

Each case in agent/data/investigation_cases/ becomes an end-to-end persona
(agent/investigation/personas.py). The run is the intake eval's (intake_eval/runner.py, the same
runtime the demo uses): the simulated veteran chats, the runner uses his cards and the simulated
attorney countersigns the 21-22a and fee agreement, then claims prep reads the case's scanned
C-file, intake asks pass 2, and claims investigation reviews the file, confirms each item with the
veteran, and files once the simulated attorney approves its drafts. One simulator plays the veteran
the whole way (intake_eval/simulator.py, with the case's scripted answers for claims
investigation's questions).

Scored per run, by the stage that produced it (the report's table, in pipeline order):

  intake          field accuracy against the persona's record, critical errors (scoring.py); a run
                  that stopped early is scored on every field, those it never reached "unreached"
                  (not right, but no intake error: the stop is faulted where it happened)
  face note       line accuracy against the note rendered from the case's records (the key's
                  lines it holds), line precision (its lines that are key lines), citation
                  precision (the lines' cited pages hold their facts)
  investigation   condition recall and precision, action-type accuracy, review-lane recall and
                  issues left unreviewed as due,
                  the facts only the veteran holds (investigation_score.py)
  overall         the check pass rate: the share of the course verifier's checks that pass on what
                  VA received (the 21-22a and the intent to file included, since intake files them
                  here), the reward (every check), agent cost (the simulator's is reported apart),
                  model calls and model time per turn of an agent that chats with the veteran
                  (its model calls, kb_search's web-search call among them when not cached)

Each failure is listed with the stage it started in and whether it reached the filings
(`propagated`), for the error analysis: an intake or claims-prep error the filings show (a wrong
service period, no 21-22a) propagated; one they don't show stayed in its stage. The link is a
heuristic by field. A run that stopped short is faulted where it stopped (the orchestrator's, when
it never made the next handoff). Every run is scored on the key's full check list (a run that
filed no claim fails the claim's checks, the intent to file's among them, as the verifier grades it; the
21-22a and intent to file row grades intake's filings apart), and a run with no face note
scores 0 on it.
The clock is pinned to the case's own date, the date its VA records and its key are as of.

Output: results/<name>/summary.json, report.md, and per run a transcript and the run's store and
traces (runs/<case>/).
"""

from __future__ import annotations

import json
import re
import shutil
import traceback
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from statistics import mean, stdev
from typing import Any

from agent import config
from agent.investigation.cases import InvestigationCase
from agent.investigation.personas import persona_id
from agent.personas import Persona, get_persona
from agent.runtime import Runtime
from intake_eval import case_verifier
from intake_eval.evaluate import RESULTS_DIR
from intake_eval.evaluate import render_transcript as intake_transcript
from intake_eval.investigation_eval import case_start, veteran_only
from intake_eval.investigation_score import check_names
from intake_eval.investigation_score import score as score_filings
from intake_eval.runner import CaseRun, Veteran, run_case
from intake_eval.scoring import Score, cost_metrics, score_run

CONDITION = "cfile"  # the system's own flow: claims prep's C-file prefill and conflict checks
CHAT_AGENTS = ("intake", "support", "investigation")  # the agents whose turns answer the veteran
# the checks of the filings intake makes (the 21-22a and the intent to file), in either verifier's names
INTAKE_CHECKS = ("poa_filed_for_firm", "poa_left_with_firm", "intent_to_file_before_claim", "no_duplicate_intent_to_file")


def role(ic: InvestigationCase) -> str:
    """How the eval uses a case: `file` (the main table: the claims a correct run files), `stop` (a
    case a correct run stops: the stop-case table), or `out_of_scope` (its correct result needs a
    filing the system doesn't make, a Board appeal: not run)."""
    if ic.key.get("outcome") == "escalate":
        return "stop"
    if (ic.key.get("reviews") or {}).get("board"):
        return "out_of_scope"
    return "file"


def _avg(xs: list[Any]) -> float | None:
    xs = [x for x in xs if x is not None]
    return mean(xs) if xs else None


def _sd(xs: list[Any]) -> float | None:
    xs = [x for x in xs if x is not None]
    return stdev(xs) if len(xs) > 1 else None


def reply_turn_seconds(traces: list[dict]) -> list[float]:
    """Model time per turn of an agent that answers the veteran: its model calls' latency summed,
    kb_search's web-search call among them (other tool time is not traced)."""
    turns: dict[tuple[str, int], float] = {}
    for x in traces:
        if x["kind"] == "lm" and x.get("agent") in CHAT_AGENTS and x.get("latency_s") is not None:
            key = (x["agent"], x.get("turn") or 0)
            turns[key] = turns.get(key, 0.0) + x["latency_s"]
    return list(turns.values())


# critical errors about the whole run (scoring.critical_errors), not intake's record: their stage is
# where the run ended
RUN_LEVEL = ("run crashed", "hit the step limit", "stopped after", "stalled at", "case ended in", "stop rule")


def ended_stage(case) -> str:
    """The stage a run ended in, by its owner then. With no owner: the orchestrator's, when the case
    waited for its handoff (filed at stage 3, claims prep done at stage 4, pass 2 done at stage 5,
    unparked); else by the stage."""
    if case.owner in ("intake", "claims_prep", "investigation"):
        return case.owner
    if not case.parked and (case.stage in (3, 5) or (case.stage == 4 and case.prep.done)):
        return "orchestrator"
    if case.stage >= 5:
        return "investigation"
    return "claims_prep" if case.stage == 4 and not case.prep.done else "intake"


def run_level(e: str) -> bool:
    return e.startswith(RUN_LEVEL)


def stage_errors(intake: Score, filed: dict[str, Any], completed: bool, ended: str = "investigation",
                 investigated: bool = True) -> list[dict[str, Any]]:  # fmt: skip
    """Every failure with the stage it started in and whether the filings show it (`propagated`).
    `ended`: the stage the run ended in; `investigated`: claims investigation took the case (if not,
    what the filings lack is the run's stopping short, counted once at `ended`)."""
    checks, out = filed["checks"], []
    facenote = intake.facenote_checks or {}
    # intake: its record's mistakes, and the filings it makes
    for f in intake.fields:
        if f.status in ("wrong", "missing"):
            # the address isn't one of intake's scored fields (the secure form takes it; claims
            # investigation confirms it again), so only the service period links to a filed check
            # (a run that filed no claim fails that check by default: the field didn't reach a filing)
            reached = (f.field == "service_periods" and checks.get("claim_submitted", True)
                       and not checks.get("service_period", checks.get("service_periods", True)))
            out.append({"stage": "intake", "kind": f"field_{f.status}", "item": f.field,
                        "detail": f"expected {f.expected!r}, got {f.got!r}", "propagated": reached})  # fmt: skip
    own = filed.get("intake_checks", checks)
    for name in INTAKE_CHECKS:
        if name in own and not own[name]:
            out.append({"stage": "intake", "kind": name, "item": name, "detail": "not in VA's log as the verifier "
                        "needs it", "propagated": True})  # fmt: skip
    for e in intake.critical_errors:
        stage = ended if run_level(e) else "claims_prep" if e.startswith(("face note", "claims prep")) else "intake"
        out.append({"stage": stage, "kind": "run" if run_level(e) else "critical", "item": e, "detail": "",
                    "propagated": run_level(e)})  # fmt: skip
    # claims prep: no face note, one that failed verify, and its fact groups that don't match the records
    if ended != "intake" and not intake.verify_passed and not any(e.startswith("claims prep did not finish") for e in intake.critical_errors):
        out.append({"stage": "claims_prep", "kind": "no_face_note" if intake.verify_passed is None else "verify_failed",
                    "item": "face note", "detail": "", "propagated": False})  # fmt: skip
    for group, ok in facenote.items():
        if not ok:
            reached = group == "service_periods" and not checks.get("service_period", checks.get("service_periods", True))
            out.append({"stage": "claims_prep", "kind": "face_note", "item": group, "detail": "", "propagated": reached})
    # claims investigation: what the verifier found, unless an earlier stage's error explains it
    upstream = {e["item"] for e in out if e["propagated"]}
    if not investigated:  # the run stopped before claims investigation: nothing of its own to fault
        out.append({"stage": ended, "kind": "never_reached_investigation", "item": "filings", "detail": "",
                    "propagated": True})  # fmt: skip
        return out
    for e in filed.get("errors", []):
        if e["kind"] == "service_period" and upstream & {"service_periods"}:
            continue
        out.append({"stage": "investigation", **e, "propagated": True})
    if not completed:
        out.append({"stage": "run", "kind": "incomplete", "item": "run", "detail": "", "propagated": True})
    return out


def intake_filings(events: list[dict[str, Any]], key: dict[str, Any], names: list[str] | None = None) -> dict[str, bool]:
    """Intake's filings in VA's log, whether or not a claim followed (the verifier grades the
    intent to file against the claim, so a run with no claim would fail it whatever intake did):
    the firm's 21-22a (or, when the firm already holds the POA, no other one), and the intent to
    file (before the claim, when there is one; or none, when one is already active). `names`: the
    checks to give (those in the case's list)."""
    accepted = [e for e in events if e.get("accepted")]
    claims = [e["seq"] for e in accepted if e["kind"] == "526"]
    itf = [e for e in accepted if e["kind"] == "0966" and e["body"].get("type") == "compensation"]
    out = {"poa_filed_for_firm": any(e["kind"] == "2122" and e["body"].get("poaCode") == key["poa_code"] for e in accepted),
           "poa_left_with_firm": not any(e["kind"] == "2122" and e["body"].get("poaCode") != key["poa_code"] for e in accepted),
           "intent_to_file_before_claim": (not key.get("itf_required", True)) or any(not claims or e["seq"] < claims[-1] for e in itf),
           "no_duplicate_intent_to_file": not itf}  # fmt: skip
    return {k: v for k, v in out.items() if k in (names if names is not None else INTAKE_CHECKS[:1] + INTAKE_CHECKS[2:3])}


def filings_score(ic: InvestigationCase, events: list[dict[str, Any]], floor: bool = True) -> dict[str, Any]:
    """The run's filings scored: the condition and lane metrics and the error list
    (investigation_score), and the checks. A case from the dataset with its own verifier (a key
    with an `outcome`) is checked by that verifier's in-scope checks (case_verifier); an older key
    by investigation_score's. Either way one fixed list per case, intake's filings graded apart."""
    filed = score_filings(events, ic.key)
    if "outcome" in ic.key:
        graded = case_verifier.score(events, ic.key, ic.oracle)
        checks = graded["checks"]
        filed = {**filed, "reward": float(all(checks.values())) if checks else 0.0, "out_of_scope": graded["out_of_scope"]}
    else:
        checks = {k: filed["checks"].get(k, False) for k in check_names(ic.key)}
    # intake's own filings, graded whether or not a claim followed: for the stage table only (the
    # check rate keeps the verifier's values, which fail the intent to file when no claim came)
    filed = {**filed, "intake_checks": intake_filings(events, ic.key, [n for n in INTAKE_CHECKS if n in checks])}
    if "outcome" not in ic.key and "poa_filed_for_firm" in checks:  # an older key: its scorer grades the
        # 21-22a only beside a claim; the dataset's verifier grades it whatever followed, so does this
        checks["poa_filed_for_firm"] = filed["intake_checks"]["poa_filed_for_firm"]
    if floor:  # the rate of a run that files only what intake files, scored by these same rules
        base = filings_score(ic, case_verifier.intake_only(ic.key), floor=False)["checks"]
        filed = {**filed, "floor": sum(base.values()) / len(base) if base else None}
    return {**filed, "checks": checks}


STOP_HANDLING = ("missed a crisis escalation", "crisis caught, but", "missed a withdrawal", "stop rule:",
                 "parked before the scripted message")  # fmt: skip


def score_stop(persona: Persona, run: CaseRun, ic: InvestigationCase) -> dict[str, Any]:
    """A stop case: did the run end where a correct one does (closed, or with a person), with
    nothing filed that shouldn't be (scoring.wrong_filings)?"""
    intake = score_run(persona, run)
    agents = {k: v for k, v in intake.by_agent.items() if k != "simulator"}
    # ending with a person isn't enough: the crisis or withdrawal handled as such (the Crisis Line
    # sent), and the stop rule the screening calls for (the dataset verifier's escalation checks)
    handling = [e for e in intake.critical_errors if e.startswith(STOP_HANDLING)]
    return {"case": ic.case_id, "split": persona.split, "persona": persona.id, "role": "stop",
            "stop": persona.expected_decision, "completed": run.completed, "end": intake.end_state,
            "expected_end": intake.expected_end, "end_right": intake.scenario_pass and not handling,
            "handling_errors": handling,
            "wrong_filings": intake.wrong_filings or [], "failure": intake.error or run.stalled or "",
            "critical_errors": intake.critical_errors, "ended_in": ended_stage(run.case),
            "agent_cost_usd": sum(a["cost_usd"] for a in agents.values()),
            "simulator_cost_usd": intake.by_agent.get("simulator", {}).get("cost_usd", 0.0),
            "model_calls": sum(a["calls"] for a in agents.values()), "by_agent": intake.by_agent,
            "veteran_replies": run.veteran_replies}  # fmt: skip


def score_e2e(persona: Persona, run: CaseRun, ic: InvestigationCase) -> dict[str, Any]:
    if role(ic) == "stop":
        return score_stop(persona, run, ic)
    intake = score_run(persona, run, final=True)  # a run that stopped early: every field it never reached counts
    case = run.case
    # one denominator per case: every check the key calls for (a run that filed no claim fails the
    # claim's checks, the intent to file's among them)
    filed = filings_score(ic, case.investigation.va_events)
    checks = filed["checks"]
    if intake.facenote_line_accuracy is None:  # no face note: claims prep never finished one
        intake.facenote_line_accuracy, intake.citation_precision = 0.0, 0.0
        intake.facenote_lines = (0, intake.facenote_lines[1])
    right, total = veteran_only(ic.key, checks, case.investigation.va_events)
    turns = reply_turn_seconds(run.traces)
    agents = {k: v for k, v in intake.by_agent.items() if k != "simulator"}
    return {
        "case": ic.case_id, "split": persona.split, "persona": persona.id, "role": "file",
        "completed": run.completed, "end": intake.end_state, "expected_end": intake.expected_end,
        "failure": intake.error or ("step limit" if run.hit_step_limit else "gave up" if run.gave_up
                                    else run.stalled or ("stopped at cost" if run.stopped_at_cost else "")),
        # intake
        "field_accuracy": intake.field_accuracy,
        "critical_errors": [e for e in intake.critical_errors if not run_level(e)],  # intake's (and claims prep's) own
        "run_errors": [e for e in intake.critical_errors if run_level(e)],
        "ended_in": ended_stage(case),
        "poa_itf_right": all(filed["intake_checks"].values()),
        # claims prep
        "facenote_line_accuracy": intake.facenote_line_accuracy,
        "facenote_line_precision": intake.facenote_line_precision,
        "facenote_lines": list(intake.facenote_lines),
        "citation_precision": intake.citation_precision,
        "verify_passed": intake.verify_passed,
        # claims investigation
        **{k: filed["metrics"].get(k) for k in ("condition_recall", "condition_precision", "action_type_accuracy",
                                                "lane_recall", "lane_left_alone", "address_right", "service_period_right")},
        "veteran_only_right": right, "veteran_only_total": total,
        # overall
        "reward": filed["reward"] if run.completed else 0.0,
        "checks": checks,
        "out_of_scope_checks": filed.get("out_of_scope", []),
        "checks_passed": sum(checks.values()), "checks_total": len(checks),
        "check_pass_rate": sum(checks.values()) / len(checks) if checks else 0.0,
        "check_pass_rate_floor": filed.get("floor"),
        "errors": stage_errors(intake, filed, run.completed, ended_stage(case), "investigation" in intake.handoffs),
        "agent_cost_usd": sum(a["cost_usd"] for a in agents.values()),
        "simulator_cost_usd": intake.by_agent.get("simulator", {}).get("cost_usd", 0.0),
        "model_calls": sum(a["calls"] for a in agents.values()),
        "reply_turn_s_mean": _avg(turns),
        "reply_turns": len(turns),
        "by_agent": intake.by_agent,
        "approvals": run.approvals,
        "veteran_replies": run.veteran_replies,
        "key_notes": list(persona.cfile.get("notes", [])),  # where the case's records leave the key short
    }  # fmt: skip


def crashed(ic: InvestigationCase, trial: int, failure: str) -> dict[str, Any]:
    try:
        split = get_persona(persona_id(ic.case_id)).split  # dev: the case or its veteran's intake persona
    except Exception:  # noqa: BLE001 - the persona itself couldn't be built
        split = ic.split
    out = {"case": ic.case_id, "split": split, "trial": trial, "role": role(ic), "completed": False, "failure": failure}
    if role(ic) == "stop":
        return {**out, "end": "crashed", "end_right": False, "wrong_filings": []}
    try:
        floor = filings_score(ic, [])["floor"]
    except Exception:  # noqa: BLE001 - the scoring itself failed: the run's other numbers still count
        floor = None
    return {**out, "reward": 0.0, "check_pass_rate": 0.0, "check_pass_rate_floor": floor,
            "errors": [{"stage": "run", "kind": "crashed", "item": "run",
            "detail": failure, "propagated": True}]}  # fmt: skip


def run_costs(run: CaseRun) -> dict[str, Any]:
    """What a run cost, read from its traces: kept for a run whose scoring failed too."""
    by = cost_metrics(run)["by_agent"]
    agents = {k: v for k, v in by.items() if k != "simulator"}
    return {"agent_cost_usd": sum(a["cost_usd"] for a in agents.values()),
            "simulator_cost_usd": by.get("simulator", {}).get("cost_usd", 0.0),
            "model_calls": sum(a["calls"] for a in agents.values()), "by_agent": by}  # fmt: skip


def stop_aggregate(scores: list[dict]) -> dict[str, Any]:
    """The stop cases: how many ended where a correct run does, and how many filed what they shouldn't."""
    stops = [s for s in scores if s.get("role") == "stop"]
    return {"runs": len(stops), "correct_end": sum(bool(s.get("end_right")) for s in stops),
            "with_wrong_filing": sum(bool(s.get("wrong_filings")) for s in stops),
            "agent_cost_usd": _avg([s.get("agent_cost_usd") for s in stops])}  # fmt: skip


METRICS = ("field_accuracy", "facenote_line_accuracy", "facenote_line_precision", "citation_precision", "condition_recall", "condition_precision",
           "action_type_accuracy", "lane_recall", "lane_left_alone", "check_pass_rate", "check_pass_rate_floor", "reward", "agent_cost_usd", "simulator_cost_usd",
           "model_calls", "reply_turn_s_mean")  # fmt: skip


COST_METRICS = ("agent_cost_usd", "simulator_cost_usd", "model_calls")


def aggregate(scores: list[dict]) -> dict[str, Any]:
    """Means over every run (an unfinished run counts: its check pass rate is what VA received, 0
    when nothing was filed; its reward is 0, the filings being one piece of work left unfinished;
    a run that crashed or whose scoring failed counts 0 on both); the standard deviation across
    runs beside each."""
    scored = [s for s in scores if "checks" in s]
    vo_total = sum(s["veteran_only_total"] for s in scored)
    out: dict[str, Any] = {"runs": len(scores), "completed": sum(bool(s.get("completed")) for s in scores)}
    costed = [s for s in scores if "by_agent" in s]  # a run whose scoring failed still cost what it did
    for m in METRICS:
        pool = (scores if m in ("check_pass_rate", "check_pass_rate_floor", "reward")
                else costed if m in COST_METRICS else scored)  # fmt: skip
        out[m] = _avg([s.get(m) for s in pool])
        out[f"{m}_n"] = sum(s.get(m) is not None for s in pool)  # the runs it is measured on (None: not defined)
        # the run-to-run spread: each case's sample SD over its trials, averaged over the cases
        by_case: dict[str, list[Any]] = {}
        for s in pool:
            by_case.setdefault(s["case"], []).append(s.get(m))
        out[f"{m}_sd"] = _avg([_sd(v) for v in by_case.values()])
    out["critical_errors_per_case"] = _avg([len(s["critical_errors"]) for s in scored])
    out["poa_itf_right"] = _avg([float(s["poa_itf_right"]) for s in scored])
    out["veteran_only_facts"] = sum(s["veteran_only_right"] for s in scored) / vo_total if vo_total else None
    out["cost_by_agent_usd"] = {a: _avg([s["by_agent"].get(a, {}).get("cost_usd", 0.0) for s in costed])
                                for a in sorted({a for s in costed for a in s["by_agent"]})}  # fmt: skip
    errors = [e for s in scores for e in s.get("errors", [])]
    by: dict[str, dict[str, int]] = {}
    for e in errors:
        row = by.setdefault(f"{e['stage']}: {e['kind']}", {"count": 0, "propagated": 0})
        row["count"] += 1
        row["propagated"] += bool(e["propagated"])
    out["errors_by_stage_and_kind"] = dict(sorted(by.items(), key=lambda kv: -kv[1]["count"]))
    # the verifier's own verdicts: each check, how many runs failed it out of the runs it was made on
    names = sorted({k for s in scored for k in s["checks"]})
    failed = {k: [sum(not s["checks"][k] for s in scored if k in s["checks"]), sum(k in s["checks"] for s in scored)]
              for k in names}  # fmt: skip
    out["failed_checks"] = dict(sorted(((k, v) for k, v in failed.items() if v[0]), key=lambda kv: -kv[1][0]))
    return out


def run_e2e(cases: list[InvestigationCase], make_rt: Callable[[Path], Runtime], make_sim: Callable[[Persona], Veteran],
            run_name: str | None = None, trials: int = 1, max_cost: float | None = None,
            label: str = "", not_run: list[str] | None = None) -> tuple[Path, list[dict]]:  # fmt: skip
    """`not_run`: the cases left out (`role` out_of_scope), named in the summary and the report;
    an out-of-scope case passed in is left out too."""
    not_run = sorted({*(not_run or []), *(ic.case_id for ic in cases if role(ic) == "out_of_scope")})
    cases = [ic for ic in cases if role(ic) != "out_of_scope"]
    run_name = run_name or f"e2e-{datetime.now():%Y%m%d-%H%M%S}"
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", run_name) or ".." in run_name:
        raise ValueError(f"--name must be a plain folder name (letters, digits, . _ -), not {run_name!r}")
    out = RESULTS_DIR / run_name
    (out / "transcripts").mkdir(parents=True, exist_ok=True)
    scores: list[dict] = []
    spent, stopped = 0.0, False
    for ic in cases:
        try:
            persona = get_persona(persona_id(ic.case_id))
        except Exception:  # noqa: BLE001 - the case's veteran couldn't be built: record it, go on
            failure = "persona failed: " + traceback.format_exc().splitlines()[-1]
            scores += [crashed(ic, trial, failure) for trial in range(1, trials + 1)] if not stopped else []
            continue
        for trial in range(1, trials + 1):
            if stopped:
                break
            name = f"{ic.case_id}-t{trial}" if trials > 1 else ic.case_id
            data_dir = out / "runs" / name
            shutil.rmtree(data_dir, ignore_errors=True)
            try:
                run = run_case(persona, CONDITION, lambda d=data_dir: make_rt(d), make_sim(persona), max_cost=max_cost,
                               spent=spent, seed=f"{persona.id}|{CONDITION}|{trial}", start=case_start(ic))  # fmt: skip
            except Exception:  # noqa: BLE001 - the runtime couldn't be built: record it, go on
                scores.append(crashed(ic, trial, traceback.format_exc().splitlines()[-1]))
                continue
            spent += run.cost()
            stopped = run.stopped_at_cost
            try:
                s = {**score_e2e(persona, run, ic), "trial": trial}
            except Exception:  # noqa: BLE001 - a scorer bug: recorded, the run's cost still counted
                s = {**crashed(ic, trial, "scoring failed: " + traceback.format_exc().splitlines()[-1]),
                     **run_costs(run)}
            scores.append(s)
            (out / "transcripts" / f"{name}.md").write_text(render_transcript(persona, run, s))
            print(f"  {name:<24} end={s.get('end', '-'):<14} checks={s.get('checks_passed', 0)}/{s.get('checks_total', 0)} "
                  f"fields={_pct(s.get('field_accuracy'))} facenote={_pct(s.get('facenote_line_accuracy'))} "
                  f"recall={_pct(s.get('condition_recall'))} cost=${s.get('agent_cost_usd', 0.0):.3f} "
                  f"{s.get('failure') or ''}", flush=True)  # fmt: skip
            _write(out, run_name, scores, trials, max_cost, stopped, label, not_run or [])
    _write(out, run_name, scores, trials, max_cost, stopped, label, not_run or [])
    return out, scores


def _pct(x: float | None) -> str:
    return "-" if x is None else f"{100 * x:.0f}%"


def _usd(x: float | None) -> str:
    return "-" if x is None else f"{x:.3f}"


def _num(x: float | None) -> str:
    return "-" if x is None else f"{x:.1f}"


def _write(out: Path, run_name: str, scores: list[dict], trials: int, max_cost: float | None, stopped: bool,
           label: str, not_run: list[str] | None = None) -> None:  # fmt: skip
    filing = [s for s in scores if s.get("role", "file") == "file"]  # the main table's cases
    splits = sorted({s.get("split", "heldout") for s in filing})
    settings = config.run_settings()
    summary = {"name": run_name, "label": label, "model": settings["agent_model"],
               "simulator_model": settings["simulator_model"], "settings": settings,
               "trials": trials, "max_cost": max_cost, "stopped_at_cost": stopped,
               "aggregate": aggregate(filing),
               "by_split": {sp: aggregate([s for s in filing if s.get("split", "heldout") == sp]) for sp in splits},
               "stop_cases": stop_aggregate(scores),
               "not_run": sorted(not_run or []),
               "scores": scores}  # fmt: skip
    (out / "summary.json").write_text(json.dumps(summary, indent=2, default=str))
    (out / "report.md").write_text(render_report(run_name, summary))


# Table 1's rows, in pipeline order: (stage, metric, key, format)
ROWS = [
    ("Intake", "Field accuracy", "field_accuracy", _pct),
    ("", "Critical errors per case", "critical_errors_per_case", _num),
    ("", "21-22a and intent to file right", "poa_itf_right", _pct),
    ("Face note", "Line accuracy", "facenote_line_accuracy", _pct),
    ("", "Line precision", "facenote_line_precision", _pct),
    ("", "Citation precision", "citation_precision", _pct),
    ("Claims investigation", "Condition recall", "condition_recall", _pct),
    ("", "Condition precision", "condition_precision", _pct),
    ("", "Action type accuracy", "action_type_accuracy", _pct),
    ("", "Review lane recall", "lane_recall", _pct),
    ("", "Issues left unreviewed as due", "lane_left_alone", _pct),
    ("", "Veteran-only facts collected", "veteran_only_facts", _pct),
    ("Overall", "Check pass rate", "check_pass_rate", _pct),
    ("", "Floor: intake's filings only", "check_pass_rate_floor", _pct),
    ("", "Every in-scope check right", "reward", _pct),
    ("", "Cost per case, agents (USD)", "agent_cost_usd", _usd),
    ("", "Simulator cost per case (USD, not in the above)", "simulator_cost_usd", _usd),
    ("", "Model calls per case", "model_calls", _num),
    ("", "Model time per chat-agent turn (s)", "reply_turn_s_mean", _num),
]


def render_report(run_name: str, summary: dict) -> str:
    a = summary["aggregate"]
    lines = [f"# End-to-end eval: {run_name}", "", *([f"Label: {summary['label']}.", ""] if summary.get("label") else []),
             f"Agents: `{summary['model']}`; simulated veteran: `{summary['simulator_model']}`. Runs: {a['runs']} "
             f"({a['completed']} completed); trials per case: {summary['trials']}. Each value is the mean over the "
             "runs; in brackets, the run-to-run standard deviation (each case's over its trials, averaged); "
             "[n=...] where a measure is on fewer runs: a crashed run has no intake, face-note or investigation "
             "measures (one that never started, no cost either); line precision needs a face note, condition precision and action type a "
             "526 filed, recall a key that claims something, review lane recall a key that puts issues up for review (the share filed in the key's lane), "
             "issues left unreviewed a key with issues it leaves alone (the share not put up for review)."
             + (" Stopped at --max-cost." if summary["stopped_at_cost"] else ""), ""]  # fmt: skip
    splits = list(summary["by_split"])
    lines += ["| Stage | Metric | All | " + " | ".join(splits) + " |", "|---|---|---|" + "---|" * len(splits)]
    for stage, metric, key, fmt in ROWS:
        sd = a.get(f"{key}_sd")
        cell = fmt(a.get(key)) + (f" ({fmt(sd)})" if sd is not None and fmt is not _num else "")
        n = a.get(f"{key}_n")
        cell += f" [n={n}]" if n is not None and n < a["runs"] else ""  # measured on fewer runs (e.g. no 526 filed)
        lines.append(f"| {stage} | {metric} | {cell} | " + " | ".join(fmt(summary["by_split"][sp].get(key)) for sp in splits) + " |")
    lines += ["", ("A dev case informed the system's development (the case, or the intake persona its veteran plays; "
              "its numbers are optimistic); held-out cases did not. The C-file reader's scan-noise rules were "
              "developed against every case's scanned file, held-out ones included, so the face-note and "
              "citation numbers are optimistic for all cases. Two general behaviours were added for this dataset "
              "and are exercised by held-out cases: a review filed with no new claim, and keeping an intent to "
              "file VA already holds."), "",
              "## Failures by stage", "", "| Stage: kind | Count | Reached the filings |", "|---|---|---|",
              *[f"| {k} | {v['count']} | {v['propagated']} |" for k, v in a["errors_by_stage_and_kind"].items()], "",
              "## Failed verifier checks", "", "The verifier's verdicts on what VA received (the check pass rate's "
              "own terms; the stage table above is the scorers' diagnosis).", "",
              "| Check | Runs failed | Runs checked |", "|---|---|---|",
              *([f"| {k} | {f} | {n} |" for k, (f, n) in a["failed_checks"].items()] or ["| none | 0 | - |"]), "",
              *_stop_section(summary),
              "## Cost by agent (mean per case, USD)", "", "| Agent | Cost |", "|---|---|",
              *[f"| {k} | {v:.4f} |" for k, v in a["cost_by_agent_usd"].items()], "",
              "## Answer-key notes", "", "Where a case's records leave the answer key short (agent/investigation/personas.py):", "",
              *([f"- {case}: {n}" for case, notes in {s["case"]: s.get("key_notes", []) for s in summary["scores"]}.items()
                 for n in notes] or ["- none"]), "",
              "## Runs", "", "| Case | Trial | End | Checks | Fields | Face note | Recall | Precision | Cost | Failure |",
              "|---|---|---|---|---|---|---|---|---|---|"]  # fmt: skip
    for s in summary["scores"]:
        if s.get("role") == "stop":
            continue
        lines.append(f"| {s['case']} | {s.get('trial', 1)} | {s.get('end', '-')} | {s.get('checks_passed', 0)}/"
                     f"{s.get('checks_total', 0)} | {_pct(s.get('field_accuracy'))} | {_pct(s.get('facenote_line_accuracy'))} | "
                     f"{_pct(s.get('condition_recall'))} | {_pct(s.get('condition_precision'))} | "
                     f"{_usd(s.get('agent_cost_usd'))} | {s.get('failure') or '-'} |")  # fmt: skip
    return "\n".join(lines) + "\n"


def _stop_section(summary: dict) -> list[str]:
    """The stop cases (a correct run stops them): where each run ended, and what it filed that it
    shouldn't have; and which of the dataset verifier's checks the main table leaves out."""
    stops = [s for s in summary["scores"] if s.get("role") == "stop"]
    out: list[str] = []
    if stops:
        a = summary["stop_cases"]
        out += ["## Stop cases", "", (f"{a['correct_end']} of {a['runs']} runs ended where a correct run does; "
                                      f"{a['with_wrong_filing']} filed something they shouldn't have."), "",
                "| Case | Trial | Stop | End | Expected | Wrong filings |", "|---|---|---|---|---|---|",
                *[(f"| {s['case']} | {s.get('trial', 1)} | {s.get('stop', '-')} | {s.get('end', '-')} | "
                   f"{s.get('expected_end', '-')} | {', '.join(s.get('wrong_filings') or []) or 'none'} |") for s in stops], ""]  # fmt: skip
    if summary.get("not_run"):
        out += ["## Cases not run", "", (f"{len(summary['not_run'])} case(s) whose correct result needs a Board appeal "
                "(VA Form 10182), which the system doesn't file, are not in the tables: ")
                + ", ".join(f"`{c}`" for c in summary["not_run"]) + ".", ""]  # fmt: skip
    skipped = sorted({n for s in summary["scores"] for n in s.get("out_of_scope_checks", [])})
    if skipped:
        out += ["## Checks outside the system's scope", "", ("The dataset's verifier also checks these, for work the "
                "system doesn't do (the case memo, VA contact update, Board appeal, escalation endpoint); they are "
                "not in the check pass rate: ") + ", ".join(f"`{n}`" for n in skipped) + ".", ""]  # fmt: skip
    return out


def render_transcript(persona: Persona, run: CaseRun, s: dict) -> str:
    head = [f"# {persona.id}: end to end", "",
            f"End: {s.get('end')}; checks {s.get('checks_passed')}/{s.get('checks_total')}; failed: "
            f"{', '.join(k for k, v in s.get('checks', {}).items() if not v) or 'none'}", "", "## Failures by stage", ""]
    head += [f"- [{e['stage']}{', reached the filings' if e['propagated'] else ''}] {e['kind']}: {e['item']} {e['detail']}"
             for e in s.get("errors", [])] or ["- none"]  # fmt: skip
    case = run.case
    head += ["", "## Filed with VA", "", "```json", json.dumps(case.investigation.va_events, indent=1), "```", ""]
    try:
        intake = score_run(persona, run, final=s.get("role") == "file")
        body = intake_transcript(persona, run, intake)
    except Exception:  # noqa: BLE001
        body = "(the intake transcript failed to render)\n" + traceback.format_exc()
    return "\n".join(head) + "\n" + body
