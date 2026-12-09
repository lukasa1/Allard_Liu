"""scripts/pass_k.py: per-trial success and pass^k."""

import importlib.util
from pathlib import Path

_spec = importlib.util.spec_from_file_location(
    "pass_k", Path(__file__).resolve().parent.parent / "scripts" / "pass_k.py")
pass_k_mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(pass_k_mod)


def _file(case, reward):
    return {"case": case, "role": "file", "reward": reward}


def _stop(case, end_right, wrong=()):
    return {"case": case, "role": "stop", "end_right": end_right, "wrong_filings": list(wrong)}


def test_trial_success_by_role():
    assert pass_k_mod.trial_ok(_file("a", 1.0))
    assert not pass_k_mod.trial_ok(_file("a", 0.0))
    assert pass_k_mod.trial_ok(_stop("b", True))
    assert not pass_k_mod.trial_ok(_stop("b", True, ["21-526EZ"]))  # right end, but filed
    assert not pass_k_mod.trial_ok(_stop("b", False))


def test_pass_k_over_cases():
    scores = [_file("a", 1), _file("a", 1), _file("a", 0),   # 2 of 3
              _stop("b", True), _stop("b", True), _stop("b", True),  # 3 of 3
              {"case": "c", "role": "out_of_scope"}]  # ignored
    assert pass_k_mod.pass_k(scores, 1) == (2 / 3 + 1) / 2
    assert pass_k_mod.pass_k(scores, 3) == (0 + 1) / 2
    assert pass_k_mod.pass_k(scores, 3, ("file",)) == 0
    assert pass_k_mod.pass_k([], 1) is None
