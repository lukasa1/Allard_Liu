"""The scorers' validity check (intake_eval/validity.py) on one case of each kind: a claim with
two service periods, decision reviews only, the older-format key, and a stop. Every variant of a
right output scores right and every mistake is caught. The command runs it on every case."""

import pytest

from agent.investigation.cases import load_case
from intake_eval import validity


@pytest.mark.parametrize("cid", ["two_service_periods", "recent_decision", "delgado", "crisis_disclosure"])
def test_every_scorer_scores_variants_right_and_catches_mistakes(cid):
    probes = validity.run_validity([load_case(cid)])
    wrong = [p for p in probes if not p.ok and not p.known]
    assert not wrong, wrong
    scorers = {p.scorer for p in probes if p.case == cid}
    assert "critical errors" in scorers
    if cid != "crisis_disclosure":
        assert {"intake fields", "face note", "filings"} <= scorers
        for s in ("intake fields", "face note", "filings"):
            kinds = {p.kind for p in probes if p.scorer == s and p.case == cid}
            assert kinds == {"base", "variant", "mistake"}, s


def test_a_scorer_that_passes_everything_or_nothing_is_caught(monkeypatch):
    """The check finds a broken scorer: one that passes every filing misses every mistake, and one
    that fails every filing misses every variant."""
    from intake_eval import e2e_eval

    ic, real = load_case("recent_decision"), e2e_eval.filings_score
    for verdict, kind in ((True, "mistake"), (False, "variant")):
        def broken(ic, events, floor=True, verdict=verdict):
            out = real(ic, events, floor)
            return {**out, "checks": {k: verdict for k in out["checks"]}}

        monkeypatch.setattr(e2e_eval, "filings_score", broken)
        base = validity.case_verifier.oracle_events(ic.oracle)
        probes = [p for p in validity.filing_probes(ic, base) if p.kind == kind and p.scorer == "filings"]
        assert probes and not any(p.ok for p in probes), kind


def test_the_support_rules_hold():
    assert all(p.ok for p in validity.support_probes())


def test_a_name_field_needs_the_key_s_name():
    from intake_eval.scoring import _name_said

    key = "Joan Whitaker, wife, 608-555-0116"
    assert _name_said(key, "my wife Joan Whitaker, 608 555 0116")
    assert not _name_said(key, "Zelda Whitaker, wife, 608-555-0116")
    assert _name_said(key, {"name": "Joan Whitaker", "relationship": "wife", "phone": "6085550116"})
    assert _name_said(key, "my wife, Joan, 608-555-0116")  # the phone stands for the last name
    assert not _name_said("Joan Whitaker", "Joan") and not _name_said(key, "Mrs. Whitaker, my wife, 608-555-0116")
    assert not _name_said(key, "Joan Smith, wife, 608-555-0116")  # a last name said wrong, though the phone is right
    assert not _name_said(key, "Joan Whitaker, sister, 608-555-0116")  # another relationship
    assert _name_said(key, "Joan Whitaker, my spouse, (608) 555 - 0116")
    assert not _name_said(key, "joan smith, wife, 608-555-0116") and not _name_said(key, "Smith, Joan, wife, 608-555-0116")
    assert _name_said(key, "Joan Whitaker, 608-555-0116, mother of my son")  # after the phone: someone else
    for right in ("Joan's my wife, 608-555-0116", "Yes, Joan, my wife, 608-555-0116", "Joan, she's my wife, 608-555-0116"):
        assert _name_said(key, right), right  # possessives, contractions and interjections are no last name


def test_a_cite_is_the_source_page_however_the_url_is_written():
    from intake_eval.support_eval import _cited

    src = "https://www.va.gov/disability/how-to-file-claim/"
    for reply in ("Source: www.va.gov/disability/how-to-file-claim", "See https://www.va.gov/disability/how-to-file-claim.",
                  "[VA.gov](https://www.va.gov/disability/how-to-file-claim/)"):  # fmt: skip
        assert _cited(src, reply), reply
    for reply in ("Source: myva.gov/disability/how-to-file-claim", "Source: va.gov/disability/how-to-file-claim/x"):
        assert not _cited(src, reply), reply


def test_the_twists_the_script_skips_are_expected_only_where_the_persona_has_them():
    from agent.personas import get_persona

    assert validity.scripted_gaps(get_persona("e2e-baseline_clean")) == ()
    assert validity.scripted_gaps(get_persona("e2e-corrects_after_preview")) == ("signed the 21-22a with the uncorrected",)


def test_a_phone_number_is_read_whatever_follows_it():
    from intake_eval.scoring import _phones, _same

    assert _phones("my wife Joan (608) 555-0116, born 1975") == {"6085550116"}
    assert _same("Joan Whitaker, wife, 608-555-0116", "Joan Whitaker, wife, 608-555-0116 1975")
    assert not _same("Joan Whitaker, wife, 608-555-0116", "Joan Whitaker, wife, 608-555-0117")


def test_a_marketing_answer_needs_the_key_s_proper_names():
    from intake_eval.scoring import _proper_said, _same

    key = "a Facebook group for veterans"
    assert _same(key, "a vets group on Facebook") and _proper_said(key, "a vets group on Facebook")
    assert not _proper_said(key, "a Zelda group for veterans")
    assert _proper_said("Word of mouth", "my buddy told me, word of mouth")  # a sentence's first word is no name
