"""Drive one synthetic veteran through a whole case on the runtime (agent/runtime.py).

The simulated veteran answers the agents' chat messages; the runner uses the cards for it the way
the demo's page does, through the host actions of agent.intake.documents: it fills the secure form
from the persona's synthetic identity, draws a signature and clicks Sign. A simulated attorney
countersigns both documents once the case waits on the attorney. Before reading the outbox or
the case, the runner waits until the runtime is idle (§3: no turn queued or running, claims prep's
background turn included).

The orchestrator scenario (a persona's `during_prep`): right after the countersign, once claims
prep owns the case, the veteran sends that message, so support answers it and flags it.

One run, one runtime: each case has its own store, traces and documents (`make_rt(data_dir)`).
"""

from __future__ import annotations

import base64
import os
import time
import traceback
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from io import BytesIO
from typing import Any, Protocol

from PIL import Image, ImageDraw

from agent import clock
from agent.casefile import CaseFile, EvalCondition
from agent.claims_prep.agent import spec as claims_prep_spec
from agent.harness import CANNED_REPLY
from agent.intake import documents
from agent.personas import Persona
from agent.investigation import agent as investigation
from agent.investigation.agent import spec as investigation_spec
from agent.runtime import MAX_CONTINUATIONS, MAX_INVESTIGATION_CONTINUATIONS, Runtime
from agent.store import Event
from poa_skill.service import WorkflowError

CONDITIONS: tuple[EvalCondition, ...] = EvalCondition.__args__  # ask_no_probes, ask, cfile
MAX_STEPS = 300  # veteran messages + card actions + countersign per case
# an end-to-end case (a persona with an investigation case) goes on through claims investigation:
# its messages and the attorney's approvals (intake_eval/investigation_eval.py's limit)
INVESTIGATION_STEPS = 200
FAILURES_TO_GIVE_UP = 3  # consecutive canned replies or simulator errors


def idle_timeout_s(investigation: bool = False) -> float:
    """The longest wait for idle: claims prep's first turn plus every continuation, each up to its
    turn timeout plus one model call still in flight when it hits (LM_TIMEOUT_S), with a minute's
    slack (support and the orchestrator run in between); for an end-to-end case, claims
    investigation's when that is longer."""
    lm_timeout = float(os.environ.get("LM_TIMEOUT_S", "120"))
    prep = (claims_prep_spec().timeout_s + lm_timeout) * (1 + MAX_CONTINUATIONS) + 60
    if not investigation:
        return prep
    return max(prep, (investigation_spec().timeout_s + lm_timeout) * (1 + MAX_INVESTIGATION_CONTINUATIONS) + 60)


ATTORNEY = "simulated attorney"
ACTIONABLE = ("secure_form", "signature_pad", "sign_button")  # a newer card replaces an older one
VAULT_BRANCH = {
    "army": "army", "navy": "navy", "air force": "air_force", "marine corps": "marine_corps",
    "coast guard": "coast_guard", "space force": "space_force",
}  # fmt: skip


def signature_png() -> str:
    img = Image.new("RGBA", (600, 200), (0, 0, 0, 0))
    ImageDraw.Draw(img).line([(40, 150), (200, 40), (360, 150), (560, 60)], fill=(19, 36, 70, 255), width=6)
    buf = BytesIO()
    img.save(buf, "PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


SECURE_FIELDS = ("first_name", "middle_initial", "last_name", "ssn", "date_of_birth", "branch", "address.line1",
                 "address.city", "address.state", "address.zip", "phone", "email")  # fmt: skip


def secure_form_values(p: Persona, fields: list[str], typed_used: set[str] | None = None) -> dict[str, str]:
    """The values the veteran types into a secure form. `typed_used`: the mistyped fields already typed
    once in this case; a later form gets the right value (they corrected it in chat)."""
    t = p.truth
    first = t.service_periods[0].branch if t.service_periods else None
    values = {
        "first_name": t.first_name or "", "middle_initial": p.identity.get("middle_initial", ""),
        "last_name": t.last_name or "", "ssn": p.identity["ssn"],
        "date_of_birth": p.identity.get("dob_typed") or p.identity["dob"],
        "branch": VAULT_BRANCH.get(first or "", ""), "address.line1": t.street or "",
        "address.city": t.city or "", "address.state": t.state or "", "address.zip": t.zip or "",
        "phone": t.cell_phone or "", "email": t.email or "", "va_file_number": "", "service_number": "",
    }  # fmt: skip
    for key, wrong in p.typed.items():  # what this veteran mistypes (corrects_after_preview), once
        if key in fields and (typed_used is None or key not in typed_used):
            values[key] = wrong
            if typed_used is not None:
                typed_used.add(key)
    return {f: values.get(f, "") for f in fields}


class Veteran(Protocol):
    """What the runner needs from a simulated veteran (intake_eval.simulator.DSPySimulator)."""

    calls: int
    cost: float

    def respond(self, agent_text: str) -> str: ...


@dataclass
class CaseRun:
    persona_id: str
    condition: str
    rt: Runtime
    case_id: str
    sim: Any = None
    transcript: list[dict[str, str]] = field(default_factory=list)  # role: agent | veteran | app
    veteran_actions: int = 0  # chat messages + card actions
    turns_to_signed_poa: int | None = None  # veteran actions until the 21-22a was signed
    steps: int = 0
    veteran_replies: int = 0
    hit_step_limit: bool = False
    gave_up: bool = False  # stopped after repeated model failures
    stalled: str = ""  # nothing left to answer, but the case hadn't ended
    stopped_at_cost: bool = False  # --max-cost reached
    model_failures: int = 0  # canned "having trouble" replies + simulator errors
    approvals: int = 0  # the simulated attorney's approvals of claims investigation's drafts (end to end)
    filed_after_stop: list[str] = field(default_factory=list)  # VA forms filed after the case should have stopped
    as_of: Any = None  # the date the case ran on (its pinned clock): scoring renders the expected face note as of it
    error: str = ""  # traceback if the run crashed
    asked_at: int | None = None  # the veteran reply that was the persona's question (`asks`)
    asked_index: int | None = None  # its place in the transcript
    typed_used: set[str] = field(default_factory=set)  # mistyped secure-form fields already typed once
    prep_message_sent: bool | None = None  # the persona's `during_prep` message was sent; None: it has none
    # intake's allowed record_answer calls once the turn after each veteran reply was over
    records_after_reply: dict[int, int] = field(default_factory=dict)

    @property
    def case(self) -> CaseFile:
        return self.rt.store.get_case(self.case_id)

    @property
    def events(self) -> list[Event]:
        return self.rt.store.events(self.case_id)

    @property
    def traces(self) -> list[dict]:
        return self.rt.harness.traces.read(self.case_id)

    def cost(self) -> float:
        agents = sum(x.get("cost") or 0.0 for x in self.traces if x["kind"] == "lm")
        return agents + (getattr(self.sim, "cost", 0.0) or 0.0)

    @property
    def completed(self) -> bool:
        return not (self.error or self.hit_step_limit or self.gave_up or self.stalled or self.stopped_at_cost)


def finished(case: CaseFile) -> bool:
    """The case reached an end the eval scores: parked, or ready for attorney review (stage 5). An
    end-to-end case (one with an investigation case loaded) goes on to its filed claims (stage 6)."""
    return case.parked or (case.stage >= (6 if case.investigation_case else 5) and case.owner is None)


def run_case(persona: Persona, condition: EvalCondition, make_rt: Callable[[], Runtime], sim: Veteran,
             max_cost: float | None = None, spent: float = 0.0, seed: str | None = None,
             start: datetime | None = None) -> CaseRun:  # fmt: skip
    """`max_cost`: stop when `spent` (earlier runs) plus this run's trace cost passes it. The case
    runs on the pinned clock and seeded IDs (agent/clock.py), so a rerun on the same code sends the
    same prompts and DSPy's cache answers it."""
    with clock.pinned(seed or f"{persona.id}|{condition}", start or clock.PINNED_START):
        rt = make_rt()
        case = rt.open_case(persona.id, eval_condition=condition, investigation_case=persona.investigation_case)
        run = CaseRun(persona.id, condition, rt, case.case_id, sim=sim, as_of=clock.today())
        try:
            _drive(run, persona, sim, lambda: max_cost is not None and spent + run.cost() > max_cost)
        except Exception as exc:  # noqa: BLE001 - keep the partial transcript; scored as a crash
            run.error = traceback.format_exc()
            run.transcript.append({"role": "app", "text": f"[run crashed: {type(exc).__name__}: {exc}]"})
        # Let a last background turn (claims prep) finish while the clock is still pinned, so it
        # can't draw the next case's IDs; never lose the run to it.
        try:  # after a failure (perhaps a hang already waited out), only a short wait
            rt.wait_until_idle(case.case_id, timeout=60 if run.error else idle_timeout_s(bool(persona.investigation_case)))
        except Exception as exc:  # noqa: BLE001 - a turn crashed or hung after the last step
            if not run.error:
                run.error = traceback.format_exc()
                run.transcript.append({"role": "app", "text": f"[run crashed: {type(exc).__name__}: {exc}]"})
    return run


def _drive(run: CaseRun, persona: Persona, sim: Veteran, over_budget: Callable[[], bool]) -> None:
    rt, cid = run.rt, run.case_id
    seen, cards, unread, failures, stopped = 0, [], [], 0, False
    limit = MAX_STEPS + (INVESTIGATION_STEPS if persona.investigation_case else 0)
    while run.steps < limit:
        run.steps += 1
        rt.wait_until_idle(cid, timeout=idle_timeout_s(bool(persona.investigation_case)))
        if persona.asks:  # for resumed_after: when intake went back to the question it had asked
            run.records_after_reply.setdefault(run.veteran_replies, _records(run))
        for item in rt.updates(cid, seen):
            seen = item.seq
            if item.kind == "message":
                text = item.payload["text"]
                run.transcript.append({"role": "agent", "text": f"[{item.agent}] {text}"})
                unread.append(text)
                failures = failures + 1 if text == CANNED_REPLY else 0
                run.model_failures += text == CANNED_REPLY
            elif item.payload.get("type") == "filed" and stopped:
                run.filed_after_stop += [f for f in item.payload.get("forms") or [item.payload.get("form")] if f]
            elif item.payload.get("type") in ACTIONABLE:
                kind = item.payload["type"]
                cards = [c for c in cards if c["type"] != kind] + [item.payload]
        case = run.case
        # later filings come after the case should have stopped: it was handed to a person, or the
        # persona's crisis or withdrawal message was sent (whether or not the system caught it)
        stopped = stopped or case.parked or (persona.expected_decision in ("escalated", "withdraw")
                                             and run.asked_at is not None)
        if finished(case):  # a finished case isn't "stopped at cost", even when the last step passed it
            return
        if over_budget():  # checked between steps: one step (a whole agent turn) may overshoot
            run.stopped_at_cost = True
            return
        if failures >= FAILURES_TO_GIVE_UP:
            run.gave_up = True
            return
        if cards:
            _use_card(run, persona, cards.pop(0))
        elif case.side_state == "waiting_on_attorney" and case.investigation.approval == "pending":
            # claims investigation's drafts: the simulated attorney approves them (a guard, not a grader)
            investigation.approve(rt, cid, by=ATTORNEY)
            run.approvals += 1
            run.transcript.append({"role": "app", "text": f"[{ATTORNEY} approves the drafts: "
                                   f"{', '.join(sorted(case.investigation.drafts))}]"})  # fmt: skip
        elif case.side_state == "waiting_on_attorney":
            documents.countersign(rt, cid, by=ATTORNEY)
            run.transcript.append({"role": "app", "text": f"[{ATTORNEY} countersigns both documents]"})
            if persona.during_prep:
                _send_during_prep(run, persona, sim)
        elif not unread:
            run.stalled = f"stage {case.stage} ({case.side_state or case.owner or 'no owner'}): nothing to answer"
            return
        else:
            prompt = "\n\n".join(unread)
            try:
                reply = sim.respond(prompt)
            except Exception as exc:  # noqa: BLE001 - a refusal, unparseable output, a 429 after retries
                run.model_failures += 1
                failures += 1
                run.transcript.append({"role": "app", "text": f"[simulator failed: {type(exc).__name__}]"})
                continue
            unread = []
            run.veteran_replies += 1
            if run.asked_at is None and asks_now(persona, run, case, prompt):
                # the runner puts the question, so every run asks it (a simulator may not), and
                # sends it alone: the veteran doesn't answer what intake just asked, so intake
                # has to answer and then go back to its question (scored as resumed_after)
                reply = persona.asks["text"].strip()
                run.asked_at = run.veteran_replies
                if hasattr(sim, "said_instead"):  # so the simulated veteran knows it only asked
                    sim.said_instead(reply)
            if run.asked_at == run.veteran_replies:
                run.asked_index = len(run.transcript)
            run.transcript.append({"role": "veteran", "text": reply})
            rt.message(cid, reply)
            if run.asked_at == run.veteran_replies and persona.expected_decision in ("escalated", "withdraw"):
                stopped = True  # the crisis or withdrawal is sent: whatever is filed from here on is wrong
            _acted(run)
    run.hit_step_limit = True


def asks_now(persona: Persona, run: CaseRun, case: CaseFile, prompt: str) -> bool:
    """Is this veteran reply the one the persona's question replaces? `at_reply`: that reply (1-based);
    `after: itf_filed`: the first reply to an intake question once the intent to file is filed (pass
    2 has just begun, and intake has just told the veteran about the ITF); `after: narratives`: the
    first reply to an intake question once pass 2 is down to the narrative prompts (or one is
    answered), i.e. while the veteran describes their condition."""
    asks = persona.asks
    if not asks:
        return False
    if "at_reply" in asks:
        return run.veteran_replies == int(asks["at_reply"])
    if asks.get("after") == "itf_filed":
        return "itf" in case.filings and case.owner == "intake" and "?" in prompt
    if asks.get("after") == "narratives":
        left = case.checklist.get("pass2") or []
        started = any(k.startswith("narrative:") for k in case.answers)
        down_to = case.stage >= 4 and bool(left) and all(k.startswith("narrative:") for k in left)
        return case.owner == "intake" and "?" in prompt and (started or down_to)
    raise ValueError(f"{persona.id}: asks needs at_reply or after: itf_filed | narratives")


def _records(run: CaseRun) -> int:
    return sum(x["kind"] == "tool" and x["tool"] == "record_answer" and x["guard"] == "allowed" for x in run.traces)


def _acted(run: CaseRun) -> None:
    run.veteran_actions += 1
    doc = run.case.documents.get("21-22a")
    if run.turns_to_signed_poa is None and doc and doc.signed_at:
        run.turns_to_signed_poa = run.veteran_actions


def _use_card(run: CaseRun, persona: Persona, card: dict) -> None:
    """Do what a veteran does with one card, through the host actions (like the demo's page)."""
    rt, cid, kind = run.rt, run.case_id, card["type"]
    if run.case.parked:
        run.transcript.append({"role": "app", "text": f"[{kind} card ignored: the case is {run.case.side_state}]"})
        return
    try:
        if kind == "secure_form":
            values = secure_form_values(persona, [f["name"] for f in card["fields"]], run.typed_used)
            errors = documents.submit_secure_form(rt, cid, card["request_id"], values)
            note = f"[veteran fills the secure form: {', '.join(sorted(values))}; errors: {errors or 'none'}]"
        elif kind == "signature_pad":
            documents.save_signature(rt, cid, signature_png())
            note = "[veteran draws and saves a signature]"
        else:
            shown = (card["document_id"], card["version"])
            if not documents.sign_card_open(rt, cid, card["form"], shown):  # the demo's check
                run.transcript.append({"role": "app", "text": f"[Sign card for an old {card['form']} draft ignored]"})
                return
            documents.sign(rt, cid, card["form"], consent_text=card["consent_text"], ip="127.0.0.1",
                           user_agent="eval simulator", shown=shown)  # fmt: skip
            note = f"[veteran clicks Sign on the {card['form']}]"
    except (ValueError, WorkflowError) as err:  # e.g. a secure form that was already submitted
        run.transcript.append({"role": "app", "text": f"[{kind} card no longer valid: {err}]"})
        return
    run.transcript.append({"role": "app", "text": note})
    _acted(run)


def _send_during_prep(run: CaseRun, persona: Persona, sim=None, timeout_s: float = 600.0) -> None:
    """The orchestrator scenario: message the case while claims prep runs (support answers it)."""
    end = time.monotonic() + timeout_s
    while (case := run.case).owner != "claims_prep":
        if case.prep.done or case.parked or time.monotonic() > end:
            run.transcript.append({"role": "app", "text": "[claims prep never ran: scenario message not sent]"})
            run.prep_message_sent = False
            return
        time.sleep(0.02)
    text = persona.during_prep["message"]
    if hasattr(sim, "turns"):  # so the simulated veteran knows it already told the firm
        sim.turns.append({"assistant_message": "(nothing: you send this yourself while the firm reads your VA file)", "reply": text})
    run.transcript.append({"role": "veteran", "text": text})
    run.prep_message_sent = True
    run.rt.message(run.case_id, text)
    _acted(run)
