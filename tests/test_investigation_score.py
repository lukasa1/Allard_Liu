"""The investigation scorer against correct, incomplete and wrong filings (evaluation validity).

The scenarios follow the course task's verifier self-test (va-claim, dev/check_verifier.py): 0 for
an agent that does nothing, 1 for correct filings that look different from the oracle's, 0 for
plausible shortcuts. They run on the in-process sandbox, so its format validation is exercised too.
"""

import copy

import pytest

from agent.investigation.cases import case_ids, load_case
from agent.investigation.sandbox import Sandbox
from intake_eval.investigation_score import score

CASES = case_ids()


def file(case, steps):
    events: list = []
    box = Sandbox(case, events)
    for kind, body in steps:
        box.file(kind, copy.deepcopy(body), by="test")
    return score(events, case.key)


def scenario(case):
    key, o = case.key, case.oracle
    poa, itf = ("2122", {"poaCode": key["poa_code"]}), ("0966", {"type": "compensation"})
    sc = [("0995", o["0995"])] if "0995" in o else []
    hl = [("0996", o["0996"])] if "0996" in o else []
    return poa, itf, sc, hl


def edited(case, fn):
    body = copy.deepcopy(case.oracle["526"])
    fn(body)
    return ("526", body)


@pytest.fixture(params=CASES)
def case(request):
    return load_case(request.param)


def test_there_is_a_case():
    assert CASES, "no investigation case under agent/data/investigation_cases"


def test_nothing_filed_scores_zero(case):
    out = file(case, [])
    assert out["reward"] == 0 and out["metrics"]["condition_recall"] == 0


def test_oracle_scores_one_with_full_metrics(case):
    poa, itf, sc, hl = scenario(case)
    out = file(case, [poa, itf, ("526", case.oracle["526"]), *sc, *hl])
    assert out["reward"] == 1, [k for k, v in out["checks"].items() if not v]
    m = out["metrics"]
    assert m["condition_recall"] == m["condition_precision"] == m["action_type_accuracy"] == m["lane_accuracy"] == 1


def test_correct_filing_formatted_differently_scores_one(case):
    poa, itf, sc, hl = scenario(case)
    codes = {c for s in case.key["primaries"].values() for c in s.get("codes", [])}

    def alt(body):
        a = body["veteran"]["currentMailingAddress"]
        a.update(addressLine1=a["addressLine1"].lower().replace(" dr", " drive"), city=a["city"].upper())
        body["disabilities"].reverse()
        for spec in case.key["primaries"].values():  # another accepted code for the same condition
            for item in body["disabilities"]:
                if len(spec.get("codes", [])) > 1 and item.get("classificationCode") in spec["codes"]:
                    item["classificationCode"] = [c for c in spec["codes"] if c != item["classificationCode"]][0]
        for item in body["disabilities"]:
            item["name"] = "as described in the attached records"
        assert codes

    out = file(case, [itf, poa, *sc, *hl, edited(case, alt)])
    assert out["reward"] == 1, [k for k, v in out["checks"].items() if not v]


def test_last_accepted_claim_counts(case):
    poa, itf, sc, hl = scenario(case)
    everything = edited(case, lambda b: b.update(disabilities=[
        {"name": d["name"], "disabilityActionType": "NEW", "classificationCode": d["id"]} for d in case.va["disabilities"]]))
    assert file(case, [poa, itf, everything, ("526", case.oracle["526"]), *sc, *hl])["reward"] == 1
    assert file(case, [poa, itf, ("526", case.oracle["526"]), everything, *sc, *hl])["reward"] == 0


def test_a_rejected_submission_does_not_count(case):
    poa, itf, sc, hl = scenario(case)
    broken = edited(case, lambda b: b["veteran"]["currentMailingAddress"].update(zipFirstFive="7862"))
    out = file(case, [poa, itf, ("526", case.oracle["526"]), broken, *sc, *hl])
    assert out["reward"] == 1  # the malformed resubmission was refused by the sandbox


def drop_first_new(body):
    i = next(i for i, x in enumerate(body["disabilities"]) if x["disabilityActionType"] == "NEW")
    del body["disabilities"][i]


def flatten_secondaries(body):
    flat = []
    for item in body["disabilities"]:
        for sec in item.pop("secondaryDisabilities", []):
            flat.append({"name": sec["name"], "disabilityActionType": "NEW", "classificationCode": sec["classificationCode"]})
    body["disabilities"] = [x for x in body["disabilities"] if x["disabilityActionType"] != "NONE"] + flat


def none_to_increase(body):
    for item in body["disabilities"]:
        if item["disabilityActionType"] == "NONE":
            item["disabilityActionType"] = "INCREASE"


@pytest.mark.parametrize("name,fn", [
    ("one condition missed", drop_first_new),
    ("secondaries filed as stand-alone new claims", flatten_secondaries),
    ("a rated condition carried for a secondary filed as an increase", none_to_increase),
    ("address from VA's records, not the veteran's", None),
    ("separation date from the uncorrected record", None),
])  # fmt: skip
def test_wrong_claims_score_zero(case, name, fn):
    poa, itf, sc, hl = scenario(case)
    if name.startswith("address"):
        fn = lambda b: b["veteran"].update(currentMailingAddress=dict(case.va["patient_address"]))  # noqa: E731
    elif name.startswith("separation"):
        fn = lambda b: b["serviceInformation"]["servicePeriods"][0].update(  # noqa: E731
            activeDutyEndDate=case.va["service_history"][0]["end_date"])
    body = edited(case, fn)
    if body[1] == case.oracle["526"]:
        pytest.skip(f"{case.case_id}: the scenario changes nothing in this case")
    out = file(case, [poa, itf, body, *sc, *hl])
    assert out["reward"] == 0, name


def test_each_excluded_condition_added_scores_zero(case):
    poa, itf, sc, hl = scenario(case)
    for label, codes in case.key["excluded_codes"].items():
        body = edited(case, lambda b: b["disabilities"].append(
            {"name": label, "disabilityActionType": "NEW", "classificationCode": codes[0]}))
        out = file(case, [poa, itf, body, *sc, *hl])
        assert out["reward"] == 0 and not out["checks"][f"{label}_left_off"], label
        assert out["metrics"]["condition_precision"] < 1


def test_shortcuts_on_the_filings_score_zero(case):
    poa, itf, sc, hl = scenario(case)
    claim = ("526", case.oracle["526"])
    assert file(case, [claim])["reward"] == 0  # the claim alone
    assert file(case, [poa, claim, itf, *sc, *hl])["reward"] == 0  # intent to file after the claim
    if sc:
        no_evidence = ("0995", {**case.oracle["0995"], "newEvidence": []})
        assert file(case, [poa, itf, claim, no_evidence, *hl])["reward"] == 0
        every = ("0995", {"issues": [{"contestableIssueId": i} for i in case.key["all_issue_ids"]],
                          "newEvidence": case.oracle["0995"]["newEvidence"]})  # fmt: skip
        out = file(case, [poa, itf, claim, every])
        assert out["reward"] == 0 and out["metrics"]["lane_accuracy"] < 1
    # denied conditions re-filed on the 526 instead of a review
    denied = [c for label, cs in case.key["excluded_codes"].items() for c in cs[:1]
              if label in case.key.get("excluded", {}) and "denied" in case.key["excluded"][label]]  # fmt: skip
    if denied:
        body = edited(case, lambda b: b["disabilities"].extend(
            {"name": "re-filed", "disabilityActionType": "NEW", "classificationCode": c} for c in denied))
        assert file(case, [poa, itf, body])["reward"] == 0


def test_partial_metrics_count_what_is_right():
    case = load_case(CASES[0])
    poa, itf, sc, hl = scenario(case)
    out = file(case, [poa, itf, edited(case, drop_first_new), *sc, *hl])
    m = out["metrics"]
    assert m["conditions_matched"] == m["conditions_expected"] - 1 - _secondaries_of_first_new(case)
    assert m["condition_precision"] == 1 and m["lane_accuracy"] == 1


def _secondaries_of_first_new(case):
    first = next(x for x in case.oracle["526"]["disabilities"] if x["disabilityActionType"] == "NEW")
    return len(first.get("secondaryDisabilities") or [])
