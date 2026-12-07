"""The case dataset end to end: each case's persona from its own persona file, claims prep's reading
of its scanned C-file (multi-page records, OCR-tolerant checks), intake's filings against VA's
records, and a correct scripted run of each kind of case (a claim, decision reviews only, a stop)
scored in full. No model, no key, no cost."""

import pytest
import yaml

from agent import clock
from agent.casefile import CaseFile
from agent.cfile.vbms import case_docs, continues
from agent.claims_prep.facts import build, load
from agent.claims_prep.verify import _label, _period_gaps, check, discharges, ocr_literal, repair
from agent.investigation.cases import CASES_DIR, case_ids, load_case
from agent.investigation.personas import PERSONA_FILE
from agent.personas import get_persona, load_persona
from agent.scripted.prep import the_cfile, truth_batch
from intake_eval.e2e_eval import case_start, role
from poa_skill.service import load_representative

SHIPPED = [c for c in case_ids() if (CASES_DIR / c / PERSONA_FILE).exists()]
FILING = [c for c in SHIPPED if role(load_case(c)) == "file"]


# ------------------------------------------------------------------------------ the persona


@pytest.mark.parametrize("cid", SHIPPED)
def test_a_shipped_persona_is_the_case_veteran_with_the_face_note_key_from_the_c_file(cid):
    ic, p = load_case(cid), get_persona(f"e2e-{cid}")
    source = yaml.safe_load((CASES_DIR / cid / PERSONA_FILE).read_text())
    assert p.investigation_case == cid
    # dev when the case or the intake persona its veteran plays was developed against
    own = __import__("agent.personas", fromlist=["PERSONAS_DIR"]).PERSONAS_DIR / f"{cid}.yaml"
    assert p.split == ("dev" if ic.split == "dev" or (own.exists() and load_persona(own).split == "dev") else "heldout")
    assert p.truth.first_name == load_persona(CASES_DIR / cid / PERSONA_FILE).truth.first_name
    assert p.expected_decision == (source.get("expected") or {}).get("decision", "eligible")
    assert p.answers and "fallback" not in p.answers
    # the key's service periods (the DD-214s) fix the dates; the veteran's months may be looser
    keyed = ic.key.get("service_periods") or []
    for sp, k in zip(p.truth.service_periods, keyed):
        assert (sp.start, sp.end) == (k["activeDutyBeginDate"][:7], k["activeDutyEndDate"][:7])


@pytest.mark.parametrize("cid", FILING)
def test_the_face_note_key_read_from_the_c_file_matches_the_generator_s_decisions(cid):
    """The key is derived from the case's records with general rules; where the persona file lists
    the decisions it was generated from, they agree date by date and outcome by outcome."""
    listed = (yaml.safe_load((CASES_DIR / cid / PERSONA_FILE).read_text()).get("cfile") or {}).get("decisions")
    if not listed:
        pytest.skip("the persona file lists no decisions")
    derived = get_persona(f"e2e-{cid}").cfile["decisions"]
    assert {str(d["decision_date"]): sorted(i["outcome"] for i in d["issues"]) for d in listed} == \
        {d["decision_date"]: sorted(i["outcome"] for i in d["issues"]) for d in derived}


# ------------------------------------------------------------------------------ claims prep


@pytest.mark.parametrize("cid", FILING)
def test_a_correct_face_note_of_every_case_passes_verify(cid):
    """The facts a correct reading records, cited to the pages that show them, pass verify on each
    case's scanned C-file: verify's checks hold up to the scan's noise, not one file's layout."""
    ic, pid = load_case(cid), f"e2e-{cid}"
    with clock.pinned("test", case_start(ic)):
        table = load([{**f, "id": f"F{n}"} for n, f in enumerate(truth_batch(pid), 1)])
        cf, cites = build(table, load_representative())
        from agent.cfile.facenote import render

        note = render(cf, fee_pct=get_persona(pid).expected.get("fee_pct", 30), itf_date=ic.case_date, intake_dob=None)
        assert [str(f) for f in check(note, cites, table, the_cfile(pid), {"fee_agreement": True, "itf": True})] == []


def test_a_page_continues_a_va_decision_only_when_it_runs_on_to_it():
    from agent.cfile.vbms import Document

    def doc(kind, last_page):
        return Document("D1", kind, "", None, 1, (last_page,))

    broke = doc("rating_decision", "3. Service connection for a made-up condition is denied. Because the record")
    whole = doc("rating_decision", "Your combined evaluation is 20 percent.")
    assert continues("shows no current disability, service connection is denied.", broke)
    assert continues("If you disagree with this decision you have one year to ask for a review (VA Form 20-0996)", whole)
    assert not continues("Patient seen today for a follow-up visit.", whole)  # the decision had ended
    assert not continues("Department of Veterans Affairs\nRATING DECISION   May 1, 2024", broke)  # a titled record
    assert not continues("Dana Example, MD   Example Clinic, Springfield", whole)  # a letterhead
    assert not continues("shows no current disability.", doc("other", "a clinic note that runs"))  # notes stand alone
    assert not continues("is denied.", None)
    signed = doc("notification_letter", "Sincerely,\n\nVeterans Service Representative")
    assert not continues("VA MEDICAL CENTER PROGRESS NOTE  Patient seen", signed)  # a closing is an end
    of = doc("rating_decision", "The VA examination of")
    assert continues("May 2, 2024 found a normal range of motion.", of)  # broke off on a word no sentence ends on


def test_a_rating_decision_s_continuation_page_is_part_of_it():
    for cid in FILING:
        for d in case_docs(load_case(cid)):
            if len(d.pages) > 1:
                assert d.type in ("rating_decision", "notification_letter")  # only VA's prose runs on
    multi = [d for c in FILING for d in case_docs(load_case(c)) if d.type == "rating_decision" and len(d.pages) > 1]
    assert multi, "the dataset has decisions that run on to a second page"


def test_verify_reads_a_scan_s_misread_split_and_joined_words():
    assert repair("11. primary spe cialty 88m motor transport 0perator") == "11. primary specialty 88m motor transport operator"
    assert repair("a. date entered ad thi5 period 2004 06 08") == "a. date entered ad this period 2004 06 08"
    assert repair("pay grade e04 poa a1q 88m 11b1p") == "pay grade e04 poa a1q 88m 11b1p"  # codes stay
    assert discharges("24. CHARACTER OF SERVICE HONOR ABLE") == {"honorable"}
    assert discharges("UNDER OTHER THAN HONORABLE CONDITIONS") == {"oth"}
    assert __import__("re").search(_label("date of birth") + "19840912", "5. date ofbirth 19840912")
    assert __import__("re").fullmatch(ocr_literal("99z sample operator"), "99z sample opera tor")
    assert __import__("re").fullmatch(ocr_literal("99z sample operator"), "99z 5ample 0perator")
    assert not __import__("re").fullmatch(ocr_literal("99z sample operator"), "99h sample operator")  # 2 letters differ
    assert not __import__("re").fullmatch(ocr_literal("allen smith"), "ellen smith")
    assert not __import__("re").fullmatch(ocr_literal("99z sample operator"), "99z1x sample operator")
    assert repair("separ at1on date") == "separation date" and repair("se rv1ce") == "service"
    assert repair("please tell or write us") == "please tell or write us"  # two words, not a split "letter"
    page = "2. department, component andbranch arm y/ra 4a. grade sgt a. date entered ad this period 2001 01 23"
    assert _period_gaps(page, "army", "active", "2001-01", None, corrected=True) == []
    assert _period_gaps("2. department, component and branch uscg/uscg a. date entered ad this period 1999 05 18",
                        "coast guard", "active", "1999-05", None, corrected=True) == []  # fmt: skip


def test_an_appointment_form_is_the_one_its_first_title_names():
    from agent.investigation.personas import _form_title

    person = "appointment of individual as claimant s representative. to appoint an organization use va form " \
             "21 22 appointment of veterans service organization as claimant s representative"  # fmt: skip
    assert _form_title(person) == "individual"
    assert _form_title("app0intment of veterans service 0rganization as claimant s representative") == "organization"
    assert _form_title("a letter with no form title") is None


# ------------------------------------------------------------------------------ intake's filings


def test_intake_keeps_an_intent_to_file_va_already_holds():
    from agent.intake.agent import _active_itf

    def case(cid):
        return CaseFile(case_id="t", investigation_case=cid)

    with clock.pinned("t", case_start(load_case("family_ssa_exposure"))):
        assert _active_itf(case("family_ssa_exposure"))["status"] == "active"
    with clock.pinned("t", case_start(load_case("dd214_discharge_differs"))):
        assert _active_itf(case("dd214_discharge_differs")) is None  # expired: a new one is filed
    assert _active_itf(CaseFile(case_id="t")) is None  # no VA records: nothing to check


# ------------------------------------------------------------------------------ a correct run of each kind


@pytest.mark.parametrize("cid", ["recent_decision", "two_service_periods", "withdraws_mid_intake"])
def test_a_correct_scripted_run_scores_in_full(cid, tmp_path, monkeypatch):
    """One case of each kind: decision reviews and no claim, two service periods, a stop."""
    from agent.investigation.personas import persona_id
    from agent.runtime import make_runtime
    from agent.scripted.e2e import ScriptedVeteran, script
    from agent.scripted.kb import FaqKB
    from agent.scripted.lm import ScriptedLM
    from intake_eval import e2e_eval, evaluate

    monkeypatch.setattr(evaluate, "RESULTS_DIR", tmp_path / "results")
    monkeypatch.setattr(e2e_eval, "RESULTS_DIR", tmp_path / "results")
    ic = load_case(cid)
    persona, current = get_persona(persona_id(cid)), {}

    def make_rt(data_dir):
        lm = ScriptedLM()
        replies = script(lm, persona, ic)
        rt = make_runtime(data_dir, lm, kb=FaqKB())
        current["vet"].attach(rt, lm, replies)
        return rt

    def make_sim(p):
        current["vet"] = ScriptedVeteran(p, ic)
        return current["vet"]

    _, (s,) = e2e_eval.run_e2e([ic], make_rt, make_sim, "t")
    if role(ic) == "stop":
        assert s["end_right"] and s["wrong_filings"] == []
    else:
        assert s["end"] == "filed" and s["checks_passed"] == s["checks_total"] > 0
        assert s["field_accuracy"] == 1.0 and s["facenote_line_accuracy"] == 1.0


# ------------------------------------------------------------------------------ the metrics on the dataset's keys


@pytest.mark.parametrize("cid", FILING)
def test_the_reference_filings_score_full_metrics_and_a_dropped_item_is_named(cid):
    import copy

    from intake_eval.case_verifier import oracle_events
    from intake_eval.investigation_score import score

    ic = load_case(cid)
    ref = oracle_events(ic.oracle)
    out = score(ref, ic.key)
    m = out["metrics"]
    assert out["errors"] == []
    claimed = bool(ic.key["claim"])
    assert (m["condition_recall"], m["condition_precision"], m["action_type_accuracy"]) == ((1.0, 1.0, 1.0) if claimed else (None, None, None))
    assert m["lane_recall"] in (1.0, None) and m["lane_left_alone"] in (1.0, None)
    for e in ref:
        if e["kind"] == "526" and len(e["body"]["disabilities"]) > 1:
            bad = copy.deepcopy(ref)
            next(x for x in bad if x["kind"] == "526")["body"]["disabilities"].pop()
            assert score(bad, ic.key)["metrics"]["condition_recall"] < 1.0


def test_a_bilateral_condition_may_be_one_entry_or_one_per_side():
    import copy

    from intake_eval.case_verifier import grade, oracle_events
    from intake_eval.investigation_score import score

    cid = next(c for c in FILING if any(s.get("max_entries", 1) > 1 for s in load_case(c).key["primaries"].values()))
    ic = load_case(cid)
    spec = next(s for s in ic.key["primaries"].values() if s.get("max_entries", 1) > 1)
    events = copy.deepcopy(oracle_events(ic.oracle))  # the cached case's oracle stays as it is
    claim = next(e for e in events if e["kind"] == "526")["body"]["disabilities"]
    entry = next(x for x in claim if x.get("classificationCode") in spec["codes"])
    claim.append({**copy.deepcopy(entry), "name": entry["name"] + " (other side)"})
    assert score(events, ic.key)["errors"] == [] and all(ok for ok, _ in grade(events, ic.key).values())
    claim.append({**copy.deepcopy(entry), "name": entry["name"] + " (a third)"})  # more than the key allows
    assert score(events, ic.key)["errors"] and not grade(events, ic.key)["no_other_conditions_on_claim"][0]
