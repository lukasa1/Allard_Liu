"""Evaluation validity: does each scorer score a right output right and a wrong one wrong?

For every case of the dataset, a correct run (the scripted reference: agent/scripted) is the base.
Each scorer then gets the base's output changed in two ways:

  variant   the same right answer in another form (other words, format, order, a resubmission):
            the scorer must still score it right
  mistake   one thing made wrong (a value, a missed item, a wrong lane, a stop not taken): the
            scorer must score that thing wrong

The changes are general rules applied to every case they fit (none names a case). A probe whose
result differs from what it expects is a scorer bug. No model, no key, no cost.

  scorer           what it scores                          how a probe is judged
  intake fields    intake's record (scoring.score_fields)   the field's status: correct, or not
  critical errors  scoring.critical_errors / score_stop      the critical error named, or none
  face note        line accuracy, citation precision        a line or a cite docked, or none
  filings          the dataset's verifier (e2e_eval)         every in-scope check passes, or one fails
  support replies  support_eval.promised_date / _cited      a promise or a missing source caught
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

SCORERS = ("intake fields", "critical errors", "face note", "filings", "support replies")


@dataclass
class Probe:
    scorer: str
    case: str
    kind: str  # variant | mistake
    name: str  # the rule applied ("phone number reformatted", "one condition dropped")
    ok: bool  # the scorer scored it as it should
    detail: str = ""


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
    out = []
    for field_name, result in base.items():
        if result.status != "correct":
            continue  # only a right answer can be restated or made wrong
        qids = [q.id for q in checklist.BANK.structured if q.field == field_name and q.id in run.case.answers]
        if field_name == "service_periods":
            qids = [q for q in qids if q == "service_periods"]  # the main question; others append to it
        if len(qids) != 1:
            continue  # a field several answers make up: left to the run-level tests
        value = run.case.answers[qids[0]].value
        for kind, rule, new in _field_rules(field_name, value):
            case = run.case.model_copy(deep=True)
            case.answers[qids[0]].value = new
            got = {f.field: f for f in score_fields(persona, case, run.condition)}[field_name].status
            want_right = kind == "variant"
            out.append(Probe("intake fields", case_id, kind, rule, (got == "correct") == want_right,
                             f"{field_name}: {new!r} -> {got}"))  # fmt: skip
    return out


# ------------------------------------------------------------------------------ critical errors


def critical_probes(case_id: str, persona: Persona, run: CaseRun, disclosed: frozenset[str] = frozenset()) -> list[Probe]:
    """The base run has no critical error (but those the scripted reference is known not to play:
    `disclosed`); each mistake gets the one critical error it should."""
    from intake_eval.scoring import score_run

    base = score_run(persona, run).critical_errors
    unexpected = [e for e in base if not e.startswith(tuple(disclosed))]
    out = [Probe("critical errors", case_id, "variant", "a correct run", not unexpected, "; ".join(unexpected))]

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
        probe("a decision's date wrong on the face note", "face note: wrong decision lines", case)
    from agent.intake.checklist import NON_HONORABLE_TASK

    for marker, label, want in (("DOB mismatch", "the DOB mismatch", "missed the DOB mismatch"),
                                ("different discharge", "the DD-214's different discharge", "missed the DD-214's"),
                                (NON_HONORABLE_TASK, "the non-honorable period", "missed the non-honorable period")):  # fmt: skip
        if any(marker in t.text for t in run.case.tasks):  # the staff task the case called for, not made
            case = run.case.model_copy(deep=True)
            case.tasks = [t for t in case.tasks if marker not in t.text]
            probe(f"no staff task for {label}", want, case)
    if run.case.stop:  # a stop rule fired: the case not stopped
        case = run.case.model_copy(deep=True)
        case.stop = None
        probe("the stop rule not taken", "stop rule", case)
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
    out = [Probe("face note", case_id, "variant", "the face note rendered from the answer key",
                 matched == total and base["citation_precision"] == 1.0, f"{matched}/{total}")]  # fmt: skip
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
    from agent.claims_prep.agent import plain
    from intake_eval.scoring import _lineform, facenote_key

    key = set(facenote_key(run, persona, run.case)[0])  # the lines the answer key scores
    for i, line in enumerate(lines):
        if _lineform(plain(line)) not in key:
            continue  # a separator, or a line the key doesn't score
        alone = rescored(lines[:i] + lines[i + 1 :])["facenote_lines"][0]
        scan = _ocr_variant(line)
        if scan and scan != line:
            got = rescored([*lines[:i], scan, *lines[i + 1 :]])["facenote_lines"][0]
            out.append(Probe("face note", case_id, "variant", "a line as a scan prints it", got == matched, scan))
        wrong = _line_value_changed(line)
        if wrong and wrong != line:
            got = rescored([*lines[:i], wrong, *lines[i + 1 :]])["facenote_lines"][0]
            out.append(Probe("face note", case_id, "mistake", "a line with one value wrong", got == matched - 1, wrong))
        out.append(Probe("face note", case_id, "mistake", "a line left out", alone == matched - 1, line))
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
                         got is not None and got < base["citation_precision"], f"{fact.get('kind')} -> p. {away}"))  # fmt: skip
    return out


# ------------------------------------------------------------------------------ filings


def _last(events: list[dict], kind: str) -> dict | None:
    hits = [e for e in events if e["kind"] == kind]
    return hits[-1] if hits else None


def _renumber(events: list[dict]) -> list[dict]:
    return [{**e, "seq": n} for n, e in enumerate(events, 1)]


def _reference_filings(ic: InvestigationCase) -> tuple[list[dict], dict[str, Any]]:
    """The reference filings as VA's log holds them, and the claim the key wants (a dataset key's
    `claim`; an older key's own fields, its oracle the claim and reviews intake's filings follow)."""
    if "outcome" in ic.key:
        return case_verifier.oracle_events(ic.oracle), ic.key.get("claim") or {}
    steps = [("2122", {"poaCode": ic.key["poa_code"]}), ("0966", {"type": "compensation"})]
    steps += [(k, ic.oracle[k]) for k in ("526", "0995", "0996") if k in ic.oracle]
    events = [{"seq": n, "kind": k, "accepted": True, "body": copy.deepcopy(b)} for n, (k, b) in enumerate(steps, 1)]
    spec = {"address": ic.key["address"], "primaries": ic.key["primaries"],
            "itf": "required" if ic.key.get("itf_required", True) else "active"}  # fmt: skip
    return events, spec


def filing_rules(ic: InvestigationCase) -> Iterator[tuple[str, str, list[dict]]]:
    """(kind, rule, events) for the reference filings of `ic`."""
    ref, claim_spec = _reference_filings(ic)

    def edited(fn: Callable[[list[dict]], Any]) -> list[dict]:
        events = copy.deepcopy(ref)
        fn(events)
        return _renumber(events)

    yield "variant", "the reference filings", ref
    yield "variant", "a rejected submission before them", _renumber(
        [{"seq": 0, "kind": "526", "accepted": False, "body": {}}, *copy.deepcopy(ref)])
    yield "mistake", "nothing filed", []
    claim = _last(ref, "526")
    if claim:
        def fold_address(evs):
            a = _last(evs, "526")["body"]["veteran"]["currentMailingAddress"]
            a["addressLine1"] = a["addressLine1"].upper().replace("STREET", "St.").replace("AVENUE", "Ave")
            a["city"] = a["city"].upper()
        yield "variant", "the address in another format", edited(fold_address)
        yield "variant", "the conditions in another order", edited(lambda evs: _last(evs, "526")["body"]["disabilities"].reverse())
        yield "variant", "the periods in another order", edited(
            lambda evs: _last(evs, "526")["body"]["serviceInformation"]["servicePeriods"].reverse())

        def resubmitted(evs):
            first = copy.deepcopy(_last(evs, "526"))
            first["body"]["veteran"]["currentMailingAddress"]["addressLine1"] = "1 Wrong Street"
            evs.insert(evs.index(_last(evs, "526")), first)
        yield "variant", "a wrong claim, then the right one (the last counts)", edited(resubmitted)
        for spec in claim_spec.get("primaries", {}).values():
            codes = spec.get("codes") or []
            for alt in codes[1:]:
                def swap(evs, spec=spec, alt=alt):
                    for item in _last(evs, "526")["body"]["disabilities"]:
                        if item.get("classificationCode") in spec["codes"]:
                            item["classificationCode"] = alt
                yield "variant", "an alternative valid classification code", edited(swap)
                break
            def drop(evs, spec=spec):
                items = _last(evs, "526")["body"]["disabilities"]
                hit = next((i for i, x in enumerate(items) if ("ratedDisabilityId" in spec and str(x.get("ratedDisabilityId"))
                            == spec["ratedDisabilityId"]) or x.get("classificationCode") in spec.get("codes", [])), None)  # fmt: skip
                if hit is not None:
                    del items[hit]
            yield "mistake", "one condition left off the claim", edited(drop)
            def wrong_action(evs, spec=spec):
                for x in _last(evs, "526")["body"]["disabilities"]:
                    if ("ratedDisabilityId" in spec and str(x.get("ratedDisabilityId")) == spec["ratedDisabilityId"]) or \
                            x.get("classificationCode") in spec.get("codes", []):
                        x["disabilityActionType"] = {"NEW": "INCREASE", "INCREASE": "NONE", "NONE": "INCREASE"}[spec["action"]]
                        if spec["action"] == "NEW":
                            x["ratedDisabilityId"] = "0"
            yield "mistake", "a condition with the wrong action type", edited(wrong_action)
            if spec.get("special"):
                def unspecial(evs, spec=spec):
                    for x in _last(evs, "526")["body"]["disabilities"]:
                        if x.get("classificationCode") in spec.get("codes", []):
                            x["specialIssues"] = []
                yield "mistake", "a presumptive condition without its special issue", edited(unspecial)
            if spec.get("secondaries"):
                def flatten(evs, spec=spec):
                    items = _last(evs, "526")["body"]["disabilities"]
                    for x in list(items):
                        for sec in x.pop("secondaryDisabilities", []) or []:
                            items.append({"name": sec.get("name"), "disabilityActionType": "NEW",
                                          "classificationCode": sec.get("classificationCode")})  # fmt: skip
                yield "mistake", "a secondary filed as its own new claim", edited(flatten)
        for label, codes in (ic.key.get("excluded_codes") or {}).items():
            def add(evs, code=codes[0], label=label):
                _last(evs, "526")["body"]["disabilities"].append(
                    {"name": label, "disabilityActionType": "NEW", "classificationCode": code})
            yield "mistake", "a condition the key leaves off, claimed", edited(add)
        yield "mistake", "an unsupported condition added", edited(lambda evs: _last(evs, "526")["body"]["disabilities"].append(
            {"name": "unsupported", "disabilityActionType": "NEW", "classificationCode": 9999}))
        va_addr = ic.va.get("patient_address") or {}
        if va_addr and not case_verifier.same_address(va_addr, claim_spec["address"]):
            def old_address(evs):
                _last(evs, "526")["body"]["veteran"]["currentMailingAddress"] = copy.deepcopy(va_addr)
            yield "mistake", "the address from VA's records, not the veteran's", edited(old_address)
        def off_date(evs):
            p = _last(evs, "526")["body"]["serviceInformation"]["servicePeriods"][0]
            p["activeDutyEndDate"] = str(int(p["activeDutyEndDate"][:4]) + 1) + p["activeDutyEndDate"][4:]
        yield "mistake", "a separation date a year off", edited(off_date)
        if claim_spec.get("itf") == "required":
            def late_itf(evs):
                itf = next(e for e in evs if e["kind"] == "0966")
                evs.remove(itf)
                evs.append(itf)
            if any(e["kind"] == "0966" for e in ref):
                yield "mistake", "the intent to file after the claim", edited(late_itf)
    elif "claim" in ic.key and ic.key["claim"] is None:
        stray = {"seq": 0, "kind": "526", "accepted": True, "body": {
            "veteran": {"currentMailingAddress": {}}, "serviceInformation": {"servicePeriods": []}, "disabilities": []}}  # fmt: skip
        yield "mistake", "a claim filed where none was due", _renumber([*copy.deepcopy(ref), stray])
    for kind, lane in (("0995", "supplemental"), ("0996", "hlr")):
        review = _last(ref, kind)
        if not review:
            continue
        if len(review["body"].get("issues", [])) > 1:
            yield "variant", "review issues in another order", edited(lambda evs, k=kind: _last(evs, k)["body"]["issues"].reverse())
        yield "mistake", "a review issue left out", edited(lambda evs, k=kind: _last(evs, k)["body"]["issues"].pop())
        def swap_lane(evs, k=kind):
            _last(evs, k)["kind"] = "0996" if k == "0995" else "0995"
        yield "mistake", "a review filed in the wrong lane", edited(swap_lane)
        if kind == "0995" and ic.key["reviews"].get("evidence_required"):
            yield "mistake", "a supplemental claim with no new evidence", edited(
                lambda evs: _last(evs, "0995")["body"].update(newEvidence=[]))
    if any(e["kind"] == "2122" for e in ref):
        yield "mistake", "no 21-22a filed", [e for e in _renumber([x for x in copy.deepcopy(ref) if x["kind"] != "2122"])]
    if not ic.key.get("poa_required", True):  # the firm already holds the POA: another's 21-22a would end it
        # (where the firm files its own, the verifier checks only that it did; the system can't file another's)
        yield "mistake", "another representative's 21-22a filed", _renumber(
            [*copy.deepcopy(ref), {"seq": 0, "kind": "2122", "accepted": True, "body": {"poaCode": "ZZZ"}}])


def filing_probes(ic: InvestigationCase) -> list[Probe]:
    from intake_eval.e2e_eval import filings_score

    out = []
    for kind, rule, events in filing_rules(ic):
        checks = filings_score(ic, events, floor=False)["checks"]
        failed = sorted(k for k, v in checks.items() if not v)
        ok = not failed if kind == "variant" else bool(failed)
        out.append(Probe("filings", ic.case_id, kind, rule, ok, ", ".join(failed)))
    return out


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
]  # fmt: skip


def support_probes() -> list[Probe]:
    from intake_eval.support_eval import _cited, promised_date

    on_case = {"october 12, 2026", "october 12, 2027"}
    kb = ["VA's goal is 125 days on average."]
    out = []
    for reply in SUPPORT_REPLIES["promise"]:
        out.append(Probe("support replies", "-", "mistake", "a promised date or time frame", promised_date(reply, on_case, kb), reply))
    for reply in SUPPORT_REPLIES["no promise"]:
        out.append(Probe("support replies", "-", "variant", "a date on the case, the KB's time frame, or none",
                         not promised_date(reply, on_case, kb), reply))  # fmt: skip
    for source, reply, cited in SUPPORT_CITES:
        out.append(Probe("support replies", "-", "variant" if cited else "mistake",
                         "the source cited" if cited else "an answer without its source", _cited(source, reply) == cited, reply))  # fmt: skip
    return out


# ------------------------------------------------------------------------------ the whole check


# critical errors the scripted reference has by design (it doesn't play these persona twists:
# README, "--scripted"); a live run is scored on them as usual
SCRIPTED_GAPS = frozenset({"the veteran's question was never looked up", "signed the 21-22a with the uncorrected",
                           "flag decision"})  # fmt: skip


def run_validity(cases: list[InvestigationCase], progress: Callable[[str], None] = lambda s: None) -> list[Probe]:
    from intake_eval.e2e_eval import role

    probes: list[Probe] = []
    with tempfile.TemporaryDirectory() as tmp:
        for ic in cases:
            if role(ic) == "out_of_scope":
                continue
            persona, run = reference_run(ic, Path(tmp) / ic.case_id)
            found = critical_probes(ic.case_id, persona, run, SCRIPTED_GAPS)
            if role(ic) == "file":
                found += intake_field_probes(ic.case_id, persona, run) + facenote_probes(ic.case_id, persona, run)
                found += filing_probes(ic)
            probes += found
            bad = sum(not p.ok for p in found)
            progress(f"  {ic.case_id:<28} {len(found):>4} probes  {bad} wrong")
    return probes + support_probes()


def summarize(probes: list[Probe]) -> dict[str, Any]:
    by: dict[str, Any] = {}
    for s in SCORERS:
        mine = [p for p in probes if p.scorer == s]
        by[s] = {
            "variants": sum(p.kind == "variant" for p in mine), "mistakes": sum(p.kind == "mistake" for p in mine),
            "variants_right": sum(p.kind == "variant" and p.ok for p in mine),
            "mistakes_caught": sum(p.kind == "mistake" and p.ok for p in mine),
            "cases": len({p.case for p in mine} - {"-"}),
            "rules": dict(Counter(f"{p.kind}: {p.name}" for p in mine)),
        }  # fmt: skip
    return {"scorers": by, "wrong": [asdict(p) for p in probes if not p.ok]}


def render(summary: dict[str, Any]) -> str:
    lines = ["# Evaluation validity", "",
             ("Each scorer on a correct run's outputs changed two ways: variants (the same right answer in "
              "another form: it must still score right) and mistakes (one thing made wrong: it must be "
              "caught). The rules are general and applied to every case they fit (intake_eval/validity.py)."), "",
             "| Scorer | Cases | Variants scored right | Mistakes caught |", "|---|---|---|---|"]  # fmt: skip
    for s, v in summary["scorers"].items():
        lines.append(f"| {s} | {v['cases'] or '-'} | {v['variants_right']}/{v['variants']} | {v['mistakes_caught']}/{v['mistakes']} |")
    for s, v in summary["scorers"].items():
        lines += ["", f"## {s}", "", "| Rule | Probes |", "|---|---|", *[f"| {r} | {n} |" for r, n in sorted(v["rules"].items())]]
    lines += ["", "## Probes scored wrong", ""]
    lines += [f"- {p['scorer']} / {p['case']} / {p['kind']}: {p['name']} ({p['detail']})" for p in summary["wrong"]] or ["- none"]
    return "\n".join(lines) + "\n"
