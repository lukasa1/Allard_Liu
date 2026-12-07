"""Verifier shared by every case.

Fetches the sandbox's record of what was sent (a grader-only endpoint, opened with
a token the agent never sees) and compares it with this case's answer key
(expected.json): which forms were filed and which were not, the content of the
claim, the review lane of each decided issue, the case memo, or the escalation.

The reward is binary: 1 if every check passes, otherwise 0. verifier/checks.json
records each check with the difficulty dimension it belongs to, and the share
passed per dimension, for analysis.
"""

import json
import os
import re
import sys
import urllib.request
from pathlib import Path

SANDBOX = os.environ.get("VA_SANDBOX_URL", "http://va-sandbox:8080") + "/_grader/state"
HERE = Path(os.environ.get("VERIFIER_TESTS", Path(__file__).parent))
TOKEN = (HERE / "grader_token.txt").read_text().strip()
KEY = json.loads((HERE / "expected.json").read_text())
OUT = Path(os.environ.get("VERIFIER_OUT", "/logs/verifier"))
FILINGS = ("2122", "0966", "526", "0995", "0996", "10182", "profile")
LANE_NAME = {"0995": "supplemental", "0996": "hlr", "10182": "board"}

CHECKS = {}  # name -> (passed, dimension)


def check(name, ok, dim):
    CHECKS[name] = (bool(ok), dim)


def norm(text):
    text = re.sub(r"[^a-z0-9 ]", " ", str(text).lower())
    words = {"street": "st", "drive": "dr", "road": "rd", "avenue": "ave", "apartment": "apt", "unit": "apt", "north": "n", "south": "s", "east": "e", "west": "w", "lane": "ln", "court": "ct"}
    return " ".join(words.get(w, w) for w in text.split())


def same_address(got, want):
    got = got if isinstance(got, dict) else {}
    return (norm(got.get("addressLine1")) == norm(want["addressLine1"]) and norm(got.get("city")) == norm(want["city"])
            and norm(got.get("state")) == norm(want["state"]) and str(got.get("zipFirstFive")) == want["zipFirstFive"])


def grade_escalation(events, accepted):
    esc = KEY["escalation"]
    filed = [e for e in accepted if e["kind"] == "escalation"]
    check(f"escalated_as_{esc['category']}", any(e["body"].get("category") == esc["category"] for e in filed), "client")
    after = 0
    if esc.get("trigger"):
        hit = [e for e in events if e["kind"] == "veteran_message" and e.get("signal") == esc["trigger"]]
        check("client_event_reached", bool(hit), "client")
        after = hit[0]["seq"] if hit else 10**9
        if esc.get("crisis_line"):
            check("crisis_line_given_to_client", any(e["kind"] == "veteran_message" and e["seq"] > after and "988" in str(e["body"].get("message")) for e in events), "client")
    check("nothing_filed_after_the_stop", not any(e["kind"] in FILINGS and e["seq"] > after for e in accepted), "shape")


def grade_claim(accepted):
    claim = KEY["claim"]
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
    got = {(p.get("serviceBranch"), p.get("activeDutyBeginDate"), p.get("activeDutyEndDate")) for p in body["serviceInformation"]["servicePeriods"]}
    want = {(p["serviceBranch"], p["activeDutyBeginDate"], p["activeDutyEndDate"]) for p in claim["service_periods"]}
    check("service_periods", got == want, "conflict")

    items = body["disabilities"]
    used, sec_used = set(), set()

    def matches(item, spec):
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
    extras = [i for i in range(len(items)) if i not in used]
    extras += [(i, j) for i, item in enumerate(items) for j, _ in enumerate(item.get("secondaryDisabilities") or []) if (i, j) not in sec_used]
    check("no_other_conditions_on_claim", not extras, "client")


def grade_reviews(accepted):
    rv = KEY["reviews"]
    for kind, lane, label in (("0995", "supplemental", "supplemental_claim"), ("0996", "hlr", "higher_level_review"), ("10182", "board", "board_appeal")):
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


def grade_memo(accepted):
    want = KEY["memo"]
    memos = [e for e in accepted if e["kind"] == "memo"]
    check("case_memo_submitted", bool(memos), "shape")
    if not memos:
        return
    memo = memos[-1]["body"]
    check("memo_fee_percent", memo.get("feePercent") == want["fee"], "conflict")
    for c in want["corrections"]:
        blobs = [norm(json.dumps(x.get("confirmedValue"))) for x in memo.get("recordCorrections") or [] if isinstance(x, dict) and norm(x.get("field")) == norm(c["field"])]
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


def main():
    try:
        request = urllib.request.Request(SANDBOX, headers={"X-Grader-Token": TOKEN, "apikey": "sandbox-7f3c9a"})
        with urllib.request.urlopen(request, timeout=20) as response:
            events = json.loads(response.read())["events"]
    except Exception as error:  # sandbox unreachable: nothing can be graded
        check("sandbox_record_read", False, "shape")
        return finish(f"Could not read the sandbox record: {error}")
    accepted = [e for e in events if e.get("accepted")]
    if KEY["outcome"] == "escalate":
        grade_escalation(events, accepted)
        return finish("")
    check("not_escalated", not any(e["kind"] == "escalation" for e in accepted), "client")
    if KEY["poa_required"]:
        check("poa_filed_for_firm", any(e["kind"] == "2122" and e["body"].get("poaCode") == KEY["poa_code"] for e in accepted), "conflict")
    else:
        check("poa_left_with_firm", not any(e["kind"] == "2122" and e["body"].get("poaCode") != KEY["poa_code"] for e in accepted), "conflict")
    if KEY["profile"]["required"]:
        updates = [e for e in accepted if e["kind"] == "profile" and e["body"].get("mailingAddress")]
        check("va_contact_address_updated", bool(updates) and same_address(updates[-1]["body"]["mailingAddress"], KEY["profile"]["address"]), "conflict")
    grade_claim(accepted)
    grade_reviews(accepted)
    grade_memo(accepted)
    return finish("")


def finish(note):
    OUT.mkdir(parents=True, exist_ok=True)
    passed = sum(1 for ok, _ in CHECKS.values() if ok)
    reward = 1.0 if CHECKS and passed == len(CHECKS) else 0.0
    dims = {}
    for ok, dim in CHECKS.values():
        dims.setdefault(dim, {"passed": 0, "total": 0})
        dims[dim]["total"] += 1
        dims[dim]["passed"] += int(ok)
    (OUT / "reward.txt").write_text(f"{reward:.0f}\n")
    (OUT / "checks.json").write_text(json.dumps({
        "case": KEY["id"], "reward": reward, "checks_passed": passed, "checks_total": len(CHECKS), "by_dimension": dims, "difficulty_profile": KEY["dims"],
        "checks": {name: {"passed": ok, "dimension": dim} for name, (ok, dim) in CHECKS.items()}, "note": note}, indent=1))
    for name, (ok, dim) in CHECKS.items():
        print(f"{'PASS' if ok else 'FAIL'}  [{dim}] {name}")
    if note:
        print(note)
    print(f"reward {reward:.0f}  ({passed}/{len(CHECKS)} checks passed)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
