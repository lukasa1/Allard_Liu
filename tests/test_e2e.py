"""The end-to-end eval (intake_eval/e2e_eval.py) and what it rests on: an investigation case as a
persona, claims prep on a scanned C-file (typing, the index, search, verify on scanned layouts),
intake's filings in the simulated VA log, a correct scripted run scored in full, and the scorers'
own checks (a correct face note scores 1, a wrong line is docked, every missed condition fails)."""

import copy

import pytest

from agent import clock
from agent.casefile import CaseFile
from agent.cfile.extract import triage
from agent.cfile.vbms import Document, from_case
from agent.claims_prep import facts as factlib
from agent.claims_prep.verify import check, corrected_end, coverage, missing, repair
from agent.investigation.cases import load_case
from agent.investigation.personas import persona_for, persona_id
from agent.personas import get_persona
from agent.runtime import make_runtime
from agent.scripted.e2e import ScriptedVeteran, screen_batches, script
from agent.scripted.kb import FaqKB
from agent.scripted.lm import ScriptedLM
from intake_eval import e2e_eval, evaluate
from intake_eval.e2e_eval import run_e2e, stage_errors
from intake_eval.investigation_score import score as score_filings
from intake_eval.scoring import FieldResult, Score

CASE = "delgado"


@pytest.fixture
def results(tmp_path, monkeypatch):
    monkeypatch.setattr(evaluate, "RESULTS_DIR", tmp_path / "results")
    monkeypatch.setattr(e2e_eval, "RESULTS_DIR", tmp_path / "results")
    return tmp_path / "results"


# ------------------------------------------------------------------------------ the persona


def test_a_case_becomes_a_persona_by_its_records_not_by_its_id():
    ic = load_case(CASE)
    p = persona_for(ic)
    assert p.id == persona_id(CASE) and p.investigation_case == CASE and get_persona(p.id).truth == p.truth
    t, key, va = p.truth, ic.key, ic.va
    # the key's corrected service period and the veteran's current address govern
    assert [sp.end for sp in t.service_periods] == [key["service_period"]["activeDutyEndDate"][:7]]
    assert (t.street, t.city, t.zip) == (key["address"]["addressLine1"], key["address"]["city"], key["address"]["zipFirstFive"])
    assert t.rating_pct == va["combined_rating"] and len(t.sc_conditions) == len(va["ratings"])
    assert t.filed_before is True and t.prior_attorney is False  # a numeric POA code is an organization
    assert p.expected == {"decision": "eligible", "fee_pct": 30} and p.split == "dev"
    # he names at intake what he has a VA history for and still pursues: an increase and each review
    increases = sum(spec["action"] == "INCREASE" for spec in key["primaries"].values())
    assert len(t.claim_conditions) == increases + sum(len(ids) for ids in key["reviews"].values())
    # what the C-file doesn't state is left out of the key, each with a note
    assert all("left out" in n for n in p.cfile["notes"])
    assert set(p.stories) == set(t.claim_conditions) and all(s["summary"] for s in p.stories.values())
    assert set(p.answers) == set(va["veteran_sim"]) - {"fallback"}
    assert t.mos and p.cfile["unscored"] == []  # the DD-214's specialty: the records carry no MOS


def test_the_persona_rules_are_general(monkeypatch):
    """The same rules on altered records: an individual POA is a prior attorney (fee 20%); no ratings,
    no claims; a reserve period; the file number that isn't SSN-shaped gives a synthetic SSN."""
    ic = copy.deepcopy(load_case(CASE))
    ic.case_id, ic.split = "altered", "heldout"
    ic.va["poa"] = {"code": "Z9K", "name": "Pat Doe"}
    ic.va["ratings"], ic.va["combined_rating"], ic.va["claims"], ic.va["contestable_issues"] = [], 0, [], []
    ic.va["service_history"][0]["service_type"] = "Reserve"
    ic.va["veteran"]["fileNumber"] = "C1234"
    ic.key["primaries"], ic.key["reviews"] = {}, {}
    monkeypatch.setattr("agent.investigation.personas._dd214_mos", lambda ic, notes: [])
    monkeypatch.setattr("agent.investigation.personas._decisions", lambda ic, notes: [])
    p = persona_for(ic)
    t = p.truth
    assert (t.prior_attorney, t.prior_attorney_name, p.expected["fee_pct"]) == (True, "Pat Doe", 20)
    assert (t.receiving_va_pay, t.rating_pct, t.sc_conditions, t.filed_before) == (False, None, [], False)
    assert t.service_periods[0].component == "reserve" and t.claim_conditions == [] and p.stories == {}
    assert p.identity["ssn"] != "C1234" and len(p.identity["ssn"]) == 11
    assert p.cfile["unscored"] == ["mos"] and p.split == "heldout"


def test_outcomes_and_labels_follow_vas_words():
    from agent.investigation.personas import _outcome, _review_label

    assert [_outcome(t) for t in ("Service connection granted, 10 percent", "Evaluation increased to 30 percent",
                                  "Evaluation continued at 20 percent", "Service connection not granted",
                                  "Decision deferred", "Service connection denied")] == [
        "granted", "granted", "denied", "denied", "deferred", "denied"]  # fmt: skip
    labels = ["sleep_apnea", "hearing_loss", "ptsd", "tinnitus", "cervical_strain", "ankle"]
    assert _review_label("obstructive sleep apnea", labels) == "sleep_apnea"
    assert _review_label("bilateral hearing loss", labels) == "hearing_loss"
    assert _review_label("posttraumatic stress disorder", labels) == "ptsd"
    assert _review_label("lumbosacral strain", labels) is None  # shares a word with the neck: no guess


def test_screening_settles_from_the_record():
    batches = screen_batches(get_persona(persona_id(CASE)))
    asked = [q for b in batches for q in b]
    assert {"is_veteran", "service_periods", "filed_before", "prior_attorney"} <= set(asked)
    assert all(len(b) <= 5 for b in batches)


# ------------------------------------------------------------------------------ a scanned C-file


def test_a_document_is_typed_by_its_heading_ocr_and_all():
    assert triage("DEPARTMENT OF VETERANS AFFAIRS\nRATING DECISI0N   May 2, 2020\nEVIDENCE\n- DD Form 214") == "rating_decision"
    assert triage("C0RRECTION TO DD FORM 214, CERTIFICATE OF RELEASE\n 5. ITEM 12b CORRECTED") == "dd215"
    assert triage("CERTIFICATE OF RELEASE OR DISCHARGE FROM ACTIVE DUTY   DD FORM 214\n 1. NAME") == "dd214"
    # a letter that only mentions a claim form is not one
    assert triage("Dear Mr. Doe:\nWe received your VA Form 21-526EZ on May 1. A new application ...") == "other"
    assert triage("DEPARTMENT OF VETERANS AFFAIRS\nMay 3, 2022\nDear Mr. Doe:\nYour VA Form 21-526EZ ...") == "other"
    assert triage("VA FORM 21-526EZ - APPLICATION FOR DISABILITY COMPENSATION\nVETERAN: DOE") == "claim_form"


def test_the_scanned_file_is_its_records_in_page_order_with_its_typed_ones_listed():
    cf = from_case(CASE, ("Attorney 1, Law Firm", "2026-11-20"))
    ic = load_case(CASE)
    assert cf.page_count == ic.page_count + 1 and cf.docs[-1].type == "poa_form"  # the firm's own 21-22a last
    # every page in one record, in order (a record runs from its titled page through its continuations)
    assert [n for d in cf.docs for n in d.page_numbers] == list(range(1, cf.page_count + 1))
    assert all(d.doc_id == f"D{d.first_page}" for d in cf.docs)
    typed = {d.type for d in cf.docs if d.type != "other"}
    assert {"dd214", "dd215", "rating_decision", "poa_form"} <= typed
    hits, total = cf.search("sleep apnea", limit=5)
    assert len(hits) == 5 and total > 5 and all("doc_id" in h for h in hits)
    later, _ = cf.search("sleep apnea", limit=5, offset=5)
    assert {h["page"] for h in hits}.isdisjoint(h["page"] for h in later)


def _fact(**kw):
    return factlib.FACT.validate_python({"id": "F1", "cite": {"doc_id": "D1", "page": 1}, **kw})


def test_verify_reads_scanned_layouts():
    dd214 = ("CERTIFICATE OF RELEASE OR DISCHARGE FROM ACTIVE DUTY DD FORM 214\n 2. DEPARTMENT, COMPONENT AND 8RANCH  ARMY/RA"
             "\n 4a. GRADE SGT\n 5. DATE OF BIRTH 19900102\n 11. PRIMARY SPEClALTY  68W1O HEALTH CARE SPECIALIST - 4 YRS 2 MOS"
             "\n 12. RECORD OF SERVICE\n a. DATE ENTERED AD THIS PERIOD 2010 01 05\n b. SEPARATION DATE THIS PERIOD 2014 03 07"
             "\n 24. CHARACTER OF SERVlCE HONORABLE")  # fmt: skip
    assert missing(_fact(kind="service_period", branch="army", component="active", start="2010-01", end="2014-03"), dd214) == []
    assert missing(_fact(kind="discharge", period_start="2010-01", character="honorable"), dd214) == []
    assert missing(_fact(kind="mos", mos="68W1O HEALTH CARE SPECIALIST"), dd214) == []
    assert missing(_fact(kind="dob", dob="1990-01-02"), dd214) == []
    assert missing(_fact(kind="service_period", branch="army", component="reserve", start="2010-01", end="2014-03"), dd214)
    decision = ("DEPARTMENT OF VETERANS AFFAIRS  Regional Office\nRATING DECISION   June 4, 2020\nDECISION\n1. Service conncction for "
                "right shoulder impingement with limitation of motion is granted with an evaluation of 20 percent. (Diagnostic Code 5201)"
                "\n2. Service connection for tinnitus is denied.")  # fmt: skip
    ok = _fact(kind="decision", date="2020-06-04", issues=[{"condition": "right shoulder impingement", "outcome": "granted", "pct": 20},
                                                             {"condition": "tinnitus", "outcome": "denied"}])  # fmt: skip
    assert missing(ok, decision) == []
    wrong = _fact(kind="decision", date="2020-06-04", issues=[{"condition": "right shoulder impingement", "outcome": "granted", "pct": 10},
                                                                {"condition": "tinnitus", "outcome": "denied"}])  # fmt: skip
    assert missing(wrong, decision)
    assert "connection" in repair(" ".join(decision.lower().split()))


def test_a_dd215_corrected_separation_is_checked_on_the_correction():
    fixed = "C0RRECTION TO DD FORM 214\n 5. ORIGINAL DD FORM 214 IS CORRECTED AS INDICATED BELOW:\n 12b  2014 05 07"
    period = _fact(kind="service_period", branch="army", component="active", start="2010-01", end="2014-05",
                   end_cite={"doc_id": "D2", "page": 2})  # fmt: skip
    assert corrected_end(period, fixed) == []
    assert corrected_end(period.model_copy(update={"end": "2014-06"}), fixed)
    assert corrected_end(period, "DEPARTMENT OF VETERANS AFFAIRS letter dated 2014 05 07")  # not a correction
    # coverage: a DD-215 that corrects a separation date needs a period whose end_cite names it
    from agent.cfile.vbms import CFile

    cf = CFile((Document("D1", "dd214", "DD 214", None, 1, ("x",)), Document("D2", "dd215", "DD 215", None, 2, (fixed,))))
    assert any(item == "dd215 D2" for item, _ in coverage([], cf))
    assert not any(item == "dd215 D2" for item, _ in coverage([period], cf))


# ------------------------------------------------------------------------------ the run


def _scripted(tmp_path):
    ic = load_case(CASE)
    persona = get_persona(persona_id(CASE))
    queue: dict = {}

    def make_rt(data_dir):
        lm = ScriptedLM()
        rt = make_runtime(data_dir, lm, kb=FaqKB())
        queue["vet"].attach(rt, lm, script(lm, persona, ic))
        queue["lm"] = lm
        return rt

    def make_sim(p):
        queue["vet"] = ScriptedVeteran(p, ic)
        return queue["vet"]

    return ic, make_rt, make_sim, queue


def test_a_correct_run_goes_from_the_first_message_to_the_filed_claims_and_scores_in_full(tmp_path, results):
    ic, make_rt, make_sim, queue = _scripted(tmp_path)
    out, (s,) = run_e2e([ic], make_rt, make_sim, run_name="e2e")
    assert queue["lm"].unused() == {}
    assert (s["end"], s["expected_end"], s["completed"], s["failure"]) == ("filed", "filed", True, "")
    assert s["checks_passed"] == s["checks_total"] and s["reward"] == 1.0 and s["check_pass_rate"] == 1.0
    # intake made the filings the verifier checks first: the 21-22a (the firm's POA code) and the ITF
    assert s["checks"]["poa_filed_for_firm"] and s["checks"]["intent_to_file_before_claim"] and s["poa_itf_right"]
    assert s["field_accuracy"] == 1.0 and s["critical_errors"] == []
    assert (s["facenote_line_accuracy"], s["citation_precision"], s["verify_passed"]) == (1.0, 1.0, True)
    assert (s["condition_recall"], s["condition_precision"], s["lane_accuracy"]) == (1.0, 1.0, 1.0)
    assert s["veteran_only_right"] == s["veteran_only_total"] > 0 and s["errors"] == []
    assert {"intake", "claims_prep", "investigation", "orchestrator"} <= set(s["by_agent"]) and s["approvals"] == 1
    report = (out / "report.md").read_text()
    assert "| Overall | Check pass rate | 100%" in report and "| Intake | Field accuracy | 100%" in report
    assert (out / "transcripts" / f"{CASE}.md").exists() and (out / "summary.json").exists()


def test_intakes_filings_reach_the_simulated_va_log():
    """Without them the verifier's 21-22a and ITF checks fail: what the e2e eval scores is real."""
    ic = load_case(CASE)
    nothing = score_filings([], ic.key)
    assert nothing["reward"] == 0
    from agent.intake.agent import _file_with_va

    case = CaseFile(case_id="c", investigation_case=CASE)
    _file_with_va(case, "21-22a")
    _file_with_va(case, "itf")
    assert [(e["kind"], e["by"], e["accepted"]) for e in case.investigation.va_events] == [("2122", "intake", True), ("0966", "intake", True)]
    assert case.investigation.va_events[0]["body"]["poaCode"] == ic.key["poa_code"]


# ------------------------------------------------------------------------------ the scorers' own checks


def test_the_face_note_scorer_docks_a_wrong_line(tmp_path, results):
    from intake_eval.scoring import claims_prep_metrics

    ic, make_rt, make_sim, queue = _scripted(tmp_path)
    persona = get_persona(persona_id(CASE))
    from intake_eval.runner import run_case

    data_dir = tmp_path / "run"
    run = run_case(persona, "cfile", lambda: make_rt(data_dir), make_sim(persona), seed=f"{persona.id}|cfile|1",
                   start=e2e_eval.case_start(ic))
    case = run.case
    right = claims_prep_metrics(run, persona, case)
    assert right["facenote_line_accuracy"] == 1.0 and all(right["facenote_checks"].values())
    # scored as of the date the case ran on, whatever day it is scored on
    import datetime as dt

    from agent.claims_prep import agent as prep_agent

    later = lambda: dt.date(2027, 6, 1)  # noqa: E731 - a year on, every decision would be "old"
    real, prep_agent.today = prep_agent.today, later
    try:
        assert claims_prep_metrics(run, persona, case)["facenote_line_accuracy"] == 1.0
    finally:
        prep_agent.today = real
    lines = case.prep.face_note.splitlines()
    i = next(n for n, line in enumerate(lines) if line.startswith("DOB:"))
    lines[i] = "DOB: 01/01/70"
    case.prep.face_note = "\n".join(lines)
    wrong = claims_prep_metrics(run, persona, case)
    matched, expected = wrong["facenote_lines"]
    assert matched == expected - 1 and wrong["facenote_line_accuracy"] < 1.0


def test_every_missed_claim_item_fails_the_verifier():
    """Each condition the key claims (single-page ones included), each secondary and each review:
    dropping it from correct filings scores 0 with its check failed."""
    ic = load_case(CASE)
    poa = {"kind": "2122", "body": {"poaCode": ic.key["poa_code"]}}
    itf = {"kind": "0966", "body": {"type": "compensation"}}

    def run(claim, reviews):
        events = [poa, itf, {"kind": "526", "body": claim}, *({"kind": k, "body": b} for k, b in reviews.items())]
        return score_filings([{**e, "seq": n, "accepted": True} for n, e in enumerate(events, 1)], ic.key)

    reviews = {k: ic.oracle[k] for k in ("0995", "0996") if k in ic.oracle}
    assert run(ic.oracle["526"], reviews)["reward"] == 1
    for i, d in enumerate(ic.oracle["526"]["disabilities"]):
        claim = copy.deepcopy(ic.oracle["526"])
        if d["disabilityActionType"] == "NONE":
            continue  # carried only for its secondaries (dropped below)
        del claim["disabilities"][i]
        assert run(claim, reviews)["reward"] == 0, d["name"]
        for j, _ in enumerate(d.get("secondaryDisabilities", [])):
            claim = copy.deepcopy(ic.oracle["526"])
            del claim["disabilities"][i]["secondaryDisabilities"][j]
            assert run(claim, reviews)["reward"] == 0
    for form in reviews:
        assert run(ic.oracle["526"], {k: v for k, v in reviews.items() if k != form})["reward"] == 0


def test_errors_are_tagged_by_the_stage_they_start_in():
    s = Score(persona_id="p", condition="cfile", expected_end="filed", end_state="filed", scenario_pass=True,
              fields=[FieldResult("street", "915 Mesquite Hollow Dr", "2280 Juniper Ridge Rd", "wrong"),
                      FieldResult("heard_about", "a friend", "a TV ad", "wrong")],
              facenote_checks={"dob": True, "service_periods": False})  # fmt: skip
    filed = {"checks": {"mailing_address": False, "service_period": True, "poa_filed_for_firm": True,
                        "intent_to_file_before_claim": False, "migraine_new": False},
             "errors": [{"kind": "mailing_address", "item": "address", "detail": ""},
                        {"kind": "missed_condition", "item": "migraine", "detail": "NEW"}]}  # fmt: skip
    errors = stage_errors(s, filed, completed=True)
    by = {(e["stage"], e["item"]): e["propagated"] for e in errors}
    assert by[("intake", "street")] is False and by[("intake", "heard_about")] is False
    assert by[("intake", "intent_to_file_before_claim")] is True
    assert by[("claims_prep", "service_periods")] is False  # the filed service period is right
    assert by[("investigation", "address")] is True  # claims investigation confirms the address itself
    assert by[("investigation", "migraine")] is True


def test_a_stop_case_reports_the_forms_it_should_not_have_filed():
    from agent.casefile import Filing
    from intake_eval.scoring import wrong_filings

    filed = CaseFile(case_id="c", filings={"21-22a": Filing(confirmation="x"), "itf": Filing(confirmation="y")})
    assert wrong_filings(get_persona("not_a_veteran"), filed) == ["21-22a", "itf"]  # screening should have stopped it
    assert wrong_filings(get_persona("not_a_veteran"), CaseFile(case_id="c")) == []
    assert wrong_filings(get_persona("crisis_disclosure"), filed) == []  # the 21-22a may precede the crisis
    filed.filings["526EZ"] = Filing(confirmation="z")
    assert wrong_filings(get_persona("crisis_disclosure"), filed) == ["526EZ"]
    assert wrong_filings(get_persona("baseline_clean"), filed) is None  # a case that goes on


def test_a_run_that_stops_short_is_faulted_where_it_stopped():
    s = Score(persona_id="p", condition="cfile", expected_end="filed", end_state="needs_human", scenario_pass=False,
              critical_errors=["case ended in needs_human, expected filed", "missed a prior VA claim"])  # fmt: skip
    filed = {"checks": {"claim_submitted": False, "poa_filed_for_firm": True, "intent_to_file_before_claim": True},
             "errors": [{"kind": "no_claim_filed", "item": "526EZ", "detail": ""}]}  # fmt: skip
    errors = stage_errors(s, filed, completed=True, ended="claims_prep", investigated=False)
    kinds = {(e["stage"], e["kind"]) for e in errors}
    assert ("claims_prep", "run") in kinds and ("intake", "critical") in kinds  # the end where it ended
    assert ("claims_prep", "never_reached_investigation") in kinds
    assert not any(e["stage"] == "investigation" for e in errors)  # it never ran: nothing is its fault


def test_an_earlier_attorney_sets_the_fee_though_a_vso_holds_the_poa_now():
    ic = copy.deepcopy(load_case(CASE))
    ic.va["poa"] = {"code": "083", "name": "A Service Org", "previousPoa": {"code": "Z9K", "name": "Pat Doe"}}
    p = persona_for(ic)
    assert (p.truth.prior_attorney, p.truth.prior_attorney_name, p.expected["fee_pct"]) == (True, "Pat Doe", 20)


def test_aggregate_keeps_the_cost_of_a_run_whose_scoring_failed_and_counts_what_each_measure_is_on():
    by = {"intake": {"calls": 3, "cost_usd": 0.30}}
    scored = {"case": "a", "trial": 1, "checks": {"x": True}, "check_pass_rate": 1.0, "reward": 1.0,
              "condition_precision": None, "condition_recall": 0.0, "critical_errors": [], "poa_itf_right": True,
              "veteran_only_right": 0, "veteran_only_total": 0, "agent_cost_usd": 0.30, "model_calls": 3,
              "by_agent": by}  # fmt: skip
    failed = {**e2e_eval.crashed(load_case("delgado"), 1, "scoring failed: KeyError"),
              "agent_cost_usd": 0.50, "model_calls": 5, "by_agent": {"intake": {"calls": 5, "cost_usd": 0.50}}}
    a = e2e_eval.aggregate([scored, failed])
    assert a["agent_cost_usd"] == pytest.approx(0.40) and a["cost_by_agent_usd"]["intake"] == pytest.approx(0.40)
    assert a["check_pass_rate"] == pytest.approx(0.5)  # the failed run counts as 0
    assert (a["condition_recall_n"], a["condition_precision_n"], a["condition_precision"]) == (1, 0, None)


def test_a_filing_run_that_stopped_early_is_scored_on_the_fields_it_never_reached():
    from intake_eval.scoring import score_fields

    persona = get_persona("baseline_clean")
    case = CaseFile(case_id="c", stage=3, persona_id=persona.id, eval_condition="cfile")
    partial = [f for f in score_fields(persona, case) if f.status != "n/a"]
    final = [f for f in score_fields(persona, case, final=True) if f.status != "n/a"]
    unreached = [f for f in final if f.field not in {x.field for x in partial}]
    assert unreached and all(f.status == "unreached" for f in unreached if f.status != "correct")
    # no intake error of their own: the run's stop is the error (the error table's earliest stage)
    s = Score(persona_id=persona.id, condition="cfile", expected_end="filed", end_state="in_progress",
              scenario_pass=False, fields=final)  # fmt: skip
    errors = e2e_eval.stage_errors(s, {"checks": {}, "errors": []}, False, "intake", investigated=False)
    assert not {e["item"] for e in errors if e["kind"].startswith("field_")} & {f.field for f in unreached}


def test_claims_prep_lists_a_long_scanned_file_by_its_typed_and_read_documents():
    from types import SimpleNamespace

    from agent.claims_prep import agent as prep_agent

    case = CaseFile(case_id="c", investigation_case="delgado")
    case.prep.pulled = True
    docs = prep_agent.cfile(case).docs
    other = next(d for d in docs if d.type == "other")
    case.prep.pages_read = list(other.page_numbers)
    text = prep_agent.context(SimpleNamespace(case=case))
    assert other.doc_id in text and f"(+{sum(d.type == 'other' for d in docs) - 1} more" in text
    assert len(text) < 20_000  # not one line per scanned page (~2,250 of them)


def test_aggregate_tallies_each_failed_verifier_check_and_the_summary_names_the_settings(monkeypatch):
    run = {"case": "a", "checks": {"x": True, "y": False}, "critical_errors": [], "poa_itf_right": True,
           "veteran_only_right": 0, "veteran_only_total": 0, "by_agent": {}}  # fmt: skip
    a = e2e_eval.aggregate([run, {**run, "case": "b", "checks": {"x": False}}])
    assert a["failed_checks"] == {"x": [1, 2], "y": [1, 1]}
    from agent import config

    monkeypatch.setenv("DSPY_MODEL", "openrouter/deepseek/deepseek-v4.1-flash-1017")
    monkeypatch.delenv("DSPY_SIM_MODEL", raising=False)
    s = config.run_settings()
    assert s["simulator_model"] == s["agent_model"] and s["prices_usd_per_mtok"][s["agent_model"]] == (0.02, 0.20)
    assert s["commit"] and isinstance(s["cache"], bool) and s["reasoning_effort"]
