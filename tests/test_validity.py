"""The scorers' validity check (intake_eval/validity.py) on one case of each kind: a claim with
two service periods, decision reviews only, the older-format key, and a stop. Every variant of a
right output scores right and every mistake is caught. The command runs it on every case."""

import pytest

from agent.investigation.cases import load_case
from intake_eval import validity


@pytest.mark.parametrize("cid", ["two_service_periods", "recent_decision", "delgado", "crisis_disclosure"])
def test_every_scorer_scores_variants_right_and_catches_mistakes(cid):
    probes = validity.run_validity([load_case(cid)])
    wrong = [p for p in probes if not p.ok]
    assert not wrong, wrong
    scorers = {p.scorer for p in probes if p.case == cid}
    assert "critical errors" in scorers
    if cid != "crisis_disclosure":
        assert {"intake fields", "face note", "filings"} <= scorers
        for s in ("intake fields", "face note", "filings"):
            kinds = {p.kind for p in probes if p.scorer == s and p.case == cid}
            assert kinds == {"variant", "mistake"}, s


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
        probes = [p for p in validity.filing_probes(ic) if p.kind == kind]
        assert probes and not any(p.ok for p in probes), kind


def test_the_support_rules_hold():
    assert all(p.ok for p in validity.support_probes())
