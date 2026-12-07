"""The shared harness on dspy.ReAct, driven by the scripted fake LM."""

import json
import socket
import time

import pytest
from pydantic import BaseModel

from agent.casefile import CaseFile
from agent.harness import CANNED_REPLY, AgentSpec, Turn, conversation
from agent.scripted.lm import bad, call, final
from agent.tools.registry import ToolSpec
from agent.traces import scrub

SSN = "123-45-6789"


class EchoArgs(BaseModel):
    text: str


class NestedArgs(BaseModel):
    changes: dict[str, str]


class NumArgs(BaseModel):
    n: int


def _spec(stop=None, **kw) -> AgentSpec:
    def tools(turn):
        def echo(a):
            if a.text == "slow":
                time.sleep(1.0)
            return f"echo {a.text}"

        return [ToolSpec("echo", "Echo text.", EchoArgs, echo)]

    defaults = {"name": "support", "instructions": "Test agent.", "tools": tools,
                "context": lambda t: "the context", "max_iters": 3, "timeout_s": 30, "stop": stop}  # fmt: skip
    return AgentSpec(**{**defaults, **kw})


def _turn(rt, agent="support") -> Turn:
    if not rt.store.exists("c1"):
        rt.store.create_case(CaseFile(case_id="c1"))
    return Turn(rt, "c1", agent, "hello", 1)


def test_one_turn_runs_tools_and_returns_the_reply(rt, lm):
    lm.turn("support", call("echo", text="hi"), final(reply="Done."))
    out = rt.harness.run(_spec(), _turn(rt))
    assert (out.reply, out.status, out.result) == ("Done.", "ok", None)
    traj = lm.prompts("support", "extract")[0]
    assert "echo hi" in traj and "the context" in traj


def test_the_prompt_has_the_skill_index_and_the_tools(rt, lm):
    lm.turn("support", final(reply="ok"))
    rt.harness.run(_spec(), _turn(rt))
    system = lm.seen[0].system
    assert "case-status" in system and "read_skill" in system and "echo" in system


def test_read_skill_loads_the_agents_own_skill(rt, lm):
    lm.turn("support", call("read_skill", name="case-status"), final())
    rt.harness.run(_spec(), _turn(rt))
    assert "# " in lm.prompts("support", "extract")[0].split("observation_0")[1]


def test_result_is_kept_only_for_agents_with_a_stop_rule(rt, lm):
    result = {"finished": "pass 1", "wrote": [], "needs": [], "flags": []}
    lm.turn("intake", final(reply="bye", result=result))
    out = rt.harness.run(_spec(name="intake", stop=lambda c: True), _turn(rt, "intake"))
    assert out.result.finished == "pass 1" and out.result.agent == "intake"
    lm.turn("support", final(reply="hi"))
    rt.harness.run(_spec(), _turn(rt))
    assert "result" not in lm.seen[-1].system.split("Your output fields are:")[1].split("All interactions")[0]


def test_max_iters_ends_a_chat_turn_with_the_canned_reply(rt, lm):
    lm.turn("support", call("echo", text="1"), call("echo", text="2"), call("echo", text="3"), final(reply="late"))
    out = rt.harness.run(_spec(), _turn(rt))
    assert (out.status, out.reply) == ("limit", CANNED_REPLY)
    assert [t["kind"] for t in rt.harness.traces.read("c1")][-1] == "turn_limit"


def test_timeout_stops_the_turn_at_the_next_tool_call(rt, lm):
    lm.turn("support", call("echo", text="slow"), call("echo", text="never"))
    # the deadline starts before ReAct is built: a margin a loaded machine can't eat
    out = rt.harness.run(_spec(timeout_s=0.5), _turn(rt))
    assert out.status == "limit" and out.detail == "timeout"
    (never,) = [t for t in rt.harness.traces.read("c1") if t.get("args") == {"text": "never"}]
    assert "TurnTimeout" in never["error"] and never["result"] == ""


def test_a_finished_turn_past_its_deadline_is_kept(rt, lm):
    lm.turn("support", final(reply="Done."))
    out = rt.harness.run(_spec(timeout_s=0, tools=lambda t: []), _turn(rt))
    assert (out.status, out.reply) == ("ok", "Done.")


def test_the_deadline_is_checked_before_argument_validation(rt, lm):
    lm.turn("support", call("num", n="not a number"))
    spec = _spec(timeout_s=0, tools=lambda t: [ToolSpec("num", "Num.", NumArgs, lambda a: "ok")])
    assert rt.harness.run(spec, _turn(rt)).status == "limit"


def test_malformed_output_is_parsed_by_the_json_fallback(rt, lm):
    lm.turn("support", bad(), call("echo", text="x"), final(reply="fine"))
    out = rt.harness.run(_spec(), _turn(rt))
    assert (out.status, out.reply) == ("ok", "fine")
    assert not [t for t in rt.harness.traces.read("c1") if t["kind"] == "turn_error"]


def test_malformed_output_falls_back_to_json_then_retries_the_step(rt, lm):
    # ChatAdapter fails, the JSONAdapter fallback fails too: that step is asked again, the turn goes on.
    lm.turn("support", call("echo", text="a"), bad(), bad(), call("echo", text="b"), final(reply="recovered"))
    out = rt.harness.run(_spec(), _turn(rt))
    assert (out.status, out.reply) == ("ok", "recovered")
    traces = rt.harness.traces.read("c1")
    assert [t["kind"] for t in traces if t["kind"] in ("step_retry", "turn_error")] == ["step_retry"]
    assert [t["args"]["text"] for t in traces if t["kind"] == "tool"] == ["a", "b"]  # step 1 kept, not redone


def test_a_step_that_fails_three_times_retries_the_turn(rt, lm):
    lm.turn("support", *[bad()] * 6, call("echo", text="x"), final(reply="recovered"))
    out = rt.harness.run(_spec(), _turn(rt))
    assert (out.status, out.reply) == ("ok", "recovered")
    assert len([t for t in rt.harness.traces.read("c1") if t["kind"] == "turn_error"]) == 1


def test_the_retry_bypasses_the_response_cache(rt, lm, monkeypatch):
    """Live run 3: the cache handed the retry the same garbled output. Attempt 2 has its own rollout_id."""
    copies = []
    real = type(lm).copy
    monkeypatch.setattr(type(lm), "copy", lambda self, **kw: copies.append(kw) or real(self, **kw))
    lm.turn("support", *[bad()] * 6, call("echo", text="x"), final(reply="recovered"))
    rt.harness.run(_spec(), _turn(rt))
    assert copies == [{}, {"rollout_id": "step-retry-1"}, {"rollout_id": "step-retry-2"}, {"rollout_id": 2}]


def test_two_failed_attempts_end_the_turn_without_another_policy(rt, lm):
    lm.turn("support", *[bad()] * 12)  # 2 turn attempts x 3 step tries x 2 adapters
    out = rt.harness.run(_spec(), _turn(rt))
    assert (out.status, out.reply) == ("failed", CANNED_REPLY)
    lm.turn("orchestrator", *[bad()] * 12)  # 2 turn attempts x 3 step tries x 2 adapters
    out = rt.harness.run(_spec(name="orchestrator", on_limit="needs_human"), _turn(rt, "orchestrator"))
    assert (out.status, out.reply) == ("failed", "")


def test_guard_refusals_reach_the_model_and_the_event_log(rt, lm):
    lm.turn("support", call("echo", text="no"), final())
    spec = _spec(guard=lambda turn, name, a: "not allowed" if a.text == "no" else None)
    rt.harness.run(spec, _turn(rt))
    assert "refused: not allowed" in lm.prompts("support", "extract")[0]
    (event,) = rt.store.events("c1", types=("refused",))
    assert event.actor == "support" and event.data["reason"] == "not allowed"


def test_an_owner_that_lost_the_case_is_refused(rt, lm):
    rt.store.create_case(CaseFile(case_id="c1", owner="intake"))
    turn = _turn(rt, "intake")
    turn.owner_at_start = True
    rt.store.update_case("c1", lambda c: setattr(c, "owner", None))
    lm.turn("intake", call("echo", text="x"), final())
    rt.harness.run(_spec(name="intake", stop=lambda c: False), turn)
    assert "refused: you no longer own the case" in lm.prompts("intake", "extract")[0]


def test_traces_have_one_line_per_lm_call_and_per_tool_call_with_cost(rt, lm):
    lm.turn("support", call("echo", text="a"), call("echo", text="b"), final(reply="ok"))
    rt.harness.run(_spec(max_iters=5), _turn(rt))
    lines = rt.harness.traces.read("c1")
    lms, tools = [x for x in lines if x["kind"] == "lm"], [x for x in lines if x["kind"] == "tool"]
    assert len(lms) == 4 and len(tools) == 2  # 3 ReAct steps + extract; finish isn't a tool line
    assert all(x["agent"] == "support" and x["turn"] == 1 and x["cost"] > 0 for x in lms)
    assert lms[0]["context_tokens"] > 0 and tools[0]["guard"] == "allowed"
    assert rt.harness.traces.cost_by_agent("c1")["support"] > 0


def test_ssns_never_reach_the_trace(rt, lm):
    lm.turn("support", call("echo", text=f"my ssn is {SSN}"), final(reply=f"got {SSN}"))
    rt.harness.run(_spec(), _turn(rt))
    text = rt.harness.traces.path.read_text()
    assert SSN not in text and "123456789" not in text


def test_scrub_hides_an_ssn_given_as_a_number():
    assert scrub({"ssn": 123456789, "n": 42, "ok": True}) == {"ssn": "[SSN removed]", "n": 42, "ok": True}
    # other numbers stay numbers, however large
    assert scrub([1_000_000, 1234567, 1234567890, 1234567.89, 0.5]) == [1_000_000, 1234567, 1234567890, 1234567.89, 0.5]


def test_refused_nested_args_are_scrubbed(rt, lm):
    spec = _spec(tools=lambda t: [ToolSpec("edit", "Edit.", NestedArgs, lambda a: "ok")], guard=lambda t, n, a: "no")
    lm.turn("support", call("edit", changes={"ssn": SSN, "note": "born 04/09/1988"}), final())
    rt.harness.run(spec, _turn(rt))
    (event,) = rt.store.events("c1", types=("refused",))
    assert SSN not in json.dumps(event.data) and "04/09/1988" not in json.dumps(event.data)


def test_trace_metadata_is_not_scrubbed(rt, lm):
    rt.store.create_case(CaseFile(case_id="7b320679912e"))  # a digit run that looks like an ID
    lm.turn("support", final())
    rt.harness.run(_spec(), Turn(rt, "7b320679912e", "support", "hi", 1))
    assert rt.harness.traces.read("7b320679912e")


def test_history_is_the_agents_own_last_n_messages(rt):
    turn = _turn(rt, "intake")
    for i in range(5):
        rt.store.append_event("c1", "message", {"from": "veteran", "to": "intake", "text": f"v{i}"})
        rt.store.append_event("c1", "message", {"from": "intake", "to": "veteran", "text": f"i{i}"})
    rt.store.append_event("c1", "message", {"from": "veteran", "to": "support", "text": "elsewhere"})
    lines = conversation(turn, 3).splitlines()
    assert lines[0].startswith("<untrusted ") and lines[-1] == "</untrusted>"
    assert lines[1:-1] == ["intake: i3", "veteran: v4", "intake: i4"]


def test_tests_cannot_reach_the_network():
    """conftest blocks every non-local connect: a model or web call in a test fails loudly."""
    with socket.socket() as s, pytest.raises(RuntimeError, match="network access in a test"):
        s.connect(("93.184.216.34", 80))


@pytest.mark.parametrize("placeholder", ["(empty)", "empty", "(N/A)", "[None]", "  ", "[blank]"])
def test_a_placeholder_reply_is_no_reply(rt, lm, placeholder):
    lm.turn("support", final(reply=placeholder))
    assert rt.harness.run(_spec(), _turn(rt)).reply == ""


@pytest.mark.parametrize("answer", ["None.", "N/A"])
def test_a_one_word_answer_is_still_sent(rt, lm, answer):
    lm.turn("support", final(reply=answer))
    assert rt.harness.run(_spec(), _turn(rt)).reply == answer


def test_a_failed_model_call_records_no_usage(tmp_path):
    """DSPy writes no history entry for a failed call: the last entry is an earlier call's."""
    from types import SimpleNamespace

    from agent.traces import TraceCallback, TraceLog

    log = TraceLog(tmp_path / "t.jsonl")
    cb = TraceCallback(log)
    lm = SimpleNamespace(model="openrouter/anthropic/claude-haiku-5.5",
                         history=[{"usage": {"prompt_tokens": 900, "completion_tokens": 50}}])  # fmt: skip
    cb.on_lm_start("ok", lm, {})
    cb.on_lm_end("ok", ["x"], None)
    cb.on_lm_start("err", lm, {})
    cb.on_lm_end("err", None, RuntimeError("rate limited"))
    ok, err = log.read()
    assert ok["context_tokens"] == 900 and ok["cost"] > 0
    assert (err["context_tokens"], err["output_tokens"], err["cost"]) == (0, 0, 0) and "rate limited" in err["error"]


def test_the_live_model_leaves_room_to_reason(monkeypatch):
    from agent import config

    monkeypatch.delenv("LM_MAX_TOKENS", raising=False)
    lm = config.make_lm()
    assert lm.kwargs["max_tokens"] >= 12000 and "stop" not in lm.kwargs
    monkeypatch.setenv("LM_MAX_TOKENS", "8000")
    assert config.make_lm().kwargs["max_tokens"] == 8000


def test_a_call_costs_what_openrouter_billed_and_a_cache_hit_nothing():
    from agent.traces import usage_cost

    model = "openrouter/deepseek/deepseek-v4.1-flash-1017"
    assert usage_cost(model, {"prompt_tokens": 42, "completion_tokens": 390, "cost": 0.000196512}) == 0.000196512
    assert usage_cost(model, {"prompt_tokens": 1_000_000, "completion_tokens": 0}) == pytest.approx(0.02)  # list price
    assert usage_cost(model, {}) == 0


def test_openrouter_calls_go_to_the_cheapest_provider():
    from agent import config

    assert config.make_lm().kwargs["extra_body"] == {"provider": {"sort": "price"}}


@pytest.mark.parametrize("raw", ['{"text": "z"}', '<echo>{"text": "z"}</echo>', '<invoke_args>\n{"text": "z"}\n</invoke_args>',
                                 '<additionalProperties>\n<parameter name="text">z</parameter>\n</additionalProperties>'])
def test_a_reply_with_only_one_tools_arguments_is_read_as_that_call(rt, lm, raw, monkeypatch):
    # both adapters fail on it (no tool name, or only in a tag): the arguments fit only `echo`, a
    # tool that only reads (RECOVERABLE), so the call is made
    monkeypatch.setattr("agent.harness.RECOVERABLE", {"echo"})
    lm.turn("support", bad(raw), bad(raw), final(reply="done"))
    out = rt.harness.run(_spec(), _turn(rt))
    assert (out.status, out.reply) == ("ok", "done")
    traces = rt.harness.traces.read("c1")
    assert [t["args"]["text"] for t in traces if t["kind"] == "tool"] == ["z"]
    assert [t["tool"] for t in traces if t["kind"] == "step_recovered"] == ["echo"]
    assert not [t for t in traces if t["kind"] in ("step_retry", "turn_error")]


def test_arguments_that_fit_two_tools_are_asked_again(rt, lm, monkeypatch):
    monkeypatch.setattr("agent.harness.RECOVERABLE", {"echo", "say"})
    def tools(turn):
        return [ToolSpec("echo", "Echo.", EchoArgs, lambda a: "e"), ToolSpec("say", "Say.", EchoArgs, lambda a: "s")]

    lm.turn("support", bad('{"text": "z"}'), bad('{"text": "z"}'), call("say", text="y"), final(reply="done"))
    out = rt.harness.run(_spec(tools=tools), _turn(rt))
    assert out.status == "ok"
    traces = rt.harness.traces.read("c1")
    assert [t["kind"] for t in traces if t["kind"] in ("step_recovered", "step_retry")] == ["step_retry"]


def test_recover_call_reads_only_a_bare_arguments_object_that_validates(monkeypatch):
    import agent.harness as h

    monkeypatch.setattr(h, "RECOVERABLE", {"echo", "num", "nested"})
    models = {"echo": EchoArgs, "num": NumArgs, "nested": NestedArgs}
    assert h.recover_call('{"text": "z"}', models) == ("echo", {"text": "z"})
    assert h.recover_call('{"n": 3}', models) == ("num", {"n": 3})
    assert h.recover_call('<parameter name="n">3</parameter>', models) == ("num", {"n": "3"})  # validates as 3
    assert h.recover_call('{"name": "num", "arguments": {"n": 3}}', models) == ("num", {"n": 3})
    assert h.recover_call('{"name": "num", "arguments": {"text": "z"}}', models) is None  # not num's arguments
    # a value that looks like a tag is the value: only one outer wrapper is taken off
    assert h.recover_call('<invoke_args>{"text": "<b>bold</b>"}</invoke_args>', models) == ("echo", {"text": "<b>bold</b>"})
    for raw in ('{}', '{"n": "three"}', '{"text": "z", "other": 1}', 'I will call echo with {"text": "z"}',
                '[[ ## next_thought ## ]] hm', '{"text": "a"} {"text": "b"}', ''):
        assert h.recover_call(raw, models) is None, raw


class ReasonArgs(BaseModel):
    reason: str


class PersonArgs(BaseModel):
    kind: str
    reason: str


def test_recover_call_never_fires_a_tool_with_effects_from_arguments_alone():
    """{"reason": ...} fits only crisis_to_person (to_person needs `kind`); unnamed, it is never read
    as that call: the step is asked again. Named in its wrapper tag or as a function call, it is."""
    from agent.harness import RECOVERABLE, recover_call

    models = {"crisis_to_person": ReasonArgs, "to_person": PersonArgs, "echo": EchoArgs}
    assert recover_call('{"reason": "wants a person"}', models) is None
    assert recover_call('<invoke_args>{"reason": "wants a person"}</invoke_args>', models) is None
    # the tag names a tool: that tool or nothing, never another the arguments happen to fit
    assert recover_call('<to_person>{"reason": "wants a person"}</to_person>', models) is None
    assert recover_call('<to_person>{"kind": "wants_human", "reason": "r"}</to_person>', models) == (
        "to_person", {"kind": "wants_human", "reason": "r"})
    assert recover_call('{"name": "crisis_to_person", "arguments": {"reason": "r"}}', models) == ("crisis_to_person", {"reason": "r"})
    # and with the real agents' tools: filing, sending and hand-offs are never guessed
    assert {"submit_va", "efax_ogc", "get_signature", "fill_pdf", "crisis_to_person", "to_person", "escalate",
            "submit_filings", "draft_526", "draft_review", "request_approval", "move_stage"}.isdisjoint(
        RECOVERABLE)


@pytest.mark.parametrize("written, sent", [("[[ ## completed ##]]", ""), ("Thanks! [[ ## completed ## ]]", "Thanks!"),
                                           ("Hi\n[[ ## result ## ]]\nnull", "Hi")])
def test_a_dspy_field_marker_in_the_reply_is_never_sent(rt, lm, written, sent):
    lm.turn("support", final(reply=written))
    assert rt.harness.run(_spec(), _turn(rt)).reply == sent
