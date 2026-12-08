"""The scripted-demo recorder (agent/scripted/record.py) puts back the values the traces hide in a
call's arguments, from the run's own case file, and refuses a value it can't pin down."""

import json

import pytest

from agent.ingest import HIDDEN
from agent.scripted.record import ARGS, _dicts, _strings, _unhide
from agent.traces import scrub

STATE = {"findings": [
    {"id": "R1", "condition": "migraine headaches", "va_records": ["disability_rating 4472062"]},
    {"id": "R2", "condition": "right knee strain", "va_records": ["contestable_issues CI-2", "disability_rating 4472063"]},
]}  # fmt: skip


def _output(args: dict) -> str:
    return f"[[ ## next_thought ## ]]\nRated id 4472062 noted.\n\n{ARGS}\n{json.dumps(args)}\n\n[[ ## completed ## ]]"


def _kept(*values):
    return [d for v in values for d in _dicts(v)], [s for v in values for s in _strings(v)]


def test_hidden_values_in_arguments_come_back_from_the_matching_record():
    traced = scrub(_output({"findings": STATE["findings"]}))
    assert traced.count(HIDDEN) == 3  # the thought's number and both records' IDs
    out = _unhide(traced, *_kept(STATE))
    args = json.loads(out[out.index(ARGS) + len(ARGS):].split("\n\n[[ ##")[0])
    assert args == {"findings": STATE["findings"]}  # each ID from its own record, in order
    assert out.split(ARGS)[0] == traced.split(ARGS)[0]  # the thought stays hidden: no tool reads it


def test_a_long_argument_is_matched_whole():
    summary = "Two drafts. Migraines carried as NONE, rated disability 4472062.\nPlease review."
    traced = scrub(_output({"summary": summary}))
    out = _unhide(traced, *_kept(STATE, {"summary": summary}))
    assert json.dumps(summary)[1:-1] in out and HIDDEN not in out.split(ARGS)[1]


def test_a_value_that_cant_be_pinned_down_stops_the_recording():
    traced = scrub(_output({"va_records": ["disability_rating 4472062"]}))  # no record shares a field
    with pytest.raises(ValueError, match="2 candidates"):
        _unhide(traced, *_kept(STATE))
    with pytest.raises(ValueError, match="0 candidates"):
        _unhide(traced, *_kept({"other": "nothing here"}))


def test_an_output_without_hidden_arguments_is_kept_as_is():
    text = _output({"q": "served", "a": "yes"})
    assert _unhide(text, *_kept(STATE)) == text


def test_a_bare_hidden_id_comes_from_the_record_sharing_its_fields():
    draft = {"disabilities": [{"name": "migraine headaches", "ratedDisabilityId": "4472062"},
                              {"name": "right knee strain", "ratedDisabilityId": "4472063"}]}  # fmt: skip
    traced = scrub(_output({"disabilities": [{"name": "right knee strain", "rated_disability_id": "4472063"}]}))
    out = _unhide(traced, *_kept(draft))
    assert '"rated_disability_id": "4472063"' in out


def test_escaped_text_and_the_json_output_format_are_restored_too():
    summary = "Migraines \\u2014 rated disability 4472062."  # the model wrote the dash as an escape
    chat_format = scrub(f'{ARGS}\n{{"summary": "{summary}"}}\n\n[[ ## completed ## ]]')
    real = json.loads(f'"{summary}"')
    assert "4472062" in _unhide(chat_format, *_kept({"summary": real}))
    json_format = scrub(json.dumps({"next_thought": "id 4472062", "next_tool_name": "x",
                                    "next_tool_args": {"summary": real}}))  # fmt: skip
    out = json.loads(_unhide(json_format, *_kept({"summary": real})))
    assert out["next_tool_args"] == {"summary": real} and HIDDEN in out["next_thought"]
