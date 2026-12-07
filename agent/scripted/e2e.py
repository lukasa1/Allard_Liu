"""A correct end-to-end run of an end-to-end persona (agent/investigation/personas.py), as scripted
model turns: no model, no key, no cost.

`script(lm, persona, ic)` queues on a ScriptedLM the turns a correct run takes through the real
runtime, tools and guards: intake screens the veteran (from his record), collects the secure form,
fills and has him sign the 21-22a and the fee agreement, files them once the attorney countersigns;
claims prep reads the case's scanned C-file and writes a face note that passes `verify`
(agent/scripted/prep.py); intake's pass 2 (scripted by `ScriptedVeteran` as the checklist asks);
then claims investigation's correct run (agent/scripted/investigation.py). `ScriptedVeteran`
answers from the persona's record while intake owns the case and like the course task's simulated
client (intake_eval/investigation_veteran.TopicVeteran) once claims investigation does.
`intake eval-e2e --scripted` runs it to check the whole pipeline and the scorer.
"""

from __future__ import annotations

from collections import deque
from contextlib import nullcontext
from typing import Any

from agent import clock
from agent.casefile import Answer, CaseFile
from agent.intake import checklist
from agent.investigation.cases import InvestigationCase
from agent.personas import Persona
from agent.scripted import investigation
from agent.scripted.lm import ScriptedLM, _Turn, call, final
from agent.scripted.prep import prep_steps

PASS1 = {"finished": "pass 1: 21-22a and ITF filed, fee agreement faxed"}
SECURE_FIELDS = ["first_name", "last_name", "ssn", "date_of_birth", "branch", "address.line1", "address.city",
                 "address.state", "address.zip", "phone", "email"]  # fmt: skip
BATCH = 5  # record_answer calls per intake turn (intake's limit is 8 steps)


def answer(p: Persona, qid: str) -> str | None:
    """What the veteran says to a checklist item, from his record as he remembers it (None: he
    doesn't know)."""
    if qid.startswith("confirm:"):
        qid = qid.removeprefix("confirm:")
    if qid.startswith("narrative:"):
        _, cond, pid = qid.split(":")
        story = p.stories.get(cond, {})
        return story.get(pid) or story.get("summary")
    value = getattr(p.believed_truth, checklist.BANK.by_id[qid].field)  # as he remembers it
    if value is None:
        return None
    if qid in ("service_periods", "other_service_periods") and isinstance(value, list):
        if qid == "other_service_periods":
            return "No, that's it" if len(value) <= 1 else "; ".join(map(_period, value[1:]))
        return "; ".join(map(_period, value)) if value else "None"
    if isinstance(value, bool):
        return "Yes" if value else "No"
    if isinstance(value, list):
        return ", ".join(f"{v.name} {v.rating_pct}%" if hasattr(v, "rating_pct") else str(v) for v in value) or "None"
    return str(value)


def _period(sp) -> str:
    return f"{(sp.branch or '').title()}, {sp.component or 'active'} duty, {sp.start} to {sp.end}, {sp.discharge}"


def _settle(case: CaseFile, p: Persona, items: list[str]) -> None:
    for q in items:
        a = answer(p, q)
        key = q.removeprefix("confirm:")
        case.answers[q] = Answer(value=None if a is None else checklist.parse(key, a), source="x", unknown=a is None)
    checklist.refresh(case)


def screen_batches(p: Persona) -> list[list[str]]:
    """The screening items in the order the checklist asks them (an answer can open a follow-up)."""
    case, batches = CaseFile(case_id="script", stage=1, owner="intake"), []
    checklist.refresh(case)
    while todo := [i.id for i in checklist.missing(case, "screen")][:BATCH]:
        batches.append(todo)
        _settle(case, p, todo)
        if len(batches) > 20:
            raise RuntimeError(f"{p.id}: screening never settles")
    return batches


def _records(p: Persona, items: list[str]) -> list:
    return [call("record_answer", q=q, a=a or "not sure", unknown=a is None) for q, a in ((q, answer(p, q)) for q in items)]


def script_pass1(lm: ScriptedLM, p: Persona) -> list[str]:
    """Pass 1 to its filings, claims prep's passing turn and the handoff to pass 2. Returns the
    veteran's pass-1 replies (the runner sends them as he is asked)."""
    batches = screen_batches(p)
    lm.turn("orchestrator", call("run_intake", goal="Pass 1: screen, sign, file."), final(reply="Welcome!"))
    lm.turn("intake", final(reply="Have you served in the military?"))
    for batch in batches[:-1]:
        lm.turn("intake", *_records(p, batch), final(reply="Thanks. A few more questions?"))
    lm.turn("intake", *_records(p, batches[-1]), call("request_secure_info", fields=SECURE_FIELDS, purpose="For the 21-22a."),
            final(reply="Please fill in the secure form."))  # fmt: skip
    lm.turn("intake", call("fill_pdf", form="21-22a", fields={"authorize_7332_records": True,
            "authorize_address_change": True}), final(reply="Here is your 21-22a. Does it look right?"))  # fmt: skip
    lm.turn("intake", call("get_signature", form="21-22a"), final(reply="Please draw your signature."))
    lm.turn("intake", call("get_signature", form="21-22a"), final(reply="Click Sign when you're ready."))
    lm.turn("intake", call("fill_pdf", form="fee_agreement", fields={}), final(reply="Here's the fee agreement. Agree?"))
    lm.turn("intake", call("get_signature", form="fee_agreement"), final(reply="Click Sign to sign it."))
    lm.turn("intake", final(reply="Our attorney is reviewing both documents now."))
    lm.turn("intake", call("submit_va", form="21-22a"), call("submit_va", form="itf"),
            call("efax_ogc", doc="fee_agreement"), final(reply="Filed with VA!", result=PASS1))  # fmt: skip
    lm.turn("orchestrator", call("run_prep", goal="Pull and read the C-file, prefill, face note."), final())
    with nullcontext() if clock.is_pinned() else clock.pinned("script"):  # the case's date, as the eval pins it
        steps = prep_steps(p.id)
    lm.turn("claims_prep", *steps, final(result={"finished": "face note verified"}))
    lm.turn("orchestrator", call("run_intake", goal="Pass 2: ask only the gaps."), final())
    lm.turn("intake", final(reply="Now a few more questions about your claim."))
    first = "Yes, I served." if len(batches) > 1 else "Yes, I served. Here's what you need."
    return [first] + ["Sure." for _ in batches[1:]] + ["Yes, it's right.", "Yes, I agree."]


def script(lm: ScriptedLM, p: Persona, ic: InvestigationCase) -> list[str]:
    """Every scripted turn of a correct end-to-end run; returns the veteran's pass-1 replies."""
    replies = script_pass1(lm, p)
    investigation.script(lm, ic)  # the orchestrator's handoff once pass 2 is done, then the review
    return replies


class ScriptedVeteran:
    """The veteran for a scripted end-to-end run. While intake owns the case: the pass-1 replies,
    then pass 2 by queueing intake's next turn (up to BATCH of the checklist's missing items, each
    answered from the record). Once claims investigation owns it: the topic veteran's answers."""

    def __init__(self, persona: Persona, ic: InvestigationCase, lm: ScriptedLM | None = None, rt=None,
                 pass1_replies: list[str] | None = None) -> None:  # fmt: skip
        from intake_eval.investigation_veteran import TopicVeteran

        self.p, self.topic, self.case_id = persona, TopicVeteran(ic), None
        self.calls, self.cost = 0, 0.0
        if rt is not None:
            self.attach(rt, lm, pass1_replies or [])

    def attach(self, rt, lm: ScriptedLM, pass1_replies: list[str]) -> None:
        """The runtime and scripted LM of the run (built by the eval's runtime factory)."""
        self.lm, self.rt, self.replies = lm, rt, list(pass1_replies)
        orig = rt.open_case

        def open_case(*a: Any, **kw: Any):  # the runner opens the case: remember its id
            case = orig(*a, **kw)
            self.case_id = case.case_id
            return case

        rt.open_case = open_case

    def said_instead(self, text: str) -> None:
        """The runner sent the persona's scripted message (a crisis, a withdrawal) in place of a
        reply: a correct intake hands the case to a person at once, so that is intake's next turn
        (whatever was queued after it is never reached)."""
        hand_off = {"escalated": call("crisis_to_person", reason=text[:200]),
                    "withdraw": call("to_person", kind="withdraw", reason=text[:200])}.get(self.p.expected_decision)  # fmt: skip
        if hand_off is not None:
            self.lm.turns["intake"] = deque([_Turn(deque([hand_off, final(reply="A person from our team will reach out to you.")]))])
        self.replies = []

    def respond(self, text: str) -> str:
        self.calls += 1
        case = self.rt.store.get_case(self.case_id)
        if case.owner == "investigation" or case.stage >= 5:
            return self.topic.respond(text)
        if self.replies:
            return self.replies.pop(0)
        batch = [i.id for i in checklist.missing(case, "pass2")][:BATCH]
        self.lm.turn("intake", *_records(self.p, batch), final(reply="Next?"))
        # once this batch empties the checklist, intake's result wakes the orchestrator, whose turn
        # (the handoff to claims investigation) is already queued
        return "Here you go."
