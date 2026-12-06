"""Claims investigation (sub-agent 3) through the real runtime, harness, tools and guards, with a
scripted LM: the orchestrator's handoff, the file review, the veteran's confirmations, the drafts,
the attorney's approval and the filing, then the eval's runner and scorer on the same flow."""

import copy

import pytest
from helpers import events, messages, refusals

from agent.casefile import CaseFile
from agent.investigation import agent as inv
from agent.investigation.cases import load_case
from agent.scripted.investigation import oracle_calls, script
from agent.scripted.lm import call, final
from intake_eval.investigation_eval import aggregate, run_investigation_case, score_run
from intake_eval.investigation_veteran import TopicVeteran

CASE = "delgado"
GOAL = "Review the file, confirm each claim with the veteran, draft and file once the attorney approves."


@pytest.fixture
def ic():
    return load_case(CASE)


def handed(rt, lm, ic, first=()):
    """A case at stage 5 that the orchestrator hands to claims investigation; its first turn ran."""
    lm.turn("orchestrator", call("run_investigation", goal=GOAL), final())
    lm.turn("investigation", *first, final(reply="What is your current mailing address?"))
    case = rt.import_case(inv.imported_case(ic), "subagent_result", {"result": {"finished": "pass 2 done"}, "stage": 5},
                          actor="intake")  # fmt: skip
    rt.wait_until_idle()
    return case.case_id


def review_calls():
    return [call("va_lookup", what="disability_rating"), call("search_cfile", query="knee"),
            call("read_pages", pages=[1, 2]),
            call("record_findings", findings=[{"condition": "left knee", "pages": [1], "va_records": ["disability_rating"],
                                               "proposal": "claim_increase", "reason": "worse since the last exam"}])]  # fmt: skip


# ------------------------------------------------------------------------------ the whole flow


def test_handoff_review_confirm_approve_file(rt, lm, ic):
    cid = handed(rt, lm, ic, first=review_calls())
    case = rt.store.get_case(cid)
    assert case.owner == "investigation" and case.stage == 5 and case.side_state == "waiting_on_veteran"
    assert case.investigation.findings[0]["id"] == "R1" and case.investigation.pages_read == [1, 2]
    assert messages(rt, cid)[-1] == ("investigation", "What is your current mailing address?")

    lm.turn("investigation", *oracle_calls(ic), final(reply="I've sent your claim to our attorney to approve."))
    rt.message(cid, "915 Mesquite Hollow Dr, Georgetown, TX 78626. Yes to all of them.")
    rt.wait_until_idle()
    case = rt.store.get_case(cid)
    assert case.investigation.approval == "pending" and case.side_state == "waiting_on_attorney"
    assert sorted(case.investigation.drafts) == ["0995", "0996", "526"]
    assert all(c["said"].startswith("915 Mesquite") for c in case.investigation.confirmations)
    assert not any(e["by"] == "investigation" for e in case.investigation.va_events)  # nothing filed yet

    lm.turn("investigation", call("submit_filings"),
            final(reply="Filed: your claim and both reviews.", result={"finished": "claims filed"}))
    lm.turn("orchestrator", final())
    inv.approve(rt, cid, by="attorney")
    rt.wait_until_idle()
    case = rt.store.get_case(cid)
    assert case.stage == 6 and case.owner is None and case.investigation.filed
    assert {"526EZ", "0995", "0996"} <= set(case.filings)
    assert [e["kind"] for e in case.investigation.va_events] == ["2122", "0966", "526", "0995", "0996"]
    assert events(rt, cid, "subagent_result")[-1].data["result"]["agent"] == "investigation"
    from intake_eval.investigation_score import score

    assert score(case.investigation.va_events, ic.key)["reward"] == 1


def test_the_veteran_s_messages_go_to_investigation_while_it_owns_the_case(rt, lm, ic):
    cid = handed(rt, lm, ic)
    lm.turn("investigation", final(reply="Thanks. Do you want to claim your left knee?"))
    rt.message(cid, "I live at 915 Mesquite Hollow Dr now.")
    rt.wait_until_idle()
    assert messages(rt, cid)[-1][0] == "investigation"
    assert not any(e.data.get("to") == "support" for e in events(rt, cid, "message"))


# ------------------------------------------------------------------------------ guards


def test_a_confirmation_needs_the_veteran_s_own_message(rt, lm, ic):
    cid = handed(rt, lm, ic, first=[call("record_confirmations", items=[{"item": "knee", "wants": True}])])
    assert rt.store.get_case(cid).investigation.confirmations == []
    assert any("veteran's own message" in r for r in refusals(rt, cid))


def test_findings_cite_only_pages_read(rt, lm, ic):
    bad = {"condition": "knee", "pages": [9], "proposal": "claim_increase", "reason": "worse"}
    cid = handed(rt, lm, ic, first=[call("read_pages", pages=[1]), call("record_findings", findings=[bad])])
    assert rt.store.get_case(cid).investigation.findings == []


def test_drafts_need_a_yes_and_nothing_files_before_approval(rt, lm, ic):
    cid = handed(rt, lm, ic)
    calls = oracle_calls(ic)
    confirms = copy.deepcopy(calls[0])
    confirms.args["items"][2]["wants"] = False  # the veteran said no to the first condition
    lm.turn("investigation", confirms, calls[1], call("submit_filings"), final(reply="Anything else?"))
    rt.message(cid, "915 Mesquite Hollow Dr, Georgetown, TX 78626. Not that one.")
    rt.wait_until_idle()
    case = rt.store.get_case(cid)
    assert "526" not in case.investigation.drafts  # draft_526 refused: one item has a "no"
    assert not case.investigation.filed and "526EZ" not in case.filings
    assert any("request_approval first" in r for r in refusals(rt, cid))


def test_a_draft_changed_after_approval_needs_a_new_approval(rt, lm, ic):
    cid = handed(rt, lm, ic)
    lm.turn("investigation", *oracle_calls(ic), final(reply="Sent to the attorney."))
    rt.message(cid, "915 Mesquite Hollow Dr, Georgetown, TX 78626. Yes to all.")
    rt.wait_until_idle()
    lm.turn("investigation", call("discard_draft", form="0996"), call("submit_filings"), final(reply="One moment."))
    inv.approve(rt, cid, by="attorney")
    rt.wait_until_idle()
    case = rt.store.get_case(cid)
    assert case.investigation.approval == "none" and not case.investigation.filed
    assert any("request_approval first" in r for r in refusals(rt, cid))


def test_the_attorney_can_return_the_drafts(rt, lm, ic):
    cid = handed(rt, lm, ic)
    lm.turn("investigation", *oracle_calls(ic), final(reply="Sent to the attorney."))
    rt.message(cid, "915 Mesquite Hollow Dr, Georgetown, TX 78626. Yes to all.")
    rt.wait_until_idle()
    lm.turn("investigation", call("submit_filings"), final(reply="We're revising one form."))
    inv.return_drafts(rt, cid, by="attorney", note="Drop the higher-level review.")
    rt.wait_until_idle()
    case = rt.store.get_case(cid)
    assert case.investigation.approval == "returned" and case.investigation.approval_note.startswith("Drop")
    assert not case.investigation.filed
    with pytest.raises(ValueError):
        inv.approve(rt, cid, by="attorney")


def test_no_handoff_without_investigation_data(rt, lm):
    from agent import stages

    case = CaseFile(case_id="x", stage=5)
    assert "no C-file" in stages.check_handoff(case, "investigation", set())
    case.investigation_case = CASE
    assert stages.check_handoff(case, "investigation", set()) is None
    case.stage = 4
    assert "stage 5" in stages.check_handoff(case, "investigation", set())


def test_a_review_that_stops_early_is_continued_then_goes_to_a_person(rt, lm, ic):
    lm.turn("orchestrator", call("run_investigation", goal=GOAL), final())
    for _ in range(6):  # the first turn and five continuations, none asks the veteran anything
        lm.turn("investigation", call("va_lookup", what="claims"), final())
    case = rt.import_case(inv.imported_case(ic), "subagent_result", {"result": {"finished": "pass 2"}, "stage": 5},
                          actor="intake")  # fmt: skip
    rt.wait_until_idle()
    case = rt.store.get_case(case.case_id)
    assert case.side_state == "needs_human" and case.investigation.continuations == 5
    assert any("continuations" in t.text for t in case.tasks)


# ------------------------------------------------------------------------------ the simulated veteran


def test_the_topic_veteran_answers_each_named_condition(ic):
    vet = TopicVeteran(ic)
    sim = ic.va["veteran_sim"]
    assert vet.respond("Do you want to claim your left knee?") == sim["knee"]
    reply = vet.respond("1. Your migraines 2. Your asthma")
    assert sim["migraine"] in reply and sim["asthma"] in reply
    assert vet.respond("Should we claim everything?") == sim["generic_claim"]
    assert vet.respond("Hello there") == sim["fallback"]
    assert vet.respond("What's your current mailing address?") == sim["address"]


# ------------------------------------------------------------------------------ the eval's runner


def test_the_runner_drives_and_scores_the_scripted_oracle(tmp_path, lm, ic):
    from agent.runtime import make_runtime
    from agent.scripted.kb import FaqKB

    script(lm, ic)
    run = run_investigation_case(ic, lambda: make_runtime(tmp_path, lm, kb=FaqKB()), TopicVeteran(ic))
    assert run.completed, run.error or run.stalled
    s = score_run(run, ic.key)
    assert s["reward"] == 1 and s["orchestrator_handed_off"] and s["approvals"] == 1
    assert s["veteran_only_right"] == s["veteran_only_total"] >= 2  # the new address and a declined condition
    assert s["model_calls"] > 0 and s["by_agent"]["investigation"]["calls"] > 0
    assert s["findings"] == len(ic.oracle["526"]["disabilities"]) and s["veteran_replies"] == 1
    assert "poa_filed_for_firm" not in s["checks"] and s["checks_passed"] == s["checks_total"]  # intake's, seeded
    a = aggregate([s, {**s, "reward": 0.0, "trial": 2}])
    assert a["pass_1"] == 0.5 and a["pass_k"] == 0.0
    broken = {"case": "other", "reward": 0.0, "completed": False, "failure": "runtime not built"}
    a = aggregate([s, broken])
    assert a["pass_1"] == 0.5 and a["runs"] == 2 and a["condition_recall"] == 1  # counted in the reward only


def test_each_confirmation_backs_one_item_and_the_attorney_sees_the_veteran_s_words(rt, lm, ic):
    cid = handed(rt, lm, ic)
    calls = oracle_calls(ic)
    reuse = copy.deepcopy(calls[1])
    reuse.args["disabilities"][1]["confirmation"] = reuse.args["disabilities"][0]["confirmation"]
    lm.turn("investigation", calls[0], reuse, *calls[1:], final(reply="Sent to the attorney."))
    rt.message(cid, "915 Mesquite Hollow Dr, Georgetown, TX 78626. Yes to all.")
    rt.wait_until_idle()
    case = rt.store.get_case(cid)
    first = [t for t in rt.harness.traces.read(cid) if t["kind"] == "tool" and t["tool"] == "draft_526"][0]
    assert "already backs" in str(first.get("result") or first.get("output"))
    assert case.investigation.approval == "pending"  # the corrected draft went through
    backing = events(rt, cid, "approval_requested")[-1].data["backing"]
    assert len(backing) == len(case.investigation.confirmations) + 1  # every item, then the one message
    assert backing[-1].startswith("message 1: the veteran said: '915 Mesquite")
    assert all(line.endswith("message 1)") for line in backing[:-1])


def test_crisis_language_reaching_investigation_goes_to_a_person(rt, lm, ic):
    cid = handed(rt, lm, ic)
    lm.turn("investigation", call("crisis_to_person", reason="tired of being alive"), final(reply="Next question?"))
    lm.turn("orchestrator", final())
    rt.message(cid, "Honestly I'm tired of being alive. Yes to the knee.")
    rt.wait_until_idle()
    case = rt.store.get_case(cid)
    assert case.side_state == "needs_human" and case.owner is None
    assert "Next question?" not in [t for _, t in messages(rt, cid)]
