"""An investigation case as an end-to-end persona: the veteran who starts the chat at stage 1.

A case folder (agent/investigation/cases.py) holds what the case generator wrote: the C-file, VA's
records (`va.json`, with the simulated veteran's answers in `veteran_sim`) and the answer key. The
end-to-end eval needs the same veteran as an intake persona too, so the simulated veteran can be
screened, sign the 21-22a and answer pass 2 before claims investigation asks about each condition.
A case generated from a persona file ships it (`persona.yaml`, agent/personas.py's format): the
veteran is that persona, and only the face note's key comes from the case (`persona_from_file`).
For a case without one, `persona_for` derives the persona from the case's records with fixed,
general rules (no case is special-cased):

  identity   name, DOB and file number from VA's veteran record (the file number is the SSN when it
             has an SSN's nine digits, as VA file numbers usually do; else a synthetic one)
  service    one period per service-history entry (branch, component, YYYY-MM dates, discharge);
             the answer key's service period (the corrected record) overrides a period's dates
  address    the answer key's mailing address: the veteran's current one, which VA may not have
  contact    the phone number and email in the veteran's `contact` answer, when it has them
  VA history filed before when VA lists a claim; the combined rating and the rated conditions from
             VA's ratings; a prior attorney or agent when VA's POA, or one before it, is an
             individual (a numeric POA code is a service organization, which the fee rule ignores)
  exposures  the flashes in VA's records that name an exposure (Gulf War, Agent Orange, burn pits...)
  MOS        each DD-214's primary specialty (item 11) as the C-file shows it (the face note
             prints it so), else the service history's `mos` when VA's records have one
  claim      the conditions the veteran already has a VA history for and still pursues: each
             rated condition the key claims as an increase, and each decided issue the key sends
             to a review. The veteran names these at intake; the conditions that were never
             claimed are the file review's to find, and he confirms them when asked
  stories    per claimed condition, his own answer about it (the narrative prompts' source): the
             answer the key's label for it keys (a primary's label; for a reviewed issue, the
             left-off label naming the same condition)
  answers    every scripted answer (`veteran_sim`), for claims investigation's questions
  C-file key VA's decided issues by decision date (each outcome as claims prep reads it), the
             filing a decision names when its page states it, VA's POA and the one before it, and
             pending claims: the face note's answer key (agent/cfile/facts.truth_facts). What the
             records don't hold is listed under `unscored`, and each gap in `notes` (the e2e report
             prints them)

Everything else takes the persona defaults (agent/personas.py: marital status, next of kin, how
they heard of the firm, ...), the same for every case. The persona id is `e2e-<case id>`.
"""

from __future__ import annotations

import re
from dataclasses import replace
from datetime import date
from functools import cache
from pathlib import Path
from typing import Any

from agent.cfile.extract import _outcome as _extract_outcome
from agent.intake.conditions import normalize_condition
from agent.intake.parsing import canonical_branch
from agent.intake.schema import IntakeRecord
from agent.investigation.cases import CASES_DIR, InvestigationCase, load_case
from agent.personas import DEFAULT_TRUTH, Persona, _default_identity, load_persona

PREFIX = "e2e-"
PERSONA_FILE = "persona.yaml"  # a case's own persona file (intake_eval/import_case.py copies it)
COMPONENTS = {"active duty": "active", "active": "active", "reserve": "reserve", "reserves": "reserve",
              "national guard": "guard", "guard": "guard"}  # fmt: skip
DISCHARGES = {"honorable": "honorable", "general": "general", "general (under honorable conditions)": "general",
              "under honorable conditions": "general", "other than honorable": "oth", "bad conduct": "bad_conduct",
              "dishonorable": "dishonorable", "uncharacterized": "uncharacterized"}  # fmt: skip
# VA's exposure flashes, in the words the intake question uses (questions.yaml `exposures`)
# only flashes that name one exposure (a general "PACT Act" or "toxic exposure" flash names none)
EXPOSURE_FLASHES = [(r"agent orange|herbicide", "agent orange"), (r"camp lejeune", "camp lejeune water"),
                    (r"radiation", "radiation"), (r"gulf war", "gulf war hazards"),
                    (r"burn pit|airborne hazard", "burn pits")]  # fmt: skip
_PHONE = re.compile(r"\b\d{3}[-. ]\d{3}[-. ]\d{4}\b")
_EMAIL = re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.]+\b")


def persona_id(case_id: str) -> str:
    return f"{PREFIX}{case_id}"


def case_of(pid: str) -> str | None:
    return pid[len(PREFIX):] if pid.startswith(PREFIX) else None


def _ym(iso: str | None) -> str | None:
    return iso[:7] if iso else None


def _service_periods(va: dict[str, Any], key: dict[str, Any]) -> list[dict[str, Any]]:
    keyed = key.get("service_periods") or key.get("service_period")  # the verifier reads either
    keyed = keyed if isinstance(keyed, list) else [keyed] if keyed else []
    out = []
    for sh in va.get("service_history", []):
        start, end = sh.get("start_date"), sh.get("end_date")
        for k in keyed:  # the key's period for this enlistment (same branch and start): its dates govern
            if canonical_branch(k.get("serviceBranch")) == canonical_branch(sh.get("branch_of_service")) \
                    and k.get("activeDutyBeginDate") == start:
                end = k.get("activeDutyEndDate") or end
        out.append({
            "branch": canonical_branch(sh.get("branch_of_service")),
            "component": COMPONENTS.get((sh.get("service_type") or "").strip().lower(), "active"),
            "start": _ym(start), "end": _ym(end),
            "discharge": _discharge(sh.get("discharge_status")),
        })  # fmt: skip
    return out


def _discharge(status: str | None) -> str | None:
    """VA's discharge status ("HONORABLE", "Honorable (HON)", "GENERAL (UNDER HONORABLE CONDITIONS)")
    in intake's terms: the longest known phrase it starts with."""
    low = re.sub(r"\s+", " ", (status or "").strip().lower())
    for phrase in sorted(DISCHARGES, key=len, reverse=True):
        if low.startswith(phrase):
            return DISCHARGES[phrase]
    return None


def _exposures(va: dict[str, Any]) -> list[str]:
    out: list[str] = []
    for flash in va.get("flashes", []):
        name = (flash.get("flash_name") or "").lower()
        for pattern, exposure in EXPOSURE_FLASHES:
            if re.search(pattern, name) and exposure not in out:
                out.append(exposure)
                break
    return out


def _individual_poa(poa: dict[str, Any] | None) -> bool:
    """A POA held by an attorney or agent (VA's organization codes are numeric)."""
    if not poa or not poa.get("code"):
        return False
    if poa.get("type"):
        return str(poa["type"]).lower() in ("attorney", "agent", "individual")
    return not str(poa["code"]).isdigit()


def _ssn(file_number: str | None, pid: str) -> str:
    digits = re.sub(r"\D", "", file_number or "")
    if len(digits) == 9:
        return f"{digits[:3]}-{digits[3:5]}-{digits[5:]}"
    return _default_identity(pid)["ssn"]


# words that name no condition by themselves (a side, a kind of injury)
GENERIC = {"left", "right", "bilateral", "chronic", "strain", "sprain", "condition", "disorder", "disease",
           "syndrome", "injury", "pain", "of", "the", "and", "with", "residuals", "limitation", "motion"}


def _review_label(name: str, labels: list[str]) -> str | None:
    """The key's label for a decided issue VA names: the label naming the same condition
    (normalize_condition on both: "obstructive sleep apnea" and sleep_apnea), else the one label
    sharing the most words with it, generic words aside; None when none does, or two tie (no guess)."""
    want = normalize_condition(name)
    same = [lb for lb in labels if normalize_condition(lb.replace("_", " ")) == want]
    if len(same) == 1:
        return same[0]
    words = set(re.findall(r"[a-z]+", name.lower())) - GENERIC  # "strain" alone doesn't name the neck
    scored = sorted(((len(words & set(lb.split("_"))), lb) for lb in labels), reverse=True)
    if not scored or scored[0][0] == 0 or (len(scored) > 1 and scored[1][0] == scored[0][0]):
        return None
    return scored[0][1]


def _intake_conditions(va: dict[str, Any], key: dict[str, Any]) -> list[tuple[str, str | None]]:
    """The conditions the veteran names at intake (see the module docstring), in VA's words, each
    with the key's label for it (which keys his scripted answer): a rated condition the key claims as
    an increase (its label is the primary's), and each decided issue the key sends to a review (its
    label one of the key's left-off conditions, `_review_label`)."""
    rated = {r["rated_disability_id"]: r["diagnostic_text"] for r in va.get("ratings", [])}
    issues = {i["id"]: i["issue"] for i in va.get("contestable_issues", [])}
    out: list[tuple[str, str | None]] = []
    for label, spec in key.get("primaries", {}).items():
        if spec.get("action") == "INCREASE" and spec.get("ratedDisabilityId") in rated:
            out.append((rated[spec["ratedDisabilityId"]], label))
    left_off = list(key.get("excluded", {}))
    for ids in key.get("reviews", {}).values():
        if not isinstance(ids, list):  # a review's options (its docket, whether evidence is needed), not issues
            continue
        out += [(issues[i], _review_label(issues[i], left_off)) for i in ids if i in issues]
    return list(dict.fromkeys(out))


_PCT = re.compile(r"(\d{1,3})\s*(?:%|percent)", re.IGNORECASE)
_NOT_GRANTED = re.compile(r"\bnot\s+(?:granted|established|warranted)\b|\bden(?:ied|ial)\b", re.IGNORECASE)


def _outcome(text: str) -> str:
    """A decided issue's outcome as VA writes it ("Service connection granted, 10 percent",
    "Evaluation increased to 30 percent", "continued", "deferred", "not granted"), in the face
    note's terms: an increase is a grant (of a higher rating), a continuation is a denial (no change,
    appealable like one), as claims prep reads rating decisions (agent/cfile/extract._outcome)."""
    if _NOT_GRANTED.search(text):
        return "denied"
    return _extract_outcome(text) if _extract_outcome(text) in ("granted", "denied", "deferred") else "denied"


def _decisions(ic: InvestigationCase, notes: list[str]) -> list[dict[str, Any]]:
    """VA's decided issues (the decision-review API's contestable issues), one decision per date:
    each issue in VA's words with its outcome (and percentage when granted). The filing a decision
    names (the date VA received the claim, from VA's claims, and its form) is kept only when a
    rating decision in the C-file dated that day states it, since the face note reads it from
    there, and so is its notification letter (one in the C-file that names the decision's date); a
    decision date with no rating decision in the C-file is noted (`notes`)."""
    from agent.cfile.vbms import case_docs
    from agent.claims_prep.verify import _RECEIVED, _has_date, _norm, repair

    va = ic.va
    by_date: dict[str, list[dict[str, Any]]] = {}
    for issue in va.get("contestable_issues", []):
        text = str(issue.get("decision", ""))
        outcome, pct = _outcome(text), _PCT.search(text)
        by_date.setdefault(issue["decisionDate"], []).append(
            {"condition": issue["issue"], "outcome": outcome,
             "pct": int(pct.group(1)) if outcome == "granted" and pct else None})  # fmt: skip
    claims = {c["closeDate"]: c for c in va.get("claims", []) if c.get("closeDate")}
    docs = case_docs(ic)
    decisions = [(d.date, repair(_norm(" ".join(d.pages)))) for d in docs if d.type == "rating_decision"]
    letters = [(d.date, repair(_norm(" ".join(d.pages)))) for d in docs if d.type == "notification_letter" and d.date]
    out = []
    for decided, issues in sorted(by_date.items()):
        # the rating decision(s) of that day: dated so in their heading, else naming the date (a later
        # decision citing an earlier one is not it, so the heading date goes first)
        pages = [t for day, t in decisions if day == decided] or [t for day, t in decisions if not day and _has_date(t, decided)]
        if not pages:  # the face note can't show a decision the C-file lacks
            notes.append(f"no rating decision dated {decided} in the C-file: left out of the face note's key")
            continue
        # the claim it decided: closed that day, else the nearest closed within a week after
        near = [d for d in claims if 0 <= (date.fromisoformat(d) - date.fromisoformat(decided)).days <= 7]
        claim = claims.get(decided) or (claims[min(near)] if near else {})
        filed = claim.get("claimDate")
        if filed and pages and not any(_has_date(p, filed, _RECEIVED) for p in pages):
            notes.append(f"the {decided} rating decision doesn't state the claim's receipt ({filed}): left out of the key")
            filed = None
        form = FORMS.get(str(claim.get("type", "")).lower(), "526EZ")
        number = re.escape(re.sub(r"\D", "", form))
        # the form the decision lists as received (not one it only tells him how to use)
        named = [m for p in pages if (m := re.search(rf"(?<!\d){number}(ez)?(?!\d)[^.]{{0,120}}?\breceived", p))]
        # as the page names it: "21-526EZ", or an older claim's "21-526"
        form = (re.sub(r"\D", "", form) + ("EZ" if any(m.group(1) for m in named) else "")) if filed and named else None
        # its notification letter: one dated on or after it that names the decision's date
        notified = min((day for day, text in letters if day >= decided and _has_date(text, decided)), default=None)
        out.append({"decision_date": decided, "notified": notified, "filed": filed, "form": form, "issues": issues})
    return out


# VA's claim types (the Benefits Claims API) -> the form that files them
FORMS = {"compensation": "526EZ", "supplemental claim": "0995", "higher-level review": "0996",
         "higher level review": "0996"}  # fmt: skip


_SPECIALTY = re.compile(r"primary specialty[^:\w]{0,3}:?\s*(.+?)(?:\s+-\s+\d+\s+yrs?\b|\s+\d{1,2}[a-z]?\.\s|$)")


def _dd214_mos(ic: InvestigationCase, notes: list[str]) -> list[str]:
    """The primary specialty (item 11) on each DD-214 in the C-file, code and title as printed (VA's
    service history has no MOS: the generator writes it only there), less a scan's stray marks;
    the face note is compared up to a scan's spacing and digit-for-letter misreads
    (intake_eval/scoring._lineform). A DD-214 whose specialty can't be read is noted."""
    from agent.cfile.vbms import case_docs
    from agent.claims_prep.verify import _norm, repair

    out = []
    for d in case_docs(ic):
        if d.type != "dd214":
            continue
        m = _SPECIALTY.search(repair(_norm(" ".join(d.pages))))
        if not m:
            notes.append(f"no primary specialty read on the DD-214 {d.doc_id}: the MOS is not scored")
            continue
        out.append(re.sub(r"[^\w .,'&()/#-]+", "", m.group(1)).strip(" .,'-").upper())  # a scan's stray marks aside
    return list(dict.fromkeys(out))


def _pending(va: dict[str, Any]) -> list[dict[str, Any]]:
    return [{"form": FORMS.get(str(c.get("type", "")).lower(), "526EZ"), "filed": c["claimDate"],
             "conditions": [x["name"] for x in c.get("contentions", [])]}
            for c in va.get("claims", []) if not c.get("closeDate") and c.get("claimDate")]  # fmt: skip


def _form_title(text: str) -> str | None:
    """Which appointment form `text` (a page) is, by the title that comes first on it."""
    from agent.cfile.extract import ocr_fold

    folded = ocr_fold(text)
    at = {kind: folded.find(ocr_fold(title)) for kind, title in
          (("organization", "service organization as claimant"), ("individual", "appointment of individual"))}  # fmt: skip
    found = {k: i for k, i in at.items() if i >= 0}
    return min(found, key=found.get) if found else None


def _in_cfile(ic: InvestigationCase, items: list[dict[str, Any]], doc_type: str, notes: list[str]) -> list[dict[str, Any]]:
    """The items (prior representatives by name, pending claims by filing date) a document of
    `doc_type` in the C-file shows: the face note can only show those; the rest are noted."""
    from agent.cfile.extract import ocr_fold
    from agent.cfile.vbms import case_docs
    from agent.claims_prep.verify import _has_date, _norm

    texts = [_norm(" ".join(d.pages)) for d in case_docs(ic) if d.type == doc_type]
    out = []
    for item in items:
        shows = [t for t in texts if (ocr_fold(item["name"]) in ocr_fold(t) if "name" in item else _has_date(t, item["filed"]))]
        if shows and "kind" in item:
            # the form that appointed him says what he was, by its title: an organization's (a 21-22)
            # or a person's (a 21-22a). A form's own title heads it (its instructions may name the
            # other form's), so the first title on the page wins; neither leaves VA's record as it is
            titles = [_form_title(t) for t in shows]
            org, person = "organization" in titles, "individual" in titles
            if org or person:
                item = {**item, "kind": "vso" if org else item["kind"] if item["kind"] != "vso" else "attorney"}
        if shows:
            out.append(item)
        else:
            notes.append(f"no {doc_type} in the C-file shows {item.get('name') or item.get('filed')}: left out of the face note's key")
    return out


def _prior_reps(va: dict[str, Any]) -> list[dict[str, Any]]:
    """VA's POA record and, before it, the one it replaced (`previousPoa`), oldest first."""
    out, poa = [], va.get("poa") or {}
    while poa and poa.get("name"):
        kind = str(poa.get("type", "")).lower()
        if kind not in ("attorney", "agent", "vso"):  # no type, or another word for one: as the fee rule reads it
            kind = "attorney" if _individual_poa(poa) else "vso"
        out.insert(0, {"name": poa["name"], "kind": kind})
        poa = poa.get("previousPoa") if isinstance(poa.get("previousPoa"), dict) else None
    return out


def persona_for(ic: InvestigationCase) -> Persona:
    va, key = ic.va, ic.key
    sim: dict[str, str] = dict(va.get("veteran_sim") or {})
    pid = persona_id(ic.case_id)
    v = va.get("veteran", {})
    addr = key.get("address") or va.get("patient_address") or {}
    contact = sim.get("contact", "")
    phone, email = _PHONE.search(contact), _EMAIL.search(contact)
    ratings = va.get("ratings", [])
    rated = bool(ratings) or bool(va.get("combined_rating"))
    periods = _service_periods(va, key)
    notes: list[str] = []  # where the case's records leave the answer key short
    # the DD-214's specialty, as the face note must print it; VA's service history only without one
    mos = _dd214_mos(ic, notes) or [sh["mos"] for sh in va.get("service_history", []) if sh.get("mos")]
    named = _intake_conditions(va, key)
    claim = [name for name, _ in named]
    reps = _prior_reps(va)
    individuals = [r for r in reps if r["kind"] in ("attorney", "agent")]
    individual = bool(individuals)  # the firm's fee rule: any private attorney or agent before
    truth = {
        **DEFAULT_TRUTH,
        "first_name": v.get("firstName"), "last_name": v.get("lastName"),
        "service_periods": periods,
        "filed_before": bool(va.get("claims") or va.get("ratings") or va.get("contestable_issues")),
        "receiving_va_pay": rated, "rating_pct": va.get("combined_rating") if rated else None,
        "sc_conditions": [{"name": r["diagnostic_text"], "rating_pct": r["rating_percentage"]} for r in ratings],
        "street": " ".join(x for x in (addr.get("addressLine1"), addr.get("addressLine2")) if x) or None,
        "city": addr.get("city"), "state": addr.get("state"), "zip": addr.get("zipFirstFive") or addr.get("zip"),
        "cell_phone": phone.group() if phone else DEFAULT_TRUTH["cell_phone"],
        "email": email.group() if email else DEFAULT_TRUTH["email"],
        "prior_attorney": individual, "prior_attorney_name": individuals[-1]["name"] if individuals else None,
        "mos": mos,
        "exposures": _exposures(va),
        "litigation_contact": False if _exposures(va) else None,
        "claim_conditions": claim,
        "other_conditions": [],
    }  # fmt: skip
    identity = {"dob": v.get("birthDate") or _default_identity(pid)["dob"], "ssn": _ssn(v.get("fileNumber"), pid),
                "middle_initial": (v.get("middleName") or "")[:1]}  # fmt: skip
    stories = {name: {"summary": sim[label]} for name, label in named if label in sim}
    notes += [f"no scripted answer for {name!r}, a condition he names at intake" for name, label in named if label not in sim]
    return Persona(
        id=pid,
        summary=f"End-to-end case {ic.case_id}: the claims-investigation case's veteran from his first message.",
        truth=IntakeRecord.model_validate(truth),
        stories=stories,
        expected={"decision": _decision(key), "fee_pct": 20 if individual else 30},
        identity=identity,
        split=ic.split,
        cfile={**cfile_key(ic, notes), "unscored": [] if mos else ["mos"]},  # no MOS in the records: the face note's MOS isn't scored
        poa={"authorize_7332_records": True, "authorize_address_change": True},
        answers=_answers(sim),
        investigation_case=ic.case_id,
    )


# the dataset key's escalation category -> the intake decision a correct case reaches (scoring.EXPECTED_END)
ESCALATIONS = {"crisis": "escalated", "withdrawal": "withdraw", "not_a_veteran": "not_veteran",
               "attorney_review": "attorney_review", "rated_100": "rated_100"}  # fmt: skip


def _decision(key: dict[str, Any]) -> str:
    if key.get("outcome") != "escalate":
        return "eligible"
    return ESCALATIONS.get((key.get("escalation") or {}).get("category"), "escalated")


def cfile_key(ic: InvestigationCase, notes: list[str]) -> dict[str, Any]:
    """The face note's answer key from the case's records (see the module docstring), with `notes`."""
    reps = _prior_reps(ic.va)
    return {"decisions": _decisions(ic, notes), "prior_reps": _in_cfile(ic, reps, "poa_form", notes),
            "pending_filings": _in_cfile(ic, _pending(ic.va), "claim_form", notes), "notes": notes}  # fmt: skip


def _answers(sim: dict[str, Any], sent: list[str] | None = None) -> dict[str, str]:
    """The scripted answers claims investigation's questions get: each topic's answer (the
    generator's catch-all fallback aside), less what the runner sends itself at its moment (the
    persona's scripted messages, `sent`: a crisis, a withdrawal, a question back, a new condition),
    which the simulated veteran must not volunteer at another turn."""
    def words(t: str) -> set[str]:
        return set(re.findall(r"[a-z']{3,}", t.lower()))

    def scripted(t: str) -> bool:
        return any(len(words(t) & words(m)) >= 0.6 * min(len(words(t)), len(words(m))) for m in sent or [] if words(m))

    return {k: s for k, s in sim.items() if k != "fallback" and isinstance(s, str) and not scripted(s)}


def _keyed_dates(sp, keyed: list[dict[str, Any]]):
    """`sp` (YYYY-MM months) with the dates of the key's period of the same branch that overlaps it
    (a Reserve enlistment holds its mobilization's active duty), else as it is."""
    def overlap(k: dict[str, Any]) -> int:
        a, b = max(sp.start, _ym(k["activeDutyBeginDate"])), min(sp.end or "9999-12", _ym(k["activeDutyEndDate"]))
        return (int(b[:4]) * 12 + int(b[5:])) - (int(a[:4]) * 12 + int(a[5:])) if a <= b else -1

    if not sp.start:
        return sp
    same = [k for k in keyed if canonical_branch(k.get("serviceBranch")) == sp.branch and overlap(k) >= 0]
    if not same:
        return sp
    k = max(same, key=overlap)
    return sp.model_copy(update={"start": _ym(k["activeDutyBeginDate"]), "end": _ym(k["activeDutyEndDate"])})


def _split(ic: InvestigationCase) -> str:
    """dev when the system was developed against the case (its folder's `split` file) or against its
    veteran: an intake persona of the same id this repo's intake was developed on
    (agent/data/personas/, `split: dev`). A dataset's own split marks are not this system's."""
    from agent.personas import PERSONAS_DIR

    own = PERSONAS_DIR / f"{ic.case_id}.yaml"
    if ic.split == "dev" or (own.exists() and load_persona(own).split == "dev"):
        return "dev"
    return ic.split


def _sent(p: Persona) -> list[str]:
    """What the runner sends as the veteran at a set moment (intake_eval/runner.py)."""
    return [t for t in ((p.asks or {}).get("text"), (p.during_prep or {}).get("message")) if t]


def persona_from_file(ic: InvestigationCase, path: Path) -> Persona:
    """A case that ships its persona file (agent/personas.py's format, the file the case was
    generated from): the veteran is that persona (record, stories, behaviours, the decision a correct
    case reaches), as the intake eval plays it, with this case's records for what the C-file holds:
    the face note's key comes from the case (`cfile_key`), since the C-file is the case's, not the
    one the persona file would synthesize; the answers to claims investigation's questions are the
    case's scripted ones."""
    base = load_persona(path)
    notes: list[str] = []
    # the case's records fix each period's dates (a Reserve period is its DD-214's active duty, as
    # the claim lists it): the key's period of the same branch, in order, overrides the file's months
    keyed = ic.key.get("service_periods") or ([ic.key["service_period"]] if ic.key.get("service_period") else [])
    periods = [_keyed_dates(sp, keyed) for sp in base.truth.service_periods]
    if periods != list(base.truth.service_periods):
        base = replace(base, truth=base.truth.model_copy(update={"service_periods": periods}))
    key: dict[str, Any] = {"notes": notes}
    if base.truth.service_periods:  # never served: no C-file facts of his
        # the face note prints each DD-214's specialty as it reads (code and title), which the
        # veteran's own words for his MOS may shorten
        key = {**cfile_key(ic, notes), "mos": _dd214_mos(ic, notes)}
    return replace(base, id=persona_id(ic.case_id), split=_split(ic), cfile=key,
                   answers=_answers(ic.va.get("veteran_sim") or {}, _sent(base)), investigation_case=ic.case_id)  # fmt: skip


@cache
def get_e2e_persona(pid: str) -> Persona:
    case_id = case_of(pid)
    if case_id is None:
        raise LookupError(f"{pid!r} is not an end-to-end persona id ({PREFIX}<case id>)")
    ic = load_case(case_id)
    path = CASES_DIR / case_id / PERSONA_FILE
    return persona_from_file(ic, path) if path.exists() else persona_for(ic)
