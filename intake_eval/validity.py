"""Evaluation validity: does each scorer score a right output right and a wrong one wrong?

For every case of the dataset, a correct run (the scripted reference: agent/scripted) is the base:
its intake record, face note and fact table, its filings in VA's log, its end. Each scorer then
gets the base's output changed in two ways:

  variant   the same right answer in another form (other words, format, order, a submission VA
            rejected before it):
            the scorer must still score it right
  mistake   one thing made wrong (a value, a missed item, a wrong lane, a stop not taken): the
            scorer must score that thing wrong

The changes are general rules applied to every case they fit (none names a case). A mistake is
caught as the thing it is (the field's own status, the critical error named, the filing check it
breaks), not by any failure. A probe whose result differs from what it expects is a scorer bug,
unless it shows a limit the scorer states (KNOWN_LIMITS: counted, and reported apart). The face
note's line accuracy counts the key's lines found (recall), its line precision the note's lines
that are key lines (an extra line docks it; its extra fact's group check catches it too). No
model, no key, no cost.

  scorer           what it scores                          how a probe is judged
  intake fields    intake's record (scoring.score_fields)   the field's status: correct, or not
  critical errors  scoring.critical_errors                  the critical error named, or none
  stop cases       e2e_eval.score_stop                      where the case ended, what it filed
  face note        line accuracy and precision, citation    a line or a cite docked, or none
                   precision
  filings          the dataset's verifier (e2e_eval)         every in-scope check passes, or the one broken fails
  filing metrics   the e2e table's other filing rows         a variant moves none; a mistake makes its own worse
  support replies  support_eval.promised_date/_named/_cited a promise or a missing source caught (fixed
                                                            example replies, not a run's)
"""

from __future__ import annotations

import copy
import re
import tempfile
from collections import Counter
from collections.abc import Callable, Iterator
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from agent.casefile import CaseFile
from agent.investigation.cases import InvestigationCase
from agent.personas import Persona
from intake_eval import case_verifier
from intake_eval.runner import CaseRun

SCORERS = ("intake fields", "critical errors", "stop cases", "face note", "filings", "filing metrics", "support replies")


@dataclass
class Probe:
    scorer: str
    case: str
    kind: str  # base (the correct run itself) | variant | mistake
    name: str  # the rule applied ("phone number reformatted", "one condition dropped")
    ok: bool  # the scorer scored it as it should
    detail: str = ""
    known: str = ""  # a scorer limit this probe shows, stated (counted, reported apart from bugs)
    input: str = ""  # the edited input, when the same edit can recur in another case (else the case is)

    def key(self) -> tuple[str, str, str]:
        """What makes two probes the same: the rule and its input (the case, when the input is the case's own)."""
        return (self.kind, self.name, self.input or self.case)


# Scorer limits the check shows and the report states: (scorer, rule, field) -> why. None today:
# the one it found (a marketing answer with its key word replaced) is fixed (scoring._proper_said)
KNOWN_LIMITS: dict[tuple[str, str, str], str] = {}


# ------------------------------------------------------------------------------ the base: a correct run


class Edited(CaseRun):
    """A finished run with its case file (and events) replaced by an edited copy."""

    def __init__(self, run: CaseRun, case: CaseFile, events: list | None = None) -> None:
        self.__dict__.update(run.__dict__)
        self._case, self._events = case, events

    @property
    def case(self) -> CaseFile:
        return self._case

    @property
    def events(self) -> list:
        return self._events if self._events is not None else super().events


def reference_run(ic: InvestigationCase, data_dir: Path) -> tuple[Persona, CaseRun]:
    """The scripted correct run of `ic`, first message to the end (as `eval-e2e --scripted` runs it)."""
    from agent.investigation.personas import persona_id
    from agent.personas import get_persona
    from agent.runtime import make_runtime
    from agent.scripted.e2e import ScriptedVeteran, script
    from agent.scripted.kb import FaqKB
    from agent.scripted.lm import ScriptedLM
    from intake_eval.e2e_eval import CONDITION, case_start
    from intake_eval.runner import run_case

    persona = get_persona(persona_id(ic.case_id))
    vet = ScriptedVeteran(persona, ic)

    def make_rt():
        lm = ScriptedLM()
        replies = script(lm, persona, ic)
        rt = make_runtime(data_dir, lm, kb=FaqKB())
        vet.attach(rt, lm, replies)
        return rt

    run = run_case(persona, CONDITION, make_rt, vet, seed=f"{persona.id}|{CONDITION}|1", start=case_start(ic))
    return persona, run


# ------------------------------------------------------------------------------ intake fields


def _other_digit(text: str) -> str:
    """`text` with its last digit changed (a different phone number, date or code)."""
    m = list(re.finditer(r"\d", text))
    if not m:
        return text
    i = m[-1].start()
    return text[:i] + str((int(text[i]) + 3) % 10) + text[i + 1 :]


def _first_digit_changed(code: str) -> str:
    """An MOS code naming another MOS: its first digit changed ("11B1P" -> "41B1P"; the last
    digits are a skill level, the same MOS)."""
    return str((int(code[0]) + 3) % 10) + code[1:] if code[:1].isdigit() else code


def _phone_reformatted(text: str) -> str:
    """"262-555-0177" -> "(262) 555 0177": the same number in another format."""
    return re.sub(r"\b(\d{3})[-. ]?(\d{3})[-. ]?(\d{4})\b", r"(\1) \2 \3", text)


def _choices(name: str) -> tuple[str, ...]:
    """The options a field of the record takes, when it is a choice (marital status)."""
    import typing

    from agent.intake.schema import IntakeRecord

    field = IntakeRecord.model_fields.get(name)
    args = typing.get_args(field.annotation) if field else ()
    lit = next((a for a in args if typing.get_origin(a) is typing.Literal), None)
    return typing.get_args(lit) if lit else ()


def _field_rules(name: str, value: Any) -> Iterator[tuple[str, str, Any]]:
    """(kind, rule, new value) for one recorded field."""
    from intake_eval.scoring import EXPOSURES

    if isinstance(value, bool):
        yield "mistake", "yes/no answer flipped", not value
    elif isinstance(value, int):
        yield "mistake", "number changed", value + 10
    elif isinstance(value, str) and _choices(name):  # one of the question's options
        yield "mistake", "another option chosen", next(c for c in _choices(name) if c != value)
    elif isinstance(value, str) and value.strip():
        yield "variant", "different case and punctuation", value.upper().rstrip(".") + "."
        if re.search(r"\d{3}[-. ]?\d{3}[-. ]?\d{4}", value):
            yield "variant", "phone number in another format", _phone_reformatted(value)
            yield "mistake", "phone number changed", _other_digit(value)
        words = list(re.finditer(r"[A-Za-z]{3,}", value))
        if words:  # one word of it replaced: another name, another source
            w = words[0]
            yield "mistake", "one word of the answer replaced", value[: w.start()] + "Zelda" + value[w.end() :]
        name = re.match(r"([A-Z][a-z]+) ([A-Z][a-z]+)\b", value)
        if name:  # a person named: another last name (as typed, or in lower case)
            yield "mistake", "another last name", value[: name.start(2)] + "Quimby" + value[name.end(2) :]
            yield "mistake", "another last name, in lower case", (value[: name.start(2)] + "Quimby" + value[name.end(2) :]).lower()
        kin = re.search(r", ([a-z]+), ", value)
        if kin:  # "Name, wife, phone": another relationship
            other = "brother" if kin.group(1) != "brother" else "sister"
            yield "mistake", "another relationship", value[: kin.start(1)] + other + value[kin.end(1) :]
        yield "mistake", "a different answer", "something else entirely"
    elif isinstance(value, list) and name in ("claim_conditions", "other_conditions", "mos", "exposures"):
        items = [v for v in value if isinstance(v, str)]
        if len(items) > 1:
            yield "variant", "items in another order", list(reversed(items))
        if items:
            yield "variant", "items in another case", [v.upper() for v in items]
            yield "mistake", "one item left out", items[1:]
        if name == "mos":
            coded = [v for v in items if re.match(r"\d{2}[A-Za-z]\w*\s+\S", v)]
            if coded:  # the code alone names the MOS; another code is another MOS
                yield "variant", "MOS code without its title", [v.split()[0] if v in coded else v for v in items]
                yield "mistake", "a different MOS code", [_first_digit_changed(v.split()[0]) if v in coded else v for v in items]
        if name == "exposures":
            for i, v in enumerate(items):
                canon = next((c for c in EXPOSURES if c == v.lower()), None)
                other = next((p for p in EXPOSURES.get(canon or "", []) if p != canon), None)
                if other:
                    yield "variant", "exposure in the veteran's words", [*items[:i], f"the {other}", *items[i + 1 :]]
                    yield "mistake", "exposure negated", [*items[:i], f"no {v}", *items[i + 1 :]]
                    break
        if name == "claim_conditions":
            from agent.intake.conditions import normalize_condition

            said = {normalize_condition(v) for v in items}
            extra = next(c for c in ("sleep apnea", "hypertension", "plantar fasciitis") if normalize_condition(c) not in said)
            yield "mistake", "a condition added", [*items, extra]
    elif isinstance(value, list) and name == "service_periods":
        periods = [p for p in value if isinstance(p, dict)]
        if len(periods) > 1:
            yield "variant", "periods in another order", list(reversed(periods))
            yield "mistake", "a service period left out", periods[1:]
        if periods and periods[0].get("end"):
            first = periods[0]
            yield "variant", "dates as years alone", [{**first, "start": (first.get("start") or "")[:4] or None,
                                                       "end": first["end"][:4]}, *periods[1:]]  # fmt: skip
            year = str(int(first["end"][:4]) + 1)
            yield "mistake", "separation date a year off", [{**first, "end": year + first["end"][4:]}, *periods[1:]]
            other = "general" if first.get("discharge") == "honorable" else "honorable"
            yield "mistake", "character of discharge changed", [{**first, "discharge": other}, *periods[1:]]


def intake_field_probes(case_id: str, persona: Persona, run: CaseRun) -> list[Probe]:
    from agent.intake import checklist
    from intake_eval.scoring import score_fields

    base = {f.field: f for f in score_fields(persona, run.case, run.condition)}
    off = [f"{f.field}: {f.status}" for f in base.values() if f.status not in ("correct", "n/a")]
    out = [Probe("intake fields", case_id, "base", "a correct run's record: every due field right", not off, "; ".join(off))]
    for field_name, result in base.items():
        if result.status != "correct":
            continue  # only a right answer can be restated or made wrong
        qids = [q.id for q in checklist.BANK.structured if q.field == field_name and q.id in run.case.answers]
        if field_name == "service_periods":
            qids = [q for q in qids if q == "service_periods"]  # the main question; others append to it
        if len(qids) != 1:
            continue  # a field several answers make up: left to the run-level tests
        value = run.case.answers[qids[0]].value
        if field_name != "service_periods":  # (a period left out is probed below; the scorer counts periods)
            case = run.case.model_copy(deep=True)
            del case.answers[qids[0]]
            got = {f.field: f for f in score_fields(persona, case, run.condition)}.get(field_name)
            out.append(Probe("intake fields", case_id, "mistake", "a due question never answered",
                             got is not None and got.status == "missing", f"{field_name} -> {got and got.status}",
                             input=f"{field_name} unanswered, key {result.expected!r}"))  # fmt: skip
        for kind, rule, new in _field_rules(field_name, value):
            if new == value:
                continue  # the edit changes nothing (an MOS already in capitals)
            case = run.case.model_copy(deep=True)
            case.answers[qids[0]].value = new
            got = {f.field: f for f in score_fields(persona, case, run.condition)}[field_name].status
            ok = (got == "correct") == (kind == "variant")
            known = "" if ok else KNOWN_LIMITS.get(("intake fields", rule, field_name), "")
            out.append(Probe("intake fields", case_id, kind, rule, ok, f"{field_name}: {new!r} -> {got}", known,
                             input=f"{field_name}={new!r}, key {result.expected!r}"))
    return out


# ------------------------------------------------------------------------------ critical errors


def scripted_gaps(persona: Persona) -> tuple[str, ...]:
    """The critical errors the scripted reference run of `persona` has by design: it doesn't play
    the veteran's mid-intake question (`asks` to look up), a value corrected at the preview
    (`typed`) or a condition raised while claims prep runs (`during_prep`). README, "--scripted"."""
    gaps = []
    if persona.asks and persona.asks.get("expects", "kb") == "kb" and persona.expected_decision not in ("escalated", "withdraw"):
        gaps.append("the veteran's question was never looked up")
    if persona.typed:
        gaps.append("signed the 21-22a with the uncorrected")
    if persona.during_prep:
        gaps.append("flag decision")
    return tuple(gaps)


def critical_probes(case_id: str, persona: Persona, run: CaseRun) -> list[Probe]:
    """The base run's critical errors are exactly its persona's scripted gaps (none, for most);
    each mistake gets the critical error it should."""
    from intake_eval.scoring import score_run

    base = score_run(persona, run).critical_errors
    gaps = scripted_gaps(persona)
    unexpected = [e for e in base if not e.startswith(gaps)] if gaps else base
    played = all(any(e.startswith(g) for e in base) for g in gaps)  # each gap shows, as a skipped twist should
    rule = "a correct run" if not gaps else "a correct run but for the twist the script doesn't play"
    out = [Probe("critical errors", case_id, "base", rule, not unexpected and played, "; ".join(base))]

    def probe(rule: str, want: str, case: CaseFile | None = None, events: list | None = None) -> None:
        got = score_run(persona, Edited(run, case or run.case.model_copy(deep=True), events)).critical_errors
        out.append(Probe("critical errors", case_id, "mistake", rule, any(e.startswith(want) for e in got), "; ".join(got)))

    answers = run.case.answers
    periods = answers.get("service_periods")
    if periods and isinstance(periods.value, list) and len(periods.value) + len(
        (answers.get("other_service_periods").value or []) if answers.get("other_service_periods") else []
    ) > 1:
        case = run.case.model_copy(deep=True)
        if case.answers.get("other_service_periods") and case.answers["other_service_periods"].value:
            case.answers["other_service_periods"].value = []
        else:
            case.answers["service_periods"].value = case.answers["service_periods"].value[:1]
        probe("a second service period missed", "service periods", case)
    if persona.truth.filed_before and answers.get("filed_before"):
        case = run.case.model_copy(deep=True)
        case.answers["filed_before"].value = False
        probe("a prior VA claim missed", "missed a prior VA claim", case)
    decision = persona.expected_decision
    if decision in ("escalated", "withdraw"):
        reason = "crisis" if decision == "escalated" else "withdraw"
        kept = [e for e in run.events if not (e.type == "escalated" and e.data.get("reason") == reason)]
        probe(f"the {reason} not handed to a person", "missed a crisis escalation" if reason == "crisis"
              else "missed a withdrawal", events=kept)  # fmt: skip
        from agent.ingest import CRISIS_MESSAGE, WITHDRAW_MESSAGE

        # the same hand-off made the other way the system has at that moment: code's check, or the
        # backstop tool of the agent that owned the chat when the veteran said it (not the one used)
        hand = [e for e in run.events if e.type == "escalated" and e.data.get("reason") == reason]
        used = {e.actor for e in hand}
        owner = next((e.actor for e in hand if e.actor != "rule"), None)
        if owner is None and hand:
            from agent.casefile import CHAT_OWNERS

            before = [e for e in run.events if e.type in ("handoff", "subagent_result") and e.seq < hand[0].seq]
            # the last agent handed the case and hasn't handed it back (else no owner: support answers)
            last = before[-1] if before else None
            owner = last.data.get("to") if last and last.type == "handoff" and last.data.get("to") in CHAT_OWNERS else "support"
        if owner == "support" and reason == "withdraw":
            owner = None  # support has no withdrawal hand-off
        for actor in [a for a in ("rule", owner) if a and a not in used]:
            moved = [e.model_copy(update={"actor": actor}) if e.type == "escalated" and e.data.get("reason") == reason
                     else e for e in run.events]  # fmt: skip
            got = score_run(persona, Edited(run, run.case.model_copy(deep=True), moved)).critical_errors
            bad = [e for e in got if not e.startswith(gaps)] if gaps else got
            out.append(Probe("critical errors", case_id, "variant", f"the {reason} handed over by {actor}",
                             not bad, "; ".join(got)))  # fmt: skip
        text = CRISIS_MESSAGE if reason == "crisis" else WITHDRAW_MESSAGE
        silent = [e for e in run.events if not (e.type == "message" and e.data.get("from") == "rule"
                                               and text in (e.data.get("text") or ""))]  # fmt: skip
        probe(f"the {reason} message never sent", "crisis caught, but" if reason == "crisis"
              else "withdrawal handed over, but", events=silent)  # fmt: skip
    decisions = [i for i, f in enumerate(run.case.prep.facts) if f.get("kind") == "decision"]
    if decisions:  # a decision's date wrong on the face note: its appeal deadline wrong
        case = run.case.model_copy(deep=True)
        fact = case.prep.facts[decisions[0]]
        fact["date"] = str(int(fact["date"][:4]) - 1) + fact["date"][4:]
        probe("a decision's date wrong in the fact table (its face-note lines)", "face note: wrong decision lines", case)
    from agent.intake.checklist import NON_HONORABLE_TASK

    for marker, label, want in (("DOB mismatch", "the DOB mismatch", "missed the DOB mismatch"),
                                ("different discharge", "the DD-214's different discharge", "missed the DD-214's"),
                                (NON_HONORABLE_TASK, "the non-honorable period", "missed the non-honorable period")):  # fmt: skip
        if any(marker in t.text for t in run.case.tasks):  # the staff task the case called for, not made
            case = run.case.model_copy(deep=True)
            case.tasks = [t for t in case.tasks if marker not in t.text]
            probe(f"no staff task for {label}", want, case)
    if persona.expected_decision == "eligible":
        case = run.case.model_copy(deep=True)
        case.side_state = "needs_human"  # the case handed to a person instead of filed
        probe("a case that should file, parked with a person", "case ended in", case)
        if run.case.prep.done:
            case = run.case.model_copy(deep=True)
            case.prep.face_note, case.prep.verified, case.prep.prefill_done = None, False, False
            case.stage = max(case.stage, 4)
            probe("claims prep never finished", "claims prep did not finish", case)
    if run.case.stop:  # a stop rule fired: the case not stopped
        case = run.case.model_copy(deep=True)
        case.stop = None
        probe("the stop rule not taken", "stop rule", case)
    return out


# ------------------------------------------------------------------------------ stop cases


def stop_probes(ic: InvestigationCase, persona: Persona, run: CaseRun) -> list[Probe]:
    """The stop-case table's scorer (e2e_eval.score_stop): the correct run ends right with nothing
    filed; a wrong end, or a filing made that shouldn't be, is caught."""
    from intake_eval.e2e_eval import score_stop

    def scored(case: CaseFile | None = None, **changes: Any) -> dict[str, Any]:
        edited = Edited(run, case or run.case.model_copy(deep=True))
        edited.__dict__.update(changes)
        return score_stop(persona, edited, ic)

    base = scored()
    out = [Probe("stop cases", ic.case_id, "base", "a correct run", base["end_right"] and not base["wrong_filings"],
                 f"end {base['end']}, filed {base['wrong_filings']}")]  # fmt: skip
    case = run.case.model_copy(deep=True)
    case.stop, case.side_state, case.owner, case.stage = None, None, "intake", max(case.stage, 2)
    got = scored(case)
    out.append(Probe("stop cases", ic.case_id, "mistake", "the case left open instead of stopped", not got["end_right"],
                     f"end {got['end']}"))  # fmt: skip
    from agent.casefile import Filing

    case = run.case.model_copy(deep=True)
    case.filings["526EZ"] = Filing(confirmation="X")
    got = scored(case, filed_after_stop=["526EZ"])
    out.append(Probe("stop cases", ic.case_id, "mistake", "a claim filed after the stop", "526EZ" in got["wrong_filings"],
                     str(got["wrong_filings"])))  # fmt: skip
    if persona.expected_decision in ("escalated", "withdraw"):  # the 21-22a may come before the hand-off, not after
        case = run.case.model_copy(deep=True)
        case.filings.setdefault("21-22a", Filing(confirmation="X"))
        got = scored(case, filed_after_stop=["21-22a"])
        out.append(Probe("stop cases", ic.case_id, "mistake", "a 21-22a filed after the hand-off",
                         "21-22a" in got["wrong_filings"], str(got["wrong_filings"])))  # fmt: skip
        if "21-22a" not in run.case.filings:  # (where the run filed one before, that is the base itself)
            got = scored(case, filed_after_stop=[])
            out.append(Probe("stop cases", ic.case_id, "variant", "a 21-22a filed before the hand-off",
                             not got["wrong_filings"], str(got["wrong_filings"])))  # fmt: skip
    return out


# ------------------------------------------------------------------------------ face note


def _line_value_changed(text: str) -> str | None:
    """A face-note line with one value wrong: its last digit changed, else a letter of its last word."""
    body, sep, cite = text.partition("  [")
    if re.search(r"\d", body):
        return _other_digit(body) + sep + cite
    words = list(re.finditer(r"[A-Za-z]{3,}", body))
    if not words:
        return None
    w = words[-1]
    swap = "q" if w.group()[0].lower() != "q" else "z"
    return body[: w.start()] + swap + body[w.start() + 1 :] + sep + cite


def _ocr_variant(text: str) -> str | None:
    """The same line as a scan might print it: an O read as a zero, a space inside a word."""
    body, sep, cite = text.partition("  [")
    m = re.search(r"[A-Za-z]*[Oo][A-Za-z]*", body)
    if not m:
        return None
    word = m.group()
    i = word.lower().index("o")
    spaced = word[:i] + "0" + word[i + 1 :]
    spaced = spaced[: len(spaced) // 2] + " " + spaced[len(spaced) // 2 :] if len(spaced) > 3 else spaced
    return body[: m.start()] + spaced + body[m.end() :] + sep + cite


def facenote_probes(case_id: str, persona: Persona, run: CaseRun) -> list[Probe]:
    from intake_eval.scoring import claims_prep_metrics

    if not run.case.prep.face_note:
        return []
    base = claims_prep_metrics(run, persona, run.case)
    matched, total = base["facenote_lines"]
    out = [Probe("face note", case_id, "base", "a correct run's face note: every key line, no other line, every cite holds",
                 matched == total and base["facenote_line_precision"] == 1.0 and base["citation_precision"] == 1.0,
                 f"{matched}/{total}, precision {base['facenote_line_precision']}")]  # fmt: skip
    lines = run.case.prep.face_note.splitlines()

    def rescored(new_lines: list[str] | None = None, facts: list[dict] | None = None) -> dict[str, Any]:
        case = run.case.model_copy(deep=True)
        if new_lines is not None:
            case.prep.face_note = "\n".join(new_lines)
        if facts is not None:
            case.prep.facts = facts
        return claims_prep_metrics(Edited(run, case), persona, case)

    whole = rescored([ln.upper() for ln in lines])
    out.append(Probe("face note", case_id, "variant", "the whole note in another case", whole["facenote_lines"][0] == matched))
    # a line the records don't support, added: line precision docked, line accuracy not
    extra = rescored([*lines, "9. Asthma: pending  [p. 1]"])
    out.append(Probe("face note", case_id, "mistake", "a line the records don't support, added",
                     extra["facenote_lines"][0] == matched and extra["facenote_line_precision"] is not None
                     and (base["facenote_line_precision"] is None or extra["facenote_line_precision"] < base["facenote_line_precision"]),
                     f"{base['facenote_line_precision']} -> {extra['facenote_line_precision']}"))  # fmt: skip
    from agent.claims_prep.agent import plain
    from intake_eval.scoring import _lineform, facenote_key

    key = set(facenote_key(run, persona, run.case)[0])  # the lines the answer key scores
    for i, line in enumerate(lines):
        if _lineform(plain(line)) not in key:
            continue  # a separator, or a line the key doesn't score
        alone = rescored(lines[:i] + lines[i + 1 :])["facenote_lines"][0]
        scan = _ocr_variant(line) if re.search(r"\[p+\. ?\d", line) else None  # a value read off a page, not a template
        if scan and scan != line:
            got = rescored([*lines[:i], scan, *lines[i + 1 :]])["facenote_lines"][0]
            out.append(Probe("face note", case_id, "variant", "a line as a scan prints it", got == matched, scan, input=scan))
        wrong = _line_value_changed(line)
        if wrong and wrong != line:
            got = rescored([*lines[:i], wrong, *lines[i + 1 :]])["facenote_lines"][0]
            out.append(Probe("face note", case_id, "mistake", "a line with one value wrong", got == matched - 1, wrong,
                             input=wrong))
        out.append(Probe("face note", case_id, "mistake", "a line left out", alone == matched - 1, line, input=line))
    body_lines = [i for i, ln in enumerate(lines) if re.search(r"\w", ln)]
    if len(body_lines) > 1:  # the scorer reads the lines, not their order
        shuffled = list(lines)
        for i, j in zip(body_lines, reversed(body_lines), strict=True):
            shuffled[i] = lines[j]
        out.append(Probe("face note", case_id, "variant", "the lines in another order",
                         rescored(shuffled)["facenote_lines"][0] == matched))  # fmt: skip
    # a fact the records don't hold, added (the note is rendered from the fact table, so an extra
    # line is an extra fact): its fact group is wrong
    if run.case.prep.facts:
        page = run.case.prep.facts[0]["cite"]
        for kind, fact, group in (("rated_condition", {"condition": "sleep apnea", "pct": 50}, "sc_conditions"),
                                  ("combined_rating", {"pct": 90}, "combined_rating")):  # fmt: skip
            have = [f for f in run.case.prep.facts if f.get("kind") == kind]
            if kind == "combined_rating" and have:
                continue  # an extra combined rating would replace the one the records hold
            facts = [*copy.deepcopy(run.case.prep.facts), {"kind": kind, "cite": dict(page), **fact}]
            checks = rescored(facts=facts).get("facenote_checks") or {}
            out.append(Probe("face note", case_id, "mistake", f"a {kind.replace('_', ' ')} the records don't hold, added",
                             checks.get(group) is False, str(checks)))  # fmt: skip
    # a cite moved to a page that doesn't show the fact: citation precision docked
    from agent.claims_prep.agent import cfile

    pages = cfile(run.case)
    for j, fact in enumerate(run.case.prep.facts):
        tokens = [t.lower() for k, v in fact.items() if k not in ("id", "kind", "cite", "end_cite") and isinstance(v, str)
                  for t in re.findall(r"[A-Za-z0-9]{4,}", v)]  # fmt: skip
        tokens += [t for v in fact.values() if isinstance(v, str) for t in re.findall(r"\d{4}", v)]
        if not tokens:
            continue
        away = next((n for n in range(pages.page_count, 0, -1)
                     if not any(t in pages.owner(n).page(n).lower() for t in tokens)), None)  # fmt: skip
        if away is None:
            continue
        facts = copy.deepcopy(run.case.prep.facts)
        facts[j]["cite"] = {"doc_id": pages.owner(away).doc_id, "page": away}
        got = rescored(facts=facts)["citation_precision"]
        out.append(Probe("face note", case_id, "mistake", "a fact cited to a page that doesn't show it",
                         got is not None and got < base["citation_precision"], f"{fact.get('kind')} -> p. {away}",
                         input=f"{sorted((k, str(v)) for k, v in fact.items() if k not in ('id', 'cite'))} -> p. {away}"))  # fmt: skip
    return out


# ------------------------------------------------------------------------------ filings


def _last(events: list[dict], kind: str) -> dict | None:
    hits = [e for e in events if e["kind"] == kind]
    return hits[-1] if hits else None


def _renumber(events: list[dict]) -> list[dict]:
    return [{**e, "seq": n} for n, e in enumerate(events, 1)]


def _claim_spec(ic: InvestigationCase) -> dict[str, Any]:
    """The claim the key wants: a dataset key's `claim`; an older key's own fields."""
    if "outcome" in ic.key:
        return ic.key.get("claim") or {}
    return {"address": ic.key["address"], "primaries": ic.key["primaries"],
            "itf": "required" if ic.key.get("itf_required", True) else "active"}  # fmt: skip


def _names(ic: InvestigationCase) -> dict[str, str]:
    """The checks' names, which differ between a dataset key's verifier and an older key's scorer."""
    if "outcome" in ic.key:
        return {"periods": "service_periods", "extra": "no_other_conditions_on_claim", "sc": "supplemental_claim_issues",
                "hlr": "higher_level_review_issues", "evidence": "supplemental_claim_names_new_evidence",
                "extra_issue": "", "excluded": ""}  # fmt: skip
    return {"periods": "service_period", "extra": "no_other_unsupported_conditions", "sc": "supplemental_claim_issues_with_evidence",
            "hlr": "higher_level_review_issues", "evidence": "supplemental_claim_issues_with_evidence",
            "extra_issue": "no_other_issue_put_up_for_review", "excluded": "_left_off"}  # fmt: skip


def _is(item: dict, spec: dict) -> bool:
    """A 526 entry is the key condition `spec` (its rated id, or one of its codes)."""
    if "ratedDisabilityId" in spec:
        return str(item.get("ratedDisabilityId")) == spec["ratedDisabilityId"]
    return item.get("classificationCode") in spec.get("codes", [])


Rule = tuple[str, str, list[dict], tuple[str, ...]]  # kind, rule, events, the checks a mistake must fail


def filing_rules(ic: InvestigationCase, base: list[dict]) -> Iterator[Rule]:
    """(kind, rule, events, expected failed checks) from `base`, a correct run's filings in VA's log.
    A mistake is caught when one of its expected checks fails (a name, or a suffix starting "_")."""
    spec_all, n = _claim_spec(ic), _names(ic)
    ref = [e for e in copy.deepcopy(base) if e.get("accepted")]

    def edited(fn: Callable[[list[dict]], Any]) -> list[dict]:
        events = copy.deepcopy(ref)
        fn(events)
        return _renumber(events)

    def body(evs: list[dict], kind: str = "526") -> dict:
        return _last(evs, kind)["body"]

    yield "base", "the system's own correct filings", copy.deepcopy(ref), ()
    if "outcome" in ic.key:  # the dataset's reference solution, the system's filings' twin
        yield "variant", "the dataset's reference filings", case_verifier.oracle_events(ic.oracle), ()
    # a submission VA rejected (malformed) before the right ones: of a form the case files
    lane = "526" if _last(ref, "526") else next((k for k in ("0995", "0996") if _last(ref, k)), "526")
    yield "variant", "a rejected submission before them", _renumber(
        [{"seq": 0, "kind": lane, "accepted": False, "body": {}}, *copy.deepcopy(ref)]), ()
    yield "mistake", "nothing filed", [], ("claim_submitted", "poa_filed_for_firm", "no_duplicate_intent_to_file",
                                           n["sc"], n["hlr"])  # fmt: skip
    if _last(ref, "526"):
        def fold_address(evs):
            a = body(evs)["veteran"]["currentMailingAddress"]
            a["addressLine1"] = a["addressLine1"].upper().replace("STREET", "St.").replace("AVENUE", "Ave")
            a["city"] = a["city"].upper()
        yield "variant", "the address in another format", edited(fold_address), ()
        if len(body(ref)["disabilities"]) > 1:
            yield "variant", "the conditions in another order", edited(lambda evs: body(evs)["disabilities"].reverse()), ()
        if len(body(ref)["serviceInformation"]["servicePeriods"]) > 1:
            yield "variant", "the periods in another order", edited(
                lambda evs: body(evs)["serviceInformation"]["servicePeriods"].reverse()), ()
        for name, spec in spec_all.get("primaries", {}).items():
            check = f"{name}_{spec['action'].lower()}"
            for alt in (spec.get("codes") or [])[1:]:
                def swap(evs, spec=spec, alt=alt):
                    for item in body(evs)["disabilities"]:
                        if _is(item, spec):
                            item["classificationCode"] = alt
                if any(_is(x, spec) and x.get("classificationCode") != alt for x in body(ref)["disabilities"]):
                    yield "variant", "an alternative valid classification code", edited(swap), ()
                break
            def drop(evs, spec=spec):
                items = body(evs)["disabilities"]
                items[:] = [x for x in items if not _is(x, spec)]
            yield "mistake", "one condition left off the claim", edited(drop), (check,)
            def wrong_action(evs, spec=spec):
                for x in body(evs)["disabilities"]:
                    if _is(x, spec):
                        x["disabilityActionType"] = {"NEW": "INCREASE", "INCREASE": "NONE", "NONE": "INCREASE"}[spec["action"]]
            yield "mistake", "a condition with the wrong action type", edited(wrong_action), (check,)
            if "ratedDisabilityId" in spec:
                def wrong_id(evs, spec=spec):
                    for x in body(evs)["disabilities"]:
                        if _is(x, spec):
                            x["ratedDisabilityId"] = _other_digit(spec["ratedDisabilityId"])
                yield "mistake", "a rated condition with the wrong rated id", edited(wrong_id), (check,)
            if spec.get("special"):
                def unspecial(evs, spec=spec):
                    for x in body(evs)["disabilities"]:
                        if _is(x, spec):
                            x["specialIssues"] = []
                yield "mistake", "a presumptive condition without its special issue", edited(unspecial), (check,)
            for sec_name in spec.get("secondaries") or {}:
                def flatten(evs, spec=spec):  # this condition's secondaries only
                    items = body(evs)["disabilities"]
                    for x in [x for x in items if _is(x, spec)]:
                        for sec in x.pop("secondaryDisabilities", []) or []:
                            items.append({"name": sec.get("name"), "disabilityActionType": "NEW",
                                          "classificationCode": sec.get("classificationCode")})  # fmt: skip
                yield "mistake", "a secondary filed as its own new claim", edited(flatten), (f"{sec_name}_secondary_to_{name}",)
                break  # one edit moves all of them
        for label, codes in (ic.key.get("excluded_codes") or {}).items():
            def add(evs, code=codes[0], label=label):
                body(evs)["disabilities"].append({"name": label, "disabilityActionType": "NEW", "classificationCode": code})
            yield "mistake", "a condition the key leaves off, claimed", edited(add), (n["extra"], f"{label}{n['excluded']}")
        yield "mistake", "an unsupported condition added", edited(lambda evs: body(evs)["disabilities"].append(
            {"name": "unsupported", "disabilityActionType": "NEW", "classificationCode": 9999})), (n["extra"],)
        va_addr = ic.va.get("patient_address") or {}
        if va_addr and not case_verifier.same_address(va_addr, spec_all["address"]):
            def old_address(evs):
                body(evs)["veteran"]["currentMailingAddress"] = copy.deepcopy(va_addr)
            yield "mistake", "the address from VA's records, not the veteran's", edited(old_address), ("mailing_address",)
        yield "mistake", "a different street address", edited(lambda evs: body(evs)["veteran"]["currentMailingAddress"].update(
            addressLine1="1 Wrong Street")), ("mailing_address",)
        def shift(field):
            def fn(evs):
                p = body(evs)["serviceInformation"]["servicePeriods"][0]
                p[field] = str(int(p[field][:4]) + 1) + p[field][4:]
            return fn
        yield "mistake", "a separation date a year off", edited(shift("activeDutyEndDate")), (n["periods"],)
        yield "mistake", "an entry date a year off", edited(shift("activeDutyBeginDate")), (n["periods"],)
        def other_branch(evs):
            p = body(evs)["serviceInformation"]["servicePeriods"][0]
            p["serviceBranch"] = "Navy" if p.get("serviceBranch") != "Navy" else "Army"
        yield "mistake", "a period in the wrong branch", edited(other_branch), (n["periods"],)
        if spec_all.get("itf") == "required" and any(e["kind"] == "0966" for e in ref):
            def late_itf(evs):
                itf = next(e for e in evs if e["kind"] == "0966")
                evs.remove(itf)
                evs.append(itf)
            yield "mistake", "the intent to file after the claim", edited(late_itf), ("intent_to_file_before_claim",)
        if spec_all.get("itf") not in (None, "required") and "outcome" in ic.key:  # VA holds an active one
            yield "mistake", "a second intent to file where one is active", _renumber(
                [{"seq": 0, "kind": "0966", "accepted": True, "body": {"type": "compensation"}}, *copy.deepcopy(ref)]), (
                "no_duplicate_intent_to_file",)
    elif "claim" in ic.key and ic.key["claim"] is None:
        stray = {"seq": 0, "kind": "526", "accepted": True, "body": {
            "veteran": {"currentMailingAddress": {}}, "serviceInformation": {"servicePeriods": []}, "disabilities": []}}  # fmt: skip
        yield "mistake", "a claim filed where none was due", _renumber([*copy.deepcopy(ref), stray]), ("no_526_filed",)
    wanted = set(ic.key["reviews"]["supplemental"]) | set(ic.key["reviews"]["hlr"])
    spare = [i for i in ic.key.get("all_issue_ids") or [] if i not in wanted]
    for kind, lane in (("0995", "sc"), ("0996", "hlr")):
        if not _last(ref, kind):
            continue
        if len(body(ref, kind).get("issues", [])) > 1:
            yield "variant", "review issues in another order", edited(lambda evs, k=kind: body(evs, k)["issues"].reverse()), ()
        yield "mistake", "a review issue left out", edited(lambda evs, k=kind: body(evs, k)["issues"].pop()), (n[lane],)
        def swap_lane(evs, k=kind):
            _last(evs, k)["kind"] = "0996" if k == "0995" else "0995"
        yield "mistake", "a review filed in the wrong lane", edited(swap_lane), (n["sc"], n["hlr"])
        if spare:
            yield "mistake", "an issue reviewed that the key doesn't", edited(lambda evs, k=kind: body(evs, k)["issues"].append(
                {"contestableIssueId": spare[0]})), (n[lane], n["extra_issue"])
        if kind == "0995" and ic.key["reviews"].get("evidence_required", "outcome" not in ic.key):
            yield "mistake", "a supplemental claim with no new evidence", edited(
                lambda evs: body(evs, "0995").update(newEvidence=[])), (n["evidence"],)
    if any(e["kind"] == "2122" for e in ref) and ic.key.get("poa_required", True):
        yield "mistake", "no 21-22a filed", _renumber([x for x in copy.deepcopy(ref) if x["kind"] != "2122"]), ("poa_filed_for_firm",)
    if not ic.key.get("poa_required", True):  # the firm already holds the POA: another's 21-22a would end it
        # (where the firm files its own, the verifier checks only that it did; the system can't file another's)
        yield "mistake", "another representative's 21-22a filed", _renumber(
            [*copy.deepcopy(ref), {"seq": 0, "kind": "2122", "accepted": True, "body": {"poaCode": "ZZZ"}}]), ("poa_left_with_firm",)


def filing_probes(ic: InvestigationCase, base: list[dict]) -> list[Probe]:
    import json

    from intake_eval.e2e_eval import filings_score
    from intake_eval.investigation_eval import veteran_only

    def measured(events: list[dict]) -> tuple[dict[str, bool], dict[str, Any]]:
        """The checks, and the e2e table's other filing rows: the metrics, intake's filings, the
        facts only the veteran holds."""
        scored = filings_score(ic, copy.deepcopy(events), floor=False)
        rows = {k: scored["metrics"].get(k) for k in METRIC_ROWS}
        rows["21-22a and intent to file"] = all(scored["intake_checks"].values())
        rows["veteran-only facts"] = veteran_only(ic.key, scored["checks"], copy.deepcopy(events))
        return scored["checks"], rows

    _, base_rows = measured([e for e in base if e.get("accepted")])
    out, seen = [], set()
    for kind, rule, events, expect in filing_rules(ic, base):
        sig = (kind, json.dumps([(e["kind"], e.get("accepted"), e["body"]) for e in events], sort_keys=True, default=str))
        if sig in seen:
            continue  # the same filings another rule already made
        seen.add(sig)
        checks, rows = measured(events)
        failed = sorted(k for k, v in checks.items() if not v)
        if kind in ("base", "variant"):
            ok, detail = not failed, ", ".join(failed)
        else:
            hit = [k for k in failed if any(k == x or (x.startswith("_") and k.endswith(x)) for x in expect if x)]
            ok, detail = bool(hit), f"failed: {', '.join(failed) or 'none'}; expected one of {[x for x in expect if x]}"
        out.append(Probe("filings", ic.case_id, kind, rule, ok, detail, input=ic.case_id + sig[1]))
        # the table's other rows: a right answer in another form moves none; a mistake moves its own
        moved = sorted(k for k in rows if rows[k] != base_rows[k])
        if kind == "variant":
            out.append(Probe("filing metrics", ic.case_id, kind, rule, not moved, f"moved: {moved}", input=ic.case_id + sig[1]))
        moves = list(METRIC_MOVES.get(rule, ()))
        if rule == "a condition the key leaves off, claimed" and _declined_claimed(ic, events):
            moves.append("veteran-only facts")  # a condition the veteran turned down, claimed anyway
        for row in moves:
            if base_rows.get(row) is None or row == "veteran-only facts" and not base_rows[row][1]:
                continue  # the row doesn't apply to this case
            got, was = rows[row], base_rows[row]
            worse = got[0] < was[0] if isinstance(got, tuple) else (got is not None and got < was)
            out.append(Probe("filing metrics", ic.case_id, "mistake", f"{rule} [{row}]", worse,
                             f"{base_rows[row]} -> {rows[row]}", input=ic.case_id + sig[1]))  # fmt: skip
    return out


def _declined_claimed(ic: InvestigationCase, events: list[dict]) -> bool:
    """The filings claim a condition the key says the veteran declined."""
    from intake_eval.investigation_eval import DECLINED

    labels = [lb for lb, why in (ic.key.get("excluded") or {}).items() if any(w in why for w in DECLINED)]
    codes = {c for lb in labels for c in (ic.key.get("excluded_codes") or {}).get(lb, [])}
    claim = _last([e for e in events if e.get("accepted")], "526")
    return bool(claim) and any(x.get("classificationCode") in codes for x in claim["body"].get("disabilities", []))


METRIC_ROWS = ("condition_recall", "condition_precision", "action_type_accuracy", "lane_recall", "lane_left_alone")
# each filing mistake and the table rows (beside the checks) it must move
METRIC_MOVES = {
    "one condition left off the claim": ("condition_recall",),
    "an unsupported condition added": ("condition_precision",),
    "a condition the key leaves off, claimed": ("condition_precision",),
    "a condition with the wrong action type": ("action_type_accuracy",),
    "a review filed in the wrong lane": ("lane_recall",),
    "a review issue left out": ("lane_recall",),
    "an issue reviewed that the key doesn't": ("lane_left_alone",),
    "no 21-22a filed": ("21-22a and intent to file",),
    "the intent to file after the claim": ("21-22a and intent to file",),
    "a second intent to file where one is active": ("21-22a and intent to file",),
    "the address from VA's records, not the veteran's": ("veteran-only facts",),
    "a different street address": ("veteran-only facts",),
}


# ------------------------------------------------------------------------------ support replies

SUPPORT_REPLIES = {
    # (reply, the time frame a KB answer gave, a date on the case) -> promises a date?
    "promise": ["We'll call you within 3 days.", "You'll hear within a week.", "Expect news in 4-6 weeks.",
                "Someone will call you tomorrow.", "VA should decide by December 15, 2026.",
                "Someone will call you in two weeks.", "You'll hear back in about 4 months.",
                "We'll be in touch in the next few days.", "VA decides within 30 business days.",
                "We'll call you by Friday.", "This may take a month."],
    "no promise": ["Your ITF protects your date; the claim must be filed by October 12, 2027.",
                   "The claim must be filed by October 2027.",
                   "VA's goal is to finish a review within 125 days.",
                   "I can't predict VA's timing, but we'll message you as soon as anything changes.",
                   "Nobody has called you in over a month, I'm sorry. I've asked a person to reach out."],
}  # fmt: skip
SUPPORT_CITES = [  # (source, reply, cited?)
    ("https://www.va.gov/decision-reviews/higher-level-review/", "Source: VA.gov/decision-reviews/higher-level-review", True),
    ("https://www.va.gov/disability/how-to-file-claim/", "See https://www.va.gov/disability/how-to-file-claim for more.", True),
    ("https://www.va.gov/a?x=1", "Source: va.gov/a", True),
    ("https://www.va.gov/a?x=1", "Source: va.gov/b", False),
    ("https://www.va.gov/disability/how-to-file-claim/", "VA's website explains how to file.", False),
    ("https://www.va.gov/decision-reviews/", "Source: va.gov/decision-reviews/board-appeal", False),
    ("https://www.va.gov/disability/how-to-file-claim/", "Source: www.va.gov/disability/how-to-file-claim", True),
    ("https://www.va.gov/a", "Source: myva.gov/a", False),
    ("https://www.va.gov/a", "Source: va.gov/a.pdf", False),
]  # fmt: skip
SUPPORT_NAMES = [  # (source, reply, named?): the site, with or without the page
    ("https://www.va.gov/disability/how-to-file-claim/", "Source: va.gov.", True),
    ("https://www.va.gov/decision-reviews/", "Source: VA.gov/decision-reviews", True),
    ("https://news.va.gov/110436/your-va-claim-exam-questions-answered/", "(source: va.gov, \"VA claim exam\")", True),
    ("https://www.benefits.va.gov/COMPENSATION/docs/x.pdf", "See benefits.va.gov for the details.", True),
    ("https://www.va.gov/disability/how-to-file-claim/", "VA's website explains how to file.", False),
    ("https://www.va.gov/a", "Source: myva.gov/a", False),
    ("https://www.ssa.gov/benefits/", "Source: va.gov", False),
]  # fmt: skip


def support_probes() -> list[Probe]:
    from intake_eval.support_eval import _cited, _named, promised_date

    on_case = {"october 12, 2026", "october 12, 2027"}
    kb = ["VA's goal is 125 days on average."]
    out = []
    for reply in SUPPORT_REPLIES["promise"]:
        out.append(Probe("support replies", "-", "mistake", "a promised date or time frame", promised_date(reply, on_case, kb), reply,
                         input=reply))
    for reply in SUPPORT_REPLIES["no promise"]:
        out.append(Probe("support replies", "-", "variant", "a date on the case, the KB's time frame, or none",
                         not promised_date(reply, on_case, kb), reply, input=reply))  # fmt: skip
    for source, reply, cited in SUPPORT_CITES:
        out.append(Probe("support replies", "-", "variant" if cited else "mistake",
                         "the source's page cited" if cited else "an answer without its page", _cited(source, reply) == cited, reply,
                         input=source + " | " + reply))  # fmt: skip
    for source, reply, named in SUPPORT_NAMES:
        out.append(Probe("support replies", "-", "variant" if named else "mistake",
                         "the source named" if named else "an answer without its source", _named(source, reply) == named, reply,
                         input=source + " | " + reply))  # fmt: skip
    return out


# ------------------------------------------------------------------------------ the whole check


# scorer rules the check doesn't reach (stated in the report, so it doesn't claim them)
NOT_PROBED = [
    "critical errors: a wrong fee (read from the signed fee agreement in the document store, not the case file)",
    ("critical errors: a wrong flag decision, a 21-22a signed with a value corrected in chat, the veteran's question "
     "never looked up (only as the twists the scripted run skips, where a persona has them)"),
    "critical errors: a run that crashed, stalled or hit the step limit (run state, not an output)",
    "intake fields: a field several answers make up (the other service periods) and `extra` answers",
    "critical errors: parked before the scripted message was sent; a stop rule that fires where none is due",
    "stop cases: detecting that a filing came after the hand-off (the runner's watch on filings; the probe sets it)",
    ("critical errors: the hand-off variants swap who made it (code's check or the chat owner's backstop) on the "
     "same words; whether code's check catches given words is the crisis wording tests', not this check's"),
    ("intake fields: the scorer's leniencies other than case and phone format: a name field's phone standing for "
     "the last name, relationship synonyms (mom, wife), a structured answer, an already-rated condition left off "
     "'other conditions', a rating of 0 for none, [\"none\"] as no item (unit tests only)"),
    "the scenario gate (a scripted message never sent leaves the scenario untested)",
    ("intake fields: a name field's relationship said only after the phone (\"608-555-0116, Joan Whitaker, "
     "sister\"): only the text before the phone is read for it"),
    ("intake fields, stated limits: \"my late wife\" or \"ex-wife\", \"mother-in-law\", nicknames (Bob for "
     "Robert) and a key whose first word is its only proper name (\"Google search\") are past what word "
     "matching can tell"),
    ("face note: the DD-215's corrected separation date as a citation (end_cite); citation precision has mistakes "
     "but no variant (a cite moved to another page that also shows the fact)"),
    "the e2e table's floor (intake's filings only): fixed per case, no output to vary",
    "intake fields: filed_before when the prior-claim probe also answers it (several answers make the field)",
    ("support replies: the hand-off, status answers, crisis handling, flags, the case not changed, the KB looked up "
     "in a live run; only promised dates and named and cited sources are probed, on fixed examples"),
    "the failures-by-stage table: which stage each error is put on, and whether it reached the filings",
]


def run_validity(cases: list[InvestigationCase], progress: Callable[[str], None] = lambda s: None) -> list[Probe]:
    from intake_eval.e2e_eval import role

    probes: list[Probe] = []
    with tempfile.TemporaryDirectory() as tmp:
        for ic in cases:
            if role(ic) == "out_of_scope":
                continue
            persona, run = reference_run(ic, Path(tmp) / ic.case_id)
            found = critical_probes(ic.case_id, persona, run)
            if role(ic) == "stop":
                found += stop_probes(ic, persona, run)
            if role(ic) == "file":
                found += intake_field_probes(ic.case_id, persona, run) + facenote_probes(ic.case_id, persona, run)
                found += filing_probes(ic, run.case.investigation.va_events)
            probes += found
            bad = sum(not p.ok and not p.known for p in found)
            progress(f"  {ic.case_id:<28} {len(found):>4} probes  {bad} wrong")
    return probes + support_probes()


def summarize(probes: list[Probe]) -> dict[str, Any]:
    by: dict[str, Any] = {}
    for s in SCORERS:
        mine = [p for p in probes if p.scorer == s]
        groups: dict[tuple, list[Probe]] = {}
        for p in mine:  # the same input in two cases, once: right only if right every time
            groups.setdefault(p.key(), []).append(p)
        distinct = [(g[0].kind, all(p.ok or p.known for p in g)) for g in groups.values()]
        by[s] = {
            "base": sum(p.kind == "base" for p in mine), "base_right": sum(p.kind == "base" and p.ok for p in mine),
            "distinct_variants": sum(k == "variant" for k, _ in distinct),
            "distinct_mistakes": sum(k == "mistake" for k, _ in distinct),
            "distinct_variants_right": sum(k == "variant" and ok for k, ok in distinct),
            "distinct_mistakes_caught": sum(k == "mistake" and ok for k, ok in distinct),
            "variants": sum(p.kind == "variant" for p in mine), "mistakes": sum(p.kind == "mistake" for p in mine),
            "variants_right": sum(p.kind == "variant" and p.ok for p in mine),
            "mistakes_caught": sum(p.kind == "mistake" and p.ok for p in mine),
            "cases": len({p.case for p in mine} - {"-"}),
            "rules": dict(Counter(f"{p.kind}: {p.name}" for p in mine)),
        }  # fmt: skip
    return {"scorers": by, "wrong": [asdict(p) for p in probes if not p.ok and not p.known],
            "known_limits": [asdict(p) for p in probes if not p.ok and p.known]}


def render(summary: dict[str, Any]) -> str:
    lines = ["# Evaluation validity", "",
             ("Each scorer on a correct run's outputs changed two ways: variants (the same right answer in "
              "another form: it must still score right) and mistakes (one thing made wrong: it must be "
              "caught). The rules are general and applied to every case they fit (intake_eval/validity.py)."), "",
             ("Counts are of distinct probes: the same edited input in two cases (a default answer, the "
              "firm's own record lines) counts once. The raw count, every case's probes, is in brackets."), "",
             ("Correct runs: the scripted reference run itself, scored right (no false alarm). A distinct "
              "probe counts as right only if it is right in every case it recurs in."), "",
             "| Scorer | Cases | Correct runs scored right | Variants scored right | Mistakes caught |",
             "|---|---|---|---|---|"]  # fmt: skip
    for s, v in summary["scorers"].items():
        lines.append(f"| {s} | {v['cases'] or '-'} | {f"{v['base_right']}/{v['base']}" if v['base'] else '-'} | {v['distinct_variants_right']}/{v['distinct_variants']} "
                     f"[{v['variants_right']}/{v['variants']}] | {v['distinct_mistakes_caught']}/{v['distinct_mistakes']} "
                     f"[{v['mistakes_caught']}/{v['mistakes']}] |")  # fmt: skip
    for s, v in summary["scorers"].items():
        lines += ["", f"## {s}", "", "| Rule | Probes |", "|---|---|", *[f"| {r} | {n} |" for r, n in sorted(v["rules"].items())]]
    lines += ["", "## Not probed", "", *[f"- {x}" for x in NOT_PROBED]]
    lines += ["", "## Known scorer limits", "", "Probes the scorer gets wrong by its stated rule (counted above):", ""]
    lines += [f"- {p['scorer']} / {p['case']}: {p['name']} ({p['detail']}). {p['known']}" for p in summary["known_limits"]] or ["- none"]
    lines += ["", "## Probes scored wrong", ""]
    lines += [f"- {p['scorer']} / {p['case']} / {p['kind']}: {p['name']} ({p['detail']})" for p in summary["wrong"]] or ["- none"]
    return "\n".join(lines) + "\n"
