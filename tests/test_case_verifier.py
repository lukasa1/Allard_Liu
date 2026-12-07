"""The dataset's verifier as the eval runs it (intake_eval/case_verifier.py) against the original
(tests/data/va_claim_verifier.py, the dataset's tests/test_outputs.py as shipped): the same checks,
passed or failed alike, on each case's reference filings, on nothing filed, and on wrong filings
(evaluation validity)."""

import copy
import importlib.util
import io
import json

import pytest

from agent.investigation.cases import case_ids, load_case
from intake_eval import case_verifier
from intake_eval.e2e_eval import INTAKE_CHECKS, filings_score, role

DATASET = [c for c in case_ids() if "outcome" in load_case(c).key]
REFERENCE = __import__("pathlib").Path(__file__).parent / "data" / "va_claim_verifier.py"


def original(events, key, tmp_path, monkeypatch):
    """The shipped verifier's checks on `events` ({name: (passed, dimension)}), its sandbox read stubbed."""
    tests = tmp_path / "tests"
    tests.mkdir(exist_ok=True)
    (tests / "grader_token.txt").write_text("token\n")
    (tests / "expected.json").write_text(json.dumps(key))
    monkeypatch.setenv("VERIFIER_TESTS", str(tests))
    monkeypatch.setenv("VERIFIER_OUT", str(tmp_path / "out"))
    spec = importlib.util.spec_from_file_location("va_claim_verifier", REFERENCE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module.urllib.request, "urlopen", lambda *a, **k: io.BytesIO(json.dumps({"events": events}).encode()))
    module.main()
    return {n: (c["passed"], c["dimension"]) for n, c in json.loads((tmp_path / "out" / "checks.json").read_text())["checks"].items()}


def variants(case):
    """Reference filings, nothing filed, and wrong filings: each filing dropped, the claim's address
    and service dates wrong, an extra condition, an issue in the wrong lane."""
    ref = case_verifier.oracle_events(case.oracle)
    yield "reference", ref
    yield "nothing", []
    for i, e in enumerate(ref):
        yield f"without {e['kind']}", [x for j, x in enumerate(ref) if j != i]
    for i, e in enumerate(ref):
        if e["kind"] == "526":
            bad = copy.deepcopy(ref)
            bad[i]["body"]["veteran"]["currentMailingAddress"]["addressLine1"] = "1 Wrong Street"
            bad[i]["body"]["serviceInformation"]["servicePeriods"][0]["activeDutyEndDate"] = "1999-01-01"
            yield "wrong address and service date", bad
            extra = copy.deepcopy(ref)
            extra[i]["body"]["disabilities"].append({"name": "extra", "disabilityActionType": "NEW", "classificationCode": 9999})
            yield "an extra condition", extra
        if e["kind"] in ("0995", "0996"):
            swapped = copy.deepcopy(ref)
            swapped[i]["kind"] = "0996" if e["kind"] == "0995" else "0995"
            yield "an issue in the wrong lane", swapped


@pytest.mark.parametrize("cid", DATASET)
def test_the_eval_grades_every_filing_set_as_the_dataset_verifier_does(cid, tmp_path, monkeypatch):
    case = load_case(cid)
    for name, events in variants(case):
        assert case_verifier.grade(events, case.key) == original(events, case.key, tmp_path, monkeypatch), name


@pytest.mark.parametrize("cid", DATASET)
def test_the_reference_filings_pass_every_in_scope_check_and_nothing_filed_passes_few(cid):
    case = load_case(cid)
    if role(case) != "file":
        pytest.skip("a stop case or one out of scope: scored on where it ended")
    ref = case_verifier.score(case_verifier.oracle_events(case.oracle), case.key, case.oracle)
    assert ref["checks"] and all(ref["checks"].values())
    none = case_verifier.score([], case.key, case.oracle)["checks"]
    assert set(none) == set(ref["checks"])  # one fixed list per case
    assert not all(none.values())


def test_out_of_scope_checks_are_the_work_the_system_does_not_do():
    assert not case_verifier.in_scope("case_memo_submitted")
    assert not case_verifier.in_scope("memo_fee_percent") and not case_verifier.in_scope("review_knee_error_call")
    assert not case_verifier.in_scope("va_contact_address_updated") and not case_verifier.in_scope("board_appeal_issues")
    for name in ("poa_filed_for_firm", "intent_to_file_before_claim", "claim_submitted", "mailing_address",
                 "service_periods", "tinnitus_new", "no_other_conditions_on_claim", "supplemental_claim_issues",
                 "higher_level_review_issues", "no_526_filed", "no_duplicate_intent_to_file"):  # fmt: skip
        assert case_verifier.in_scope(name), name


@pytest.mark.parametrize("cid", DATASET)
def test_the_eval_s_check_rate_is_the_verifier_s_and_intake_s_filings_are_graded_apart(cid):
    case = load_case(cid)
    if role(case) != "file":
        pytest.skip("a stop case or one out of scope: scored on where it ended")
    intake = case_verifier.intake_only(case.key)
    for events in ([], intake, case_verifier.oracle_events(case.oracle)):
        scored = filings_score(case, events)
        assert scored["checks"] == case_verifier.score(events, case.key, case.oracle)["checks"]
    # intake's filings alone: right as intake's (the stage table), whatever the claim's checks say
    scored = filings_score(case, intake)
    assert scored["intake_checks"] and all(scored["intake_checks"].values())
    assert set(scored["intake_checks"]) <= set(INTAKE_CHECKS) & set(scored["checks"])
    assert scored["floor"] == sum(scored["checks"].values()) / len(scored["checks"])


@pytest.mark.parametrize("cid", [c for c in DATASET if load_case(c).key.get("claim") is None
                                 and (load_case(c).key.get("reviews") or {}).get("supplemental")
                                 and load_case(c).key["reviews"].get("evidence_required", True)])
def test_a_review_only_supplemental_claim_with_no_evidence_is_blamed_on_a_stage(cid):
    case = load_case(cid)
    if role(case) != "file":
        pytest.skip("a stop case or one out of scope")
    events = copy.deepcopy(case_verifier.oracle_events(case.oracle))
    for e in events:
        if e["kind"] == "0995":
            e["body"]["newEvidence"] = []
    scored = filings_score(case, events)
    assert not all(scored["checks"].values())
    assert any(e["kind"] == "no_new_evidence_listed" for e in scored["errors"])


@pytest.mark.parametrize("cid", [c for c in DATASET if (load_case(c).key.get("reviews") or {}).get("supplemental")
                                 and not load_case(c).key["reviews"].get("evidence_required", True)])
def test_a_supplemental_claim_that_needs_no_evidence_is_not_blamed_for_none(cid):
    case = load_case(cid)
    events = copy.deepcopy(case_verifier.oracle_events(case.oracle))
    for e in events:
        if e["kind"] == "0995":
            e["body"]["newEvidence"] = []
    assert not any(e["kind"] == "no_new_evidence_listed" for e in filings_score(case, events)["errors"])


def test_an_older_key_grades_the_21_22a_whether_or_not_a_claim_followed():
    old = [c for c in case_ids() if "outcome" not in load_case(c).key]
    assert old
    for cid in old:
        case = load_case(cid)
        intake = case_verifier.intake_only({"poa_code": case.key["poa_code"]})
        checks = filings_score(case, intake)["checks"]
        if "poa_filed_for_firm" in checks:
            assert checks["poa_filed_for_firm"] and not checks.get("claim_submitted", False)


@pytest.mark.parametrize("cid", [c for c in DATASET if load_case(c).key.get("claim")])
def test_a_claim_the_verifier_passes_on_address_and_periods_is_not_blamed_for_them(cid):
    case = load_case(cid)
    if role(case) != "file":
        pytest.skip("a stop case or one out of scope")
    events = copy.deepcopy(case_verifier.oracle_events(case.oracle))
    claim = next(e for e in events if e["kind"] == "526")["body"]
    address = claim["veteran"]["currentMailingAddress"]
    for word, short in (("North", "N"), ("South", "S"), ("East", "E"), ("West", "W"), ("Lane", "Ln"), ("Court", "Ct")):
        address["addressLine1"] = address["addressLine1"].replace(word, short)
    periods = claim["serviceInformation"]["servicePeriods"]
    periods.append(dict(periods[0]))  # one period listed twice: the same set
    scored = filings_score(case, events)
    assert scored["checks"]["mailing_address"] and scored["checks"]["service_periods"]
    assert not any(e["kind"] in ("mailing_address", "service_period") for e in scored["errors"])


@pytest.mark.parametrize("cid", [c for c in DATASET if load_case(c).key.get("claim") is None])
def test_a_claim_filed_where_none_was_due_is_scored_not_crashed(cid):
    case = load_case(cid)
    if role(case) != "file":
        pytest.skip("a stop case or one out of scope")
    claim = {"seq": 99, "kind": "526", "accepted": True, "body": {"veteran": {"currentMailingAddress": {}},
             "serviceInformation": {"servicePeriods": []}, "disabilities": []}}  # fmt: skip
    scored = filings_score(case, [*case_verifier.oracle_events(case.oracle), claim])
    assert not scored["checks"]["no_526_filed"]
    assert any(e["kind"] == "mailing_address" for e in scored["errors"])  # the stray claim's own errors are named
