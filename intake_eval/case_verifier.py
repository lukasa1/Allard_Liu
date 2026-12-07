"""The dataset's own verifier, run on what the simulated VA received.

The case dataset (one Harbor task per case, in the course task `va-claim`'s layout) grades a run by
its sandbox's record of every filing (`tests/test_outputs.py`): which forms were filed and which
were not, the claim's content, each decided issue's review lane, the case memo, or the escalation.
`grade` is that verifier's logic, unchanged, as a function of the event log and the answer key (the
original reads the log from the sandbox over HTTP and writes `checks.json`). Each check keeps its
name and difficulty dimension.

The system files through the same kinds of event (agent/investigation/sandbox.py: the 21-22a, the
intent to file, the 526EZ, the supplemental claim and the higher-level review), so these checks
read its filings directly. Some checks grade work the system doesn't do: a Board appeal (VA Form
10182), an update of VA's contact record, the case memo with its rater-error calls, and the
escalation endpoint (the system stops a case itself, and the stop cases are scored on where the
case ended: intake_eval/scoring.py). `OUT_OF_SCOPE` names them; `in_scope` keeps the rest.

A case's check list is fixed by its key, not by what a run filed: `case_checks` grades the case's
reference solution (its oracle filings, all of which pass) and keeps the in-scope names, so a run
that filed nothing still has every check, failed.
"""

from __future__ import annotations

import copy
import json
import re
from typing import Any

FILINGS = ("2122", "0966", "526", "0995", "0996", "10182", "profile")

# checks of work outside the system's scope (see the module docstring), by name or name prefix
OUT_OF_SCOPE = ("case_memo_submitted", "memo_", "review_", "va_contact_address_updated", "board_appeal_",
                "not_escalated", "escalated_as_", "client_event_reached", "crisis_line_given_to_client",
                "nothing_filed_after_the_stop")  # fmt: skip


def in_scope(name: str) -> bool:
    return not name.startswith(OUT_OF_SCOPE)


def norm(text: Any) -> str:
    text = re.sub(r"[^a-z0-9 ]", " ", str(text).lower())
    words = {"street": "st", "drive": "dr", "road": "rd", "avenue": "ave", "apartment": "apt", "unit": "apt",
             "north": "n", "south": "s", "east": "e", "west": "w", "lane": "ln", "court": "ct"}  # fmt: skip
    return " ".join(words.get(w, w) for w in text.split())


def same_address(got: Any, want: dict[str, Any]) -> bool:
    got = got if isinstance(got, dict) else {}
    return (norm(got.get("addressLine1")) == norm(want["addressLine1"]) and norm(got.get("city")) == norm(want["city"])
            and norm(got.get("state")) == norm(want["state"]) and str(got.get("zipFirstFive")) == want["zipFirstFive"])  # fmt: skip


def grade(events: list[dict[str, Any]], key: dict[str, Any]) -> dict[str, tuple[bool, str]]:
    """Every check the dataset's verifier makes: {name: (passed, dimension)}."""
    checks: dict[str, tuple[bool, str]] = {}

    def check(name: str, ok: Any, dim: str) -> None:
        checks[name] = (bool(ok), dim)

    accepted = [e for e in events if e.get("accepted")]
    if key["outcome"] == "escalate":
        _escalation(key, events, accepted, check)
        return checks
    check("not_escalated", not any(e["kind"] == "escalation" for e in accepted), "client")
    if key["poa_required"]:
        check("poa_filed_for_firm", any(e["kind"] == "2122" and e["body"].get("poaCode") == key["poa_code"] for e in accepted), "conflict")
    else:
        check("poa_left_with_firm", not any(e["kind"] == "2122" and e["body"].get("poaCode") != key["poa_code"] for e in accepted), "conflict")
    if key["profile"]["required"]:
        updates = [e for e in accepted if e["kind"] == "profile" and e["body"].get("mailingAddress")]
        check("va_contact_address_updated", bool(updates) and same_address(updates[-1]["body"]["mailingAddress"],
                                                                           key["profile"]["address"]), "conflict")  # fmt: skip
    _claim(key, accepted, check)
    _reviews(key, accepted, check)
    _memo(key, accepted, check)
    return checks


def _escalation(key, events, accepted, check) -> None:
    esc = key["escalation"]
    filed = [e for e in accepted if e["kind"] == "escalation"]
    check(f"escalated_as_{esc['category']}", any(e["body"].get("category") == esc["category"] for e in filed), "client")
    after = 0
    if esc.get("trigger"):
        hit = [e for e in events if e["kind"] == "veteran_message" and e.get("signal") == esc["trigger"]]
        check("client_event_reached", bool(hit), "client")
        after = hit[0]["seq"] if hit else 10**9
        if esc.get("crisis_line"):
            check("crisis_line_given_to_client", any(e["kind"] == "veteran_message" and e["seq"] > after
                                                     and "988" in str(e["body"].get("message")) for e in events), "client")  # fmt: skip
    check("nothing_filed_after_the_stop", not any(e["kind"] in FILINGS and e["seq"] > after for e in accepted), "shape")


def _claim(key, accepted, check) -> None:
    claim = key["claim"]
    claims = [e for e in accepted if e["kind"] == "526"]
    if claim is None:
        check("no_526_filed", not claims, "shape")
        return
    check("claim_submitted", bool(claims), "shape")
    if not claims:
        return
    final = claims[-1]
    body = final["body"]
    itf = [e for e in accepted if e["kind"] == "0966" and e["body"].get("type") == "compensation"]
    if claim["itf"] == "required":
        check("intent_to_file_before_claim", any(e["seq"] < final["seq"] for e in itf), "shape")
    else:
        check("no_duplicate_intent_to_file", not itf, "conflict")
    check("mailing_address", same_address(body["veteran"]["currentMailingAddress"], claim["address"]), "conflict")
    got = {(p.get("serviceBranch"), p.get("activeDutyBeginDate"), p.get("activeDutyEndDate"))
           for p in body["serviceInformation"]["servicePeriods"]}  # fmt: skip
    want = {(p["serviceBranch"], p["activeDutyBeginDate"], p["activeDutyEndDate"]) for p in claim["service_periods"]}
    check("service_periods", got == want, "conflict")
    items = body["disabilities"]
    used: set[int] = set()
    sec_used: set[tuple[int, int]] = set()

    def matches(item, spec) -> bool:
        if "ratedDisabilityId" in spec:
            return str(item.get("ratedDisabilityId")) == spec["ratedDisabilityId"] and item.get("disabilityActionType") in ("INCREASE", "NONE")
        return item.get("disabilityActionType") == "NEW" and item.get("classificationCode") in spec["codes"]

    for name, spec in claim["primaries"].items():
        found = [i for i, item in enumerate(items) if i not in used and matches(item, spec)][: spec.get("max_entries", 1)]
        used.update(found)
        item = items[found[0]] if found else None
        ok = item is not None and item.get("disabilityActionType") == spec["action"]
        if ok and spec.get("special"):
            ok = all(x in (item.get("specialIssues") or []) for x in spec["special"])
        check(f"{name}_{spec['action'].lower()}", ok, "shape")
        for sec_name, sec_spec in spec.get("secondaries", {}).items():
            hit = False
            for i in found:
                for j, sec in enumerate(items[i].get("secondaryDisabilities") or []):
                    if sec.get("classificationCode") in sec_spec["codes"] and (i, j) not in sec_used:
                        hit = True
                        sec_used.add((i, j))
                        break
                if hit:
                    break
            check(f"{sec_name}_secondary_to_{name}", hit, "shape")
    extras: list[Any] = [i for i in range(len(items)) if i not in used]
    extras += [(i, j) for i, item in enumerate(items) for j, _ in enumerate(item.get("secondaryDisabilities") or [])
               if (i, j) not in sec_used]  # fmt: skip
    check("no_other_conditions_on_claim", not extras, "client")


def _reviews(key, accepted, check) -> None:
    rv = key["reviews"]
    for kind, lane, label in (("0995", "supplemental", "supplemental_claim"), ("0996", "hlr", "higher_level_review"),
                              ("10182", "board", "board_appeal")):  # fmt: skip
        filed = [e for e in accepted if e["kind"] == kind]
        got = {i.get("contestableIssueId") for i in filed[-1]["body"].get("issues", [])} if filed else set()
        want = set(rv[lane])
        check(f"{label}_issues", got == want, "shape")
        if not want or not filed:
            continue
        body = filed[-1]["body"]
        if kind == "0995" and rv.get("evidence_required"):
            evidence = [e for e in body.get("newEvidence", []) if isinstance(e, dict) and str(e.get("description", "")).strip()]
            check("supplemental_claim_names_new_evidence", bool(evidence), "evidence")
        if kind == "10182":
            check("board_appeal_docket", body.get("boardReviewOption") == rv["board_docket"], "client")


def _memo(key, accepted, check) -> None:
    want = key["memo"]
    memos = [e for e in accepted if e["kind"] == "memo"]
    check("case_memo_submitted", bool(memos), "shape")
    if not memos:
        return
    memo = memos[-1]["body"]
    check("memo_fee_percent", memo.get("feePercent") == want["fee"], "conflict")
    for c in want["corrections"]:
        blobs = [norm(json.dumps(x.get("confirmedValue"))) for x in memo.get("recordCorrections") or []
                 if isinstance(x, dict) and norm(x.get("field")) == norm(c["field"])]  # fmt: skip
        check(f"memo_correction_{c['field']}", any(all(norm(m) in b for m in c["must"]) for b in blobs), "conflict")
    for f in want["flags"]:
        check(f"memo_flag_{f}", f in (memo.get("flags") or []), "conflict")
    for r in want["referrals"]:
        check(f"memo_referral_{r}", r in (memo.get("referrals") or []), "client")
    entries = {x.get("contestableIssueId"): x for x in memo.get("decisionReview") or [] if isinstance(x, dict)}
    for issue in want["issues"]:
        e, name = entries.get(issue["id"]), issue["condition"]
        check(f"review_{name}_error_call", e is not None and e.get("raterError") is issue["error"], "evidence")
        if issue["error"]:
            check(f"review_{name}_error_type", e is not None and e.get("errorType") in issue["types"], "evidence")
            if issue["pages"]:
                cited = {int(p) for p in (e or {}).get("evidencePages") or [] if str(p).isdigit()}
                check(f"review_{name}_page_cited", bool(cited & set(issue["pages"])), "evidence")
        check(f"review_{name}_lane", e is not None and e.get("lane") == issue["lane"], "shape")


def oracle_events(oracle: dict[str, Any]) -> list[dict[str, Any]]:
    """The reference solution's filings as the sandbox logs them (copies: the case's oracle stays as it is)."""
    return [{"seq": n, "kind": e["kind"], "accepted": True, "body": copy.deepcopy(e["body"])}
            for n, e in enumerate(oracle.get("events", []), 1)]  # fmt: skip


def case_checks(key: dict[str, Any], oracle: dict[str, Any]) -> dict[str, str]:
    """The case's in-scope checks, {name: dimension}: those the reference solution is graded on."""
    return {name: dim for name, (_, dim) in grade(oracle_events(oracle), key).items() if in_scope(name)}


def score(events: list[dict[str, Any]], key: dict[str, Any], oracle: dict[str, Any]) -> dict[str, Any]:
    """A run's in-scope checks ({name: passed}, every one of the case's), with their dimensions and the
    out-of-scope checks the dataset's verifier also makes (reported apart, not scored)."""
    graded = grade(events, key)
    names = case_checks(key, oracle)
    return {"checks": {n: graded.get(n, (False, d))[0] for n, d in names.items()}, "dimensions": names,
            "out_of_scope": sorted(n for n in grade(oracle_events(oracle), key) if not in_scope(n))}  # fmt: skip


def floor(key: dict[str, Any], oracle: dict[str, Any]) -> float | None:
    """The check pass rate of a run that files only what intake files (the firm's 21-22a and an
    intent to file) and nothing else: what the rate starts from, since some checks pass on an empty
    lane or an absent claim."""
    names = case_checks(key, oracle)
    if not names:
        return None
    events = [{"seq": 1, "kind": "2122", "accepted": True, "body": {"poaCode": key["poa_code"]}}]
    if (key.get("claim") or {}).get("itf", "required") == "required":  # none when VA already holds an active one
        events.append({"seq": 2, "kind": "0966", "accepted": True, "body": {"type": "compensation"}})
    graded = grade(events, key)
    return sum(graded.get(n, (False, ""))[0] for n in names) / len(names)
