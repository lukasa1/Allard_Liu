"""Claims investigation's correct run of a case, as scripted model turns (no model, no key).

`script(lm, case)` queues, on a ScriptedLM, the turns a correct run takes through the real runtime,
tools and guards: the orchestrator hands the case to claims investigation; claims investigation
looks up VA's records, reads the C-file pages the answer key rests on and records its findings,
then asks the veteran about the address and each item; with the veteran's answer it records the
confirmations, drafts the case's oracle filings and asks for approval; once the attorney approves
it files and reports back. `intake eval-investigation --scripted` runs it to check the pipeline and
the scorer end to end, and the tests use the same calls.
"""

from __future__ import annotations

from agent.investigation.agent import MAX_ROUTINE
from agent.investigation.cases import InvestigationCase
from agent.scripted.lm import Call, ScriptedLM, call, final

GOAL = "Review the file, confirm each claim and appeal with the veteran, draft and file once the attorney approves."


def oracle_calls(case: InvestigationCase) -> list[Call]:
    """The confirmations, drafts and approval request that file the case's oracle (after the
    file review, which lists the diagnoses)."""
    claim = case.oracle.get("526")  # none when only decision reviews are filed
    items = [{"item": "mailing address", "wants": True, "address": claim["veteran"]["currentMailingAddress"]}] if claim else []
    entries = []
    for d in claim["disabilities"] if claim else []:
        e = {"name": d["name"], "action": d["disabilityActionType"], "special_issues": d.get("specialIssues", [])}
        if d["disabilityActionType"] == "NEW":
            e["classification_code"] = d["classificationCode"]
        else:
            e["rated_disability_id"] = d["ratedDisabilityId"]
        if d["disabilityActionType"] != "NONE":
            items.append({"item": d["name"], "wants": True})
            e["confirmation"] = f"C{len(items)}"
        e["secondaries"] = []
        for s in d.get("secondaryDisabilities", []):
            items.append({"item": s["name"], "wants": True})
            e["secondaries"].append({"name": s["name"], "classification_code": s["classificationCode"],
                                     "confirmation": f"C{len(items)}"})  # fmt: skip
        entries.append(e)
    reviews = []
    for form, lane in (("0995", "supplemental_claim"), ("0996", "higher_level_review")):
        if form not in case.oracle:
            continue
        issues = []
        for issue in case.oracle[form]["issues"]:
            items.append({"item": issue["contestableIssueId"], "wants": True})
            issues.append({"contestable_issue_id": issue["contestableIssueId"], "confirmation": f"C{len(items)}"})
        reviews.append(call("draft_review", lane=lane, issues=issues, new_evidence=case.oracle[form].get("newEvidence", [])))
    draft = [call("draft_526", address_confirmation="C1", service_periods=claim["serviceInformation"]["servicePeriods"],
                  disabilities=entries)] if claim else []  # fmt: skip
    return [
        call("record_confirmations", items=items),
        *draft,
        *reviews,
        call("request_approval", summary="The 526EZ and the decision reviews the firm's policy calls for."),
    ]  # fmt: skip


def review_calls(case: InvestigationCase) -> list[Call]:
    """A short file review: VA's records, the diagnosis index, one search, a read and a finding per
    claimed condition, then what completes the review (`complete_review`)."""
    calls = [call("va_lookup", what=w) for w in ("disability_rating", "contestable_issues", "service_history", "poa", "itf")]
    calls += [call("list_diagnoses"), call("search_cfile", query="DD 215 correction"), call("read_pages", pages=[1])]
    findings = [{"condition": d["name"], "pages": [1], "va_records": [],
                 "proposal": {"NEW": "claim_new", "INCREASE": "claim_increase", "NONE": "carry_rated_for_secondary"}[d["disabilityActionType"]],
                 "reason": "meets the policy test (scripted run)"} for d in _disabilities(case)]  # fmt: skip
    return calls + [call("record_findings", findings=findings), *complete_review(case)]


def complete_review(case: InvestigationCase) -> list[Call]:
    """What the 526EZ's guard checks, done the short way: a finding naming each rated disability
    and each decided issue, and every diagnosis-index entry marked routine (after list_diagnoses)."""
    findings = [{"condition": r["diagnostic_text"], "va_records": [f"disability_rating {r['rated_disability_id']}"],
                 "proposal": "leave_off", "reason": "reviewed (scripted run)"} for r in case.va.get("ratings", [])]
    findings += [{"condition": d["issue"], "va_records": [f"contestable_issues {d['id']}"], "proposal": "no_review",
                  "reason": "reviewed (scripted run)"} for d in case.va.get("contestable_issues", [])]  # fmt: skip
    calls = [call("record_findings", findings=findings)] if findings else []
    index = [g["id"] for g in case.diagnoses()]
    calls += [call("mark_routine", entries=index[i: i + MAX_ROUTINE], why="reviewed (scripted run)")
              for i in range(0, len(index), MAX_ROUTINE)]  # fmt: skip
    return calls


def _disabilities(case: InvestigationCase) -> list[dict]:
    return (case.oracle.get("526") or {}).get("disabilities", [])


def question(case: InvestigationCase) -> str:
    names = [d["name"] for d in _disabilities(case)]
    names += [s["name"] for d in _disabilities(case) for s in d.get("secondaryDisabilities", [])]
    issues = {i["id"]: i["issue"] for i in case.va.get("contestable_issues", [])}
    reviews = [issues.get(i["contestableIssueId"], i["contestableIssueId"]) for f in ("0995", "0996")
               for i in (case.oracle.get(f) or {}).get("issues", [])]  # fmt: skip
    asks = [f"Do you want to claim your {name}?" for name in names] + [f"Do you want us to appeal the decision on your {r}?" for r in reviews]
    first = ["What is your current mailing address?"] if "526" in case.oracle else []
    return "I've finished reviewing your file. " + "\n".join(f"{n}. {q}" for n, q in enumerate(first + asks, 1))


def script(lm: ScriptedLM, case: InvestigationCase) -> None:
    lm.turn("orchestrator", call("run_investigation", goal=GOAL), final())
    lm.turn("investigation", *review_calls(case), final(reply=question(case)))
    lm.turn("investigation", *oracle_calls(case), final(reply="Thank you. I've sent your claim to our attorney to approve."))
    lm.turn("investigation", call("submit_filings"),
            final(reply="Your claim and decision reviews are filed with VA. VA will write to you as it works on them.",
                  result={"finished": "claims filed", "wrote": ["investigation", "filings"]}))  # fmt: skip
    lm.turn("orchestrator", final())
