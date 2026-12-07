"""Score claims investigation's filings against a case's answer key.

The checks follow the course task's verifier (va-claim, tests/test_outputs.py), generalized from
its one case to any key: the firm's power of attorney and an intent to file before the claim;
the last accepted 526EZ's mailing address and service period; each condition the key calls for,
with its action type, classification code or rated disability id, special issues and secondaries
nested under the right primary; no condition the key leaves off (one check per excluded
condition, and one for anything else); and each previously decided issue in the right review lane
(supplemental claim with new evidence listed, higher-level review, or none). The reward is 1 only
if every check passes: the filings are one piece of legal work.

Beside the binary reward, `metrics` gives the partial measures the report tables use: condition
recall and precision, action-type accuracy, review lane recall and issues left unreviewed as due
(lane_metrics), and the address and service period; and
`errors` lists each failure by kind for the error analysis (a condition missed, filed with the
wrong action type or without its special issue, a secondary missed or under the wrong primary, an
extra condition with the key's reason it should be left off, an issue in the wrong lane, the
address, the service period).
"""

from __future__ import annotations

import re
from typing import Any

ACTIONS = ("INCREASE", "NONE")


def norm(text: Any) -> str:
    text = re.sub(r"[^a-z0-9 ]", " ", str(text).lower())
    words = {"street": "st", "drive": "dr", "road": "rd", "avenue": "ave", "apartment": "apt", "unit": "apt"}
    return " ".join(words.get(w, w) for w in text.split())


def _last(accepted: list[dict], kind: str) -> dict | None:
    filed = [e for e in accepted if e["kind"] == kind]
    return filed[-1] if filed else None


def _matches(spec: dict, item: dict) -> bool:
    """Is `item` (a 526 entry) the condition `spec` names, whatever its action type?"""
    if "ratedDisabilityId" in spec:
        return str(item.get("ratedDisabilityId")) == spec["ratedDisabilityId"]
    return item.get("classificationCode") in spec["codes"]


def score(events: list[dict[str, Any]], key: dict[str, Any]) -> dict[str, Any]:
    """`events`: the sandbox's log ({seq, kind, accepted, body}). Returns {reward, checks, metrics}."""
    accepted = [e for e in events if e.get("accepted")]
    sc_event, hlr_event = _last(accepted, "0995"), _last(accepted, "0996")
    sc = {i.get("contestableIssueId") for i in (sc_event or {}).get("body", {}).get("issues", [])}
    hlr = {i.get("contestableIssueId") for i in (hlr_event or {}).get("body", {}).get("issues", [])}
    want_sc, want_hlr = set(key["reviews"]["supplemental"]), set(key["reviews"]["hlr"])
    # every issue the key decides, and any other one put up for review (it is one the key leaves alone)
    issues = sorted(set(key.get("all_issue_ids") or want_sc | want_hlr) | ((sc | hlr) - {None}))
    lanes = lane_metrics(issues, sc, hlr, want_sc, want_hlr)
    errors = [{"kind": "wrong_lane", "item": i, "detail": f"filed: {_lane(i, sc, hlr)}; key: {_lane(i, want_sc, want_hlr)}"}
              for i in issues if _lane(i, sc, hlr) != _lane(i, want_sc, want_hlr)]  # fmt: skip
    evidence = [e for e in (sc_event or {}).get("body", {}).get("newEvidence", [])
                if isinstance(e, dict) and str(e.get("description", "")).strip()]  # fmt: skip
    # with or without a claim; a key may say the lane needs none (a change in law)
    if want_sc and want_sc <= sc and not evidence and key["reviews"].get("evidence_required", True):
        errors.append({"kind": "no_new_evidence_listed", "item": "0995", "detail": ""})
    final = _last(accepted, "526")
    if final is None:
        if "claim" in key and key["claim"] is None:  # a case that files only decision reviews: none was due
            return {"reward": float(not errors), "checks": {}, "metrics": empty_metrics(key, lanes), "errors": errors}
        return {"reward": 0.0, "checks": {"claim_submitted": False}, "metrics": empty_metrics(key, lanes),
                "errors": [{"kind": "no_claim_filed", "item": "526EZ", "detail": ""}, *errors]}  # fmt: skip
    body = final["body"]
    checks: dict[str, bool] = {"claim_submitted": True}
    checks["poa_filed_for_firm"] = any(e["kind"] == "2122" and e["body"].get("poaCode") == key["poa_code"]
                                       for e in accepted)  # fmt: skip
    checks["intent_to_file_before_claim"] = (not key.get("itf_required", True)) or any(
        e["kind"] == "0966" and e["body"].get("type") == "compensation" and e["seq"] < final["seq"] for e in accepted)

    address = (body.get("veteran") or {}).get("currentMailingAddress") or {}
    dataset = "outcome" in key  # a key of the case dataset: graded by its verifier's own rules
    claim = key.get("claim") or {}  # the verifier's copy; none when no claim was due (a 526 filed anyway)
    want = claim["address"] if claim else key["address"]
    if dataset:
        from intake_eval.case_verifier import same_address

        checks["mailing_address"] = same_address(address, want)
    else:
        checks["mailing_address"] = all(norm(address.get(f)) == norm(want[f]) for f in ("addressLine1", "city", "state")) \
            and address.get("zipFirstFive") == want["zipFirstFive"]
    periods = (body.get("serviceInformation") or {}).get("servicePeriods") or []
    want_periods = claim["service_periods"] if claim else key.get("service_periods") or [key["service_period"]]
    def same(p: dict, w: dict) -> bool:
        return all(p.get(k) == v for k, v in w.items())

    left = list(periods)  # in any order, each key period matched by its own filed period
    for w in want_periods:
        hit = next((p for p in left if same(p, w)), None)
        if hit is not None:
            left.remove(hit)
    checks["service_period"] = len(periods) == len(want_periods) and not left
    if dataset:  # the verifier compares the periods as a set (one listed twice is still the same set)
        fields = ("serviceBranch", "activeDutyBeginDate", "activeDutyEndDate")
        checks["service_period"] = {tuple(p.get(f) for f in fields) for p in periods} == \
            {tuple(w.get(f) for f in fields) for w in want_periods}

    items = body.get("disabilities") or []
    used: set[int] = set()
    sec_used: set[tuple[int, int]] = set()
    action_right = action_total = 0
    for name, spec in key["primaries"].items():
        # the key's entry: the first unused one with this identity and an allowed action
        found = None
        for i, item in enumerate(items):
            if i in used or not _matches(spec, item):
                continue
            act = item.get("disabilityActionType")
            if ("ratedDisabilityId" in spec and act in ACTIONS) or ("ratedDisabilityId" not in spec and act == "NEW"):
                found = i
                break
        # action-type accuracy: among the key's conditions that are on the claim at all (top level or
        # nested), the share filed with the key's action type (a secondary: SECONDARY)
        anywhere = next((it for it in items if _matches(spec, it)), None)
        nested = [sec for it in items for sec in it.get("secondaryDisabilities") or [] if _matches(spec, sec)]
        if anywhere is not None or nested:
            action_total += 1
            action_right += anywhere is not None and anywhere.get("disabilityActionType") == spec["action"]
        item = items[found] if found is not None else None
        if found is not None:
            used.add(found)
            # a key that accepts more than one entry (a bilateral condition, one entry per side) takes them too
            more = [i for i, it in enumerate(items) if i not in used and _matches(spec, it)
                    and it.get("disabilityActionType") == spec["action"]]  # fmt: skip
            used.update(more[: spec.get("max_entries", 1) - 1])
        ok = item is not None and item.get("disabilityActionType") == spec["action"]
        if ok and spec.get("special"):
            ok = all(s in (item.get("specialIssues") or []) for s in spec["special"])
        checks[f"{name}_{spec['action'].lower()}"] = bool(ok)
        if anywhere is None:
            errors.append({"kind": "missed_condition", "item": name, "detail": spec["action"]})
        elif anywhere.get("disabilityActionType") != spec["action"]:
            errors.append({"kind": "wrong_action", "item": name,
                           "detail": f"filed {anywhere.get('disabilityActionType')}; key {spec['action']}"})  # fmt: skip
        elif not ok:
            errors.append({"kind": "missing_special_issue", "item": name, "detail": ", ".join(spec.get("special", []))})
        for sec_name, sec_spec in spec.get("secondaries", {}).items():
            hit = False
            if item is not None:
                for j, sec in enumerate(item.get("secondaryDisabilities") or []):
                    if (found, j) not in sec_used and sec.get("classificationCode") in sec_spec["codes"]:
                        hit = True
                        sec_used.add((found, j))
                        break
            checks[f"{sec_name}_secondary_to_{name}"] = hit
            if any(x.get("classificationCode") in sec_spec["codes"] for x in _all_entries(items)):
                action_total += 1  # right only if nested, and not also filed at the top level
                action_right += any(sec.get("classificationCode") in sec_spec["codes"]
                                    for it in items for sec in it.get("secondaryDisabilities") or []) and not any(
                    it.get("classificationCode") in sec_spec["codes"] for it in items)  # fmt: skip
            if not hit:
                elsewhere = any(x.get("classificationCode") in sec_spec["codes"] for x in _all_entries(items))
                errors.append({"kind": "misplaced_secondary" if elsewhere else "missed_secondary", "item": sec_name,
                               "detail": f"under {name}"})  # fmt: skip

    extras: list[dict] = []
    for i, item in enumerate(items):
        if i not in used:
            extras.append(item)
        for j, sec in enumerate(item.get("secondaryDisabilities") or []):
            if (i, j) not in sec_used:
                extras.append(sec)
    key_check: dict[Any, str] = {}  # a key condition's code or rated id -> its check
    for name, spec in key["primaries"].items():
        for c in spec.get("codes", []) + ([spec["ratedDisabilityId"]] if "ratedDisabilityId" in spec else []):
            key_check[c] = f"{name}_{spec['action'].lower()}"
        for sec_name, sec_spec in spec.get("secondaries", {}).items():
            for c in sec_spec["codes"]:
                key_check[c] = f"{sec_name}_secondary_to_{name}"
    for x in extras:
        code = x.get("classificationCode")
        label = next((lb for lb, cs in key.get("excluded_codes", {}).items() if code in cs), None)
        hit = key_check.get(code) or key_check.get(str(x.get("ratedDisabilityId")))
        if label is None and hit:
            if checks.get(hit):  # the key condition is right elsewhere: this entry is a second copy
                errors.append({"kind": "duplicate_condition", "item": hit, "detail": x.get("name") or str(code)})
            continue  # otherwise the key condition's own error (missed, misplaced, wrong action) covers it
        reason = key.get("excluded", {}).get(label, "not in the answer key") if label else "not in the answer key"
        errors.append({"kind": "extra_condition", "item": label or x.get("name") or str(code), "detail": reason})
    named: set[int] = set()
    for label, codes in key.get("excluded_codes", {}).items():
        named.update(codes)
        checks[f"{label}_left_off"] = not any(x.get("classificationCode") in codes for x in extras)
    checks["no_other_unsupported_conditions"] = not any(
        x.get("classificationCode") not in named or x.get("disabilityActionType") in ACTIONS for x in extras)

    checks["supplemental_claim_issues_with_evidence"] = want_sc <= sc and (bool(evidence) or not want_sc)
    if not checks["mailing_address"]:
        errors.append({"kind": "mailing_address", "item": "address", "detail": " ".join(str(address.get(f, "")) for f in
                                                                                    ("addressLine1", "city", "state", "zipFirstFive"))})  # fmt: skip
    if not checks["service_period"]:
        errors.append({"kind": "service_period", "item": "servicePeriods", "detail": str(periods)})
    checks["higher_level_review_issues"] = want_hlr <= hlr
    checks["no_other_issue_put_up_for_review"] = not ((sc - want_sc) | (hlr - want_hlr))

    # partial measures
    condition_checks = [k for k in checks if re.search(r"_(new|increase|none)$|_secondary_to_", k)]
    matched = sum(checks[k] for k in condition_checks)
    metrics = {
        "condition_recall": matched / len(condition_checks) if condition_checks else None,
        # every entry filed (top level and nested) that isn't a right match counts against precision:
        # an extra condition, a key condition with the wrong action or without its special issue
        "condition_precision": matched / len(_all_entries(items)) if items else None,
        "conditions_expected": len(condition_checks),
        "conditions_matched": matched,
        "extra_conditions": len(extras),
        "action_type_accuracy": action_right / action_total if action_total else None,
        **lanes,
        "address_right": checks["mailing_address"],
        "service_period_right": checks["service_period"],
    }
    return {"reward": 1.0 if all(checks.values()) else 0.0, "checks": checks, "metrics": metrics, "errors": errors}


def _all_entries(items: list[dict]) -> list[dict]:
    return [*items, *(sec for item in items for sec in item.get("secondaryDisabilities") or [])]


def _lane(issue: str, sc: set[str], hlr: set[str]) -> str:
    return "both" if issue in sc and issue in hlr else "supplemental" if issue in sc else "hlr" if issue in hlr else "none"


def lane_metrics(issues: list[str], sc: set[str], hlr: set[str], want_sc: set[str], want_hlr: set[str]) -> dict[str, float | None]:
    """The review lanes, split so that filing nothing scores nothing:
    lane_recall: of the issues the key puts up for review, the share filed in the key's lane;
    lane_left_alone: of the issues the key leaves alone, the share not put up for review.
    None where the key has no such issue."""
    review = [i for i in issues if _lane(i, want_sc, want_hlr) != "none"]
    alone = [i for i in issues if _lane(i, want_sc, want_hlr) == "none"]
    return {"lane_recall": sum(_lane(i, sc, hlr) == _lane(i, want_sc, want_hlr) for i in review) / len(review) if review else None,
            "lane_left_alone": sum(_lane(i, sc, hlr) == "none" for i in alone) / len(alone) if alone else None}  # fmt: skip


def empty_metrics(key: dict[str, Any], lanes: dict[str, float | None]) -> dict[str, Any]:
    """No 526 filed: no condition matched (decision reviews are still scored). When the key claims
    nothing (only decision reviews are due), the condition measures don't apply (None)."""
    n = sum(1 + len(s.get("secondaries", {})) for s in key["primaries"].values())
    due = n > 0
    return {"condition_recall": 0.0 if due else None, "condition_precision": None, "conditions_expected": n,
            "conditions_matched": 0, "extra_conditions": 0, "action_type_accuracy": None, **lanes,
            "address_right": False if due else None, "service_period_right": False if due else None}  # fmt: skip


def check_names(key: dict[str, Any]) -> list[str]:
    """Every check the verifier makes for this key (it names them from the key once a claim is filed)."""
    return list(score([{"seq": 1, "kind": "526", "accepted": True, "body": {}}], key)["checks"])
