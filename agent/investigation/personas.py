"""An investigation case as an end-to-end persona: the veteran who starts the chat at stage 1.

A case folder (agent/investigation/cases.py) holds what the case generator wrote: the C-file, VA's
records (`va.json`, with the simulated veteran's answers in `veteran_sim`) and the answer key. The
end-to-end eval needs the same veteran as an intake persona too, so the simulated veteran can be
screened, sign the 21-22a and answer pass 2 before claims investigation asks about each condition.
`persona_for` derives that persona from the case's records with fixed, general rules (no case is
special-cased):

  identity   name, DOB and file number from VA's veteran record (the file number is the SSN when it
             has an SSN's nine digits, as VA file numbers usually do; else a synthetic one)
  service    one period per service-history entry (branch, component, YYYY-MM dates, discharge);
             the answer key's service period (the corrected record) overrides a period's dates
  address    the answer key's mailing address: the veteran's current one, which VA may not have
  contact    the phone number and email in the veteran's `contact` answer, when it has them
  VA history filed before when VA lists a claim; the combined rating and the rated conditions from
             VA's ratings; a prior attorney or agent only when VA's POA is an individual (a
             numeric POA code is a service organization, which the firm's fee rule ignores)
  exposures  the exposure flashes VA's records carry (Gulf War, PACT Act, Agent Orange, ...)
  MOS        the service history's `mos` when the generator writes one, else each DD-214's
             primary specialty (item 11) as the C-file shows it
  claim      the conditions the veteran already has a VA history for and still pursues: each
             rated condition the key claims as an increase, and each decided issue the key sends
             to a review. The veteran names these at intake; the conditions that were never
             claimed are the file review's to find, and he confirms them when asked
  stories    per claimed condition, his own answer about it (the narrative prompts' source)
  answers    every scripted answer (`veteran_sim`), for claims investigation's questions
  C-file key VA's decided issues by decision date (granted with a percentage, or denied), the
             filing a decision names when its page states it, the prior POA and pending claims: the
             face note's answer key (agent/cfile/facts.truth_facts). What the records don't hold
             (a MOS) is listed under `unscored`

Everything else takes the persona defaults (agent/personas.py: marital status, next of kin, how
they heard of the firm, ...), the same for every case. The persona id is `e2e-<case id>`.
"""

from __future__ import annotations

import re
from functools import cache
from typing import Any

from agent.intake.parsing import canonical_branch
from agent.investigation.cases import InvestigationCase, load_case
from agent.personas import DEFAULT_TRUTH, Persona, _default_identity
from agent.intake.schema import IntakeRecord

PREFIX = "e2e-"
COMPONENTS = {"active duty": "active", "active": "active", "reserve": "reserve", "reserves": "reserve",
              "national guard": "guard", "guard": "guard"}  # fmt: skip
DISCHARGES = {"honorable": "honorable", "general": "general", "general (under honorable conditions)": "general",
              "under honorable conditions": "general", "other than honorable": "oth", "bad conduct": "bad_conduct",
              "dishonorable": "dishonorable", "uncharacterized": "uncharacterized"}  # fmt: skip
# VA's exposure flashes, in the words the intake question uses (questions.yaml `exposures`)
EXPOSURE_FLASHES = [(r"agent orange|herbicide", "agent orange"), (r"camp lejeune", "camp lejeune water"),
                    (r"radiation", "radiation"), (r"gulf war", "gulf war hazards"),
                    (r"pact|toxic exposure|burn pit|airborne hazard", "burn pits")]  # fmt: skip
_PHONE = re.compile(r"\b\d{3}[-. ]\d{3}[-. ]\d{4}\b")
# veteran_sim keys that are not conditions
NOT_CONDITIONS = {"address", "contact", "other", "generic_claim", "fallback"}
_EMAIL = re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.]+\b")


def persona_id(case_id: str) -> str:
    return f"{PREFIX}{case_id}"


def case_of(pid: str) -> str | None:
    return pid[len(PREFIX):] if pid.startswith(PREFIX) else None


def _ym(iso: str | None) -> str | None:
    return iso[:7] if iso else None


def _service_periods(va: dict[str, Any], key: dict[str, Any]) -> list[dict[str, Any]]:
    keyed = key.get("service_period")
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
            "discharge": DISCHARGES.get((sh.get("discharge_status") or "").strip().lower()),
        })  # fmt: skip
    return out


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


def _issue_names(va: dict[str, Any], key: dict[str, Any]) -> list[str]:
    """The conditions the veteran names at intake (see the module docstring), in VA's words."""
    rated = {r["rated_disability_id"]: r["diagnostic_text"] for r in va.get("ratings", [])}
    issues = {i["id"]: i["issue"] for i in va.get("contestable_issues", [])}
    names: list[str] = []
    for spec in key.get("primaries", {}).values():
        if spec.get("action") == "INCREASE" and spec.get("ratedDisabilityId") in rated:
            names.append(rated[spec["ratedDisabilityId"]])
    for ids in key.get("reviews", {}).values():
        names += [issues[i] for i in ids if i in issues]
    return list(dict.fromkeys(names))


def _label(name: str, sim: dict[str, str]) -> str | None:
    """The scripted answer about a condition VA names: the answer key whose words the name shares
    most ("obstructive sleep apnea" -> sleep_apnea), None when it shares none."""
    words = set(re.findall(r"[a-z]+", name.lower()))
    scored = [(len(words & set(k.split("_"))), k) for k in sim if k not in NOT_CONDITIONS]
    best = max(scored, default=(0, None))
    return best[1] if best[0] else None


_GRANT_PCT = re.compile(r"(\d{1,3})\s*(?:%|percent)", re.I)


def _decisions(ic: InvestigationCase) -> list[dict[str, Any]]:
    """VA's decided issues (the decision-review API's contestable issues), one decision per date:
    each issue in VA's words, granted (with its percentage) or denied. The filing the decision names
    (its form and the date VA received it, from VA's claims) is kept only when the rating decision
    in the C-file states it, since the face note reads it from there."""
    from agent.cfile.vbms import from_case
    from agent.claims_prep.verify import _RECEIVED, _has_date, _norm, repair

    va = ic.va
    by_date: dict[str, list[dict[str, Any]]] = {}
    for issue in va.get("contestable_issues", []):
        text = str(issue.get("decision", ""))
        granted = "grant" in text.lower()
        pct = _GRANT_PCT.search(text)
        by_date.setdefault(issue["decisionDate"], []).append(
            {"condition": issue["issue"], "outcome": "granted" if granted else "denied",
             "pct": int(pct.group(1)) if granted and pct else None})  # fmt: skip
    claims = {c["closeDate"]: c for c in va.get("claims", []) if c.get("closeDate")}
    pages = {d.date: repair(_norm(d.pages[0])) for d in from_case(ic.case_id).docs if d.type == "rating_decision"}
    out = []
    for decided, issues in sorted(by_date.items()):
        page, claim = pages.get(decided, ""), claims.get(decided, {})
        filed = claim.get("claimDate")
        filed = filed if filed and _has_date(page, filed, _RECEIVED) else None
        form = "526EZ" if filed and "526" in page else None
        out.append({"decision_date": decided, "filed": filed, "form": form, "issues": issues})
    return out


_SPECIALTY = re.compile(r"primary specialty[^:\w]{0,3}:?\s*(.+?)(?:\s+-\s+\d+\s+yrs?\b|\s+\d{1,2}[a-z]?\.\s|$)")


def _dd214_mos(ic: InvestigationCase) -> list[str]:
    """The primary specialty (item 11) on each DD-214 in the C-file, when VA's service history has no
    MOS: the generator writes it only there."""
    from agent.cfile.vbms import from_case
    from agent.claims_prep.verify import _norm, repair

    out = []
    for d in from_case(ic.case_id).docs:
        if d.type == "dd214" and (m := _SPECIALTY.search(repair(_norm(d.pages[0])))):
            out.append(m.group(1).strip().upper())
    return list(dict.fromkeys(out))


def _pending(va: dict[str, Any]) -> list[dict[str, Any]]:
    return [{"form": "526EZ", "filed": c["claimDate"], "conditions": [x["name"] for x in c.get("contentions", [])]}
            for c in va.get("claims", []) if not c.get("closeDate") and c.get("claimDate")]  # fmt: skip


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
    mos = [sh["mos"] for sh in va.get("service_history", []) if sh.get("mos")] or _dd214_mos(ic)
    claim = _issue_names(va, key)
    individual = _individual_poa(va.get("poa"))
    truth = {
        **DEFAULT_TRUTH,
        "first_name": v.get("firstName"), "last_name": v.get("lastName"),
        "service_periods": periods,
        "filed_before": bool(va.get("claims")),
        "receiving_va_pay": rated, "rating_pct": va.get("combined_rating") if rated else None,
        "sc_conditions": [{"name": r["diagnostic_text"], "rating_pct": r["rating_percentage"]} for r in ratings],
        "street": " ".join(x for x in (addr.get("addressLine1"), addr.get("addressLine2")) if x) or None,
        "city": addr.get("city"), "state": addr.get("state"), "zip": addr.get("zipFirstFive") or addr.get("zip"),
        "cell_phone": phone.group() if phone else DEFAULT_TRUTH["cell_phone"],
        "email": email.group() if email else DEFAULT_TRUTH["email"],
        "prior_attorney": individual, "prior_attorney_name": (va.get("poa") or {}).get("name") if individual else None,
        "mos": mos,
        "exposures": _exposures(va),
        "litigation_contact": False if _exposures(va) else None,
        "claim_conditions": claim,
        "other_conditions": [],
    }  # fmt: skip
    identity = {"dob": v.get("birthDate") or _default_identity(pid)["dob"], "ssn": _ssn(v.get("fileNumber"), pid),
                "middle_initial": (v.get("middleName") or "")[:1]}  # fmt: skip
    stories = {name: {"summary": sim[label]} for name in claim if (label := _label(name, sim))}
    poa = va.get("poa") or {}
    prior_reps = [{"name": poa["name"], "kind": "attorney" if individual else "vso"}] if poa.get("name") else []
    return Persona(
        id=pid,
        summary=f"End-to-end case {ic.case_id}: the claims-investigation case's veteran from his first message.",
        truth=IntakeRecord.model_validate(truth),
        stories=stories,
        expected={"decision": "eligible", "fee_pct": 20 if individual else 30},
        identity=identity,
        split=ic.split,
        cfile={"decisions": _decisions(ic), "prior_reps": prior_reps, "pending_filings": _pending(va),
               "unscored": [] if mos else ["mos"]},  # no MOS in the records: the face note's MOS isn't scored
        poa={"authorize_7332_records": True, "authorize_address_change": True},
        answers={k: s for k, s in sim.items() if k != "fallback"},
        investigation_case=ic.case_id,
    )


@cache
def get_e2e_persona(pid: str) -> Persona:
    case_id = case_of(pid)
    if case_id is None:
        raise LookupError(f"{pid!r} is not an end-to-end persona id ({PREFIX}<case id>)")
    return persona_for(load_case(case_id))
