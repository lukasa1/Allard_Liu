"""Claims investigation (sub-agent 3) through the real runtime, harness, tools and guards, with a
scripted LM: the orchestrator's handoff, the file review, the veteran's confirmations, the drafts,
the attorney's approval and the filing, then the eval's runner and scorer on the same flow."""

import copy
import re

import pytest
from helpers import events, messages, refusals

from agent.casefile import CaseFile
from agent.investigation import agent as inv
from agent.investigation.cases import load_case
from agent.scripted.investigation import complete_review, oracle_calls, script
from agent.scripted.lm import bad, call, final
from intake_eval.investigation_eval import aggregate, run_investigation_case, score_run
from intake_eval.investigation_veteran import TopicVeteran

CASE = "delgado"
GOAL = "Review the file, confirm each claim with the veteran, draft and file once the attorney approves."


@pytest.fixture
def ic():
    return load_case(CASE)


def handed(rt, lm, ic, first=()):
    """A case at stage 5 that the orchestrator hands to claims investigation; its first turn (the
    diagnosis index, then `first`, then what completes the review) ran."""
    lm.turn("orchestrator", call("run_investigation", goal=GOAL), final())
    lm.turn("investigation", call("list_diagnoses"), *first, *complete_review(ic),
            final(reply="What is your current mailing address?"))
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
    assert not [f for f in rt.store.get_case(cid).investigation.findings if f["condition"] == "knee"]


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



def test_a_turn_with_unusable_output_is_continued_with_its_findings_kept(rt, lm, ic):
    cid = handed(rt, lm, ic, first=review_calls())
    lm.turn("investigation", *[bad()] * 8)  # 2 turn attempts x 2 step tries x 2 adapters  # the veteran's answer: both attempts fail
    lm.turn("investigation", final(reply="Sorry, could you confirm your mailing address again?"))
    rt.message(cid, "915 Mesquite Hollow Dr, Georgetown, TX 78626.")
    rt.wait_until_idle()
    case = rt.store.get_case(cid)
    assert case.owner == "investigation" and case.side_state == "waiting_on_veteran"
    assert case.investigation.findings[0]["id"] == "R1" and case.investigation.continuations == 1
    assert messages(rt, cid)[-1] == ("investigation", "Sorry, could you confirm your mailing address again?")


def test_the_526ez_waits_for_the_diagnosis_index(rt, lm, ic):
    lm.turn("orchestrator", call("run_investigation", goal=GOAL), final())
    lm.turn("investigation", final(reply="What is your current mailing address?"))
    case = rt.import_case(inv.imported_case(ic), "subagent_result", {"result": {"finished": "pass 2"}, "stage": 5},
                          actor="intake")  # fmt: skip
    rt.wait_until_idle()
    cid = case.case_id
    calls = oracle_calls(ic)
    *review, routine = complete_review(ic)
    half = copy.deepcopy(routine)
    half.args["entries"] = routine.args["entries"][:-2]  # the last two index entries left unreviewed
    lm.turn("investigation", *calls[:2], call("list_diagnoses"), *review, half, calls[1], routine, *calls[1:],
            final(reply="Sent to the attorney."))  # fmt: skip
    assert len(routine.args["entries"]) > 2
    rt.message(cid, "915 Mesquite Hollow Dr, Georgetown, TX 78626. Yes to all.")
    rt.wait_until_idle()
    said = refusals(rt, cid)
    assert len([r for r in said if "list_diagnoses first" in r]) == 1  # the draft before the index
    incomplete = [r for r in said if "isn't complete" in r]
    last_two = routine.args["entries"][-2:]
    assert len(incomplete) == 1 and all(e in incomplete[0] for e in last_two) and "rated" not in incomplete[0]
    case = rt.store.get_case(cid)
    assert "526" in case.investigation.drafts and case.investigation.approval == "pending"


def test_the_review_is_complete_when_ratings_issues_and_index_are_covered(rt, lm, ic):
    stones = next(g["id"] for g in ic.diagnoses() if 9 in g["pages"])
    lm.turn("orchestrator", call("run_investigation", goal=GOAL), final())
    lm.turn("investigation", call("list_diagnoses"), call("read_pages", pages=[9]),
            call("record_findings", findings=[{"condition": "kidney stones", "pages": [9], "proposal": "claim_new",
                                               "index_entries": [stones], "reason": "in-service urolithiasis, recurrent"}]),
            call("record_findings", findings=[{"condition": "stones again", "pages": [9], "proposal": "claim_new",
                                               "index_entries": ["D2"], "reason": "D2 isn't on page 9"}]),
            call("mark_routine", entries=["D2", "D999"], why="acute"),
            call("mark_routine", entries=[f"D{n}" for n in range(1, 12)], why="too many at once"),
            final(reply="What is your current mailing address?"))  # fmt: skip
    case = rt.import_case(inv.imported_case(ic), "subagent_result", {"result": {"finished": "pass 2"}, "stage": 5},
                          actor="intake")  # fmt: skip
    rt.wait_until_idle()
    case = rt.store.get_case(case.case_id)
    left = inv.unreviewed(case)
    assert stones not in left["index"]  # settled by the finding that names it and cites its page
    assert len(case.investigation.findings) == 1  # a finding can't settle an entry whose pages it doesn't cite
    assert "D2" in left["index"] and case.investigation.routine == {}  # an unknown id marks nothing
    assert len(left["rated"]) == len(ic.va["ratings"]) and len(left["decided"]) == len(ic.va["contestable_issues"])
    assert len(inv._unreviewed_lines(left)) == 3  # what the turn's context shows under "Left to review"


def test_the_diagnosis_index_groups_repeats_and_keeps_single_page_diagnoses(ic):
    index = ic.diagnoses()
    assert 20 < len(index) < 150  # thousands of pages come down to a list a model can read
    assert any(len(g["pages"]) > 20 for g in index)  # routine notes repeated across the file, grouped
    # a diagnosis on one page, under an OCR-damaged or everyday name, is its own entry
    one_page = {g["pages"][0]: g["text"] for g in index if len(g["pages"]) == 1}
    assert one_page[1448].startswith("Piles") and "urolithiasis" in one_page[9]
    assert "haemorrhoidal" in one_page[1353]  # its note's label reads "Assessrnent" ("rn" for "m")
    assert [g["pages"] for g in index] == sorted([g["pages"] for g in index], key=lambda p: p[0])


def test_the_index_groups_ocr_variants_but_keeps_different_diagnoses_apart():
    from agent.investigation.cases import _ocr_key

    same = [("Fcreign bcdy sensation, resolved withirrigafion", "Foreign body sensation, resolved with irrigation"),
            ("Ccntact derrnatitis, poison ivy, acute", "Contact dermatitis, poison ivy, acute"),
            ("Simple loceration, finger", "Simple laceration, finger"), ("Viral upper respirafory", "Viral upper respiratory")]
    apart = [("Lumbar strain", "Lumbar strain with radiculopathy"), ("Hyperthyroidism", "Hypothyroidism"),
             ("Migraine without aura", "Migraine with aura"), ("Diabetes mellitus type 1", "Diabetes mellitus type 2"),
             ("Patellofemoral pain syndrome, left knee", "Patellofemoral pain syndrome, right knee"),
             ("Contact dermatitis, poison ivy, acute", "Contact dermatitis, chronic, both hands"),
             ("1. Blast exposure. 2. Cephalgia. 3. Ringing in ears", "1. Blast exposure. 2. Cephalgia. 3. Hearing loss"),
             ("Hepatitis A", "Hepatitis C"), ("T4 compression fracture", "L4 compression fracture"), ("OSA", "CSA"),
             ("AOM", "COM"), ("HCV Ab (+)", "HCV Ab (-)")]  # fmt: skip
    assert all(_ocr_key(a) == _ocr_key(b) for a, b in same)
    assert not any(_ocr_key(a) == _ocr_key(b) for a, b in apart)
    assert _ocr_key("poison lvy") != _ocr_key("poison ivy")  # the price: an OCR error in a short word splits an entry


def test_a_rated_id_is_covered_only_by_the_exact_id(rt, lm, ic):
    near = {"condition": "knee", "va_records": ["disability_rating 44719020", "contestable_issues CI-2019-010"],
            "proposal": "leave_off", "reason": "a near miss"}  # fmt: skip
    cid = handed(rt, lm, ic)
    case = rt.store.get_case(cid)
    case.investigation.findings = [{**near, "id": "R1", "pages": []}]
    left = inv.unreviewed(case)
    assert len(left["rated"]) == len(ic.va["ratings"]) and len(left["decided"]) == len(ic.va["contestable_issues"])


@pytest.mark.parametrize("note, entries", [
    ("flexion to 120. A: L knee strain. P: MRI", ["L knee strain"]),
    ("Assessrnent: recurrent haemorrhoidal discase. Plan: banding", ["recurrent haemorrhoidal discase"]),  # OCR'd label
    ("lmpression: gout", ["gout"]), ("DIAGN0SIS: gout", ["gout"]), ("Dx 1: gout", ["gout"]),
    ("Assessment/Plan: gout", ["gout"]), ("A&P: gout", ["gout"]), ("Patient: J. Roe   Dx:gout", ["gout"]),
    ("Surgeon: X, MC Preoperative diagnosis: acute appendicitis.\nPostoperative diagnosis: same, perforated.",
     ["acute appendicitis", "same, perforated"]),
    ("Assessment and Plan:\n1. Lumbar strain: continue PT\n2. Tinnitus: refer audiology",
     ["Lumbar strain: continue PT", "Tinnitus: refer audiology"]),  # one entry per item
    ("Assessment/Plan:\n1. PTSD - stable. Plan: continue sertraline.\n2. Tinnitus - refer audiology.",
     ["PTSD - stable", "Tinnitus - refer audiology"]),  # an item's own plan is skipped
    ("Assessment:\n- PTSD: stable\n- Tinnitus: refer", ["PTSD: stable", "Tinnitus: refer"]),
    ("A/P: #1 PTSD: continue therapy #2 Tinnitus: audiology", ["PTSD: continue therapy", "Tinnitus: audiology"]),
    ("Assessment: Hypertension. Diabetes type 2.", ["Hypertension", "Diabetes type 2"]),  # each sentence
    ("Impression: No acute fracture. Mild DJD of the knee.", ["No acute fracture", "Mild DJD of the knee"]),
    ("Impres sion: tinnitus", ["tinnitus"]), ("Dx/Plan: PTSD", ["PTSD"]),
    ("Assessment: L5 radiculopathy. Strain no worse.   Grace Lee, MD", ["L5 radiculopathy", "Strain no worse"]),
    ("Assessment:\nLumbar Strain\nGrace Lee, MD", ["Lumbar Strain"]),  # the signature doesn't take the line above
    ("Assessment: Gout. Low Back Pain, PT referral placed. Tinnitus.",
     ["Gout", "Low Back Pain, PT referral placed", "Tinnitus"]),  # "Pain, PT" isn't a signature
    ("Assessment:\n1. PTSD\nPlan: continue sertraline\n2. Tinnitus", ["PTSD", "Tinnitus"]),  # the list goes on
    ("Assessment:\n1. PTSD\n\n2. Tinnitus", ["PTSD", "Tinnitus"]),
    ("Impression: Normal study. No fracture. No dislocation. Mild degenerative changes at L4-L5.",
     ["Normal study", "No fracture", "No dislocation", "Mild degenerative changes at L4-L5"]),  # no sentence cap
    ("Problems: HTN; DM2; OSA; GERD; gout", ["HTN", "DM2", "OSA", "GERD", "gout"]),
    ("Assessment: HPI: reviewed. Lumbar strain.", ["Lumbar strain"]),
    ("Assessment: Diabetes mellitus type 2. Neuropathy.", ["Diabetes mellitus type 2. Neuropathy"]),  # "2." isn't a marker
    ("Assessment: bilat. knee pain", ["bilat. knee pain"]), ("Assessment: approx. 2 cm laceration", ["approx. 2 cm laceration"]),
    ("Assessment: Tinea pedis\nPlan\nClotrimazole", ["Tinea pedis"]),
    ("O: exam normal", []), ("Hepatitis A: immune", []), ("Plan A: return to duty", []),
    ("Item 12a: Date entered active duty", []), ("A1: yes", []),
])  # fmt: skip
def test_diagnosis_lines_read_common_note_formats(note, entries):
    from agent.investigation.cases import diagnosis_lines

    assert diagnosis_lines(note) == entries


def test_pages_read_but_not_cited_are_listed(rt, lm, ic):
    cid = handed(rt, lm, ic, first=[call("read_pages", pages=[3, 4]), *review_calls()])
    inv_state = rt.store.get_case(cid).investigation
    assert inv._uncited(inv_state) == [2, 3, 4]  # review_calls reads 1-2 and cites page 1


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


def test_a_condition_outside_the_topic_list_is_answered_by_its_own_name(ic):
    case = copy.deepcopy(ic)
    case.va["veteran_sim"] = {**ic.va["veteran_sim"], "irritable_bowel": "Yes, claim my IBS."}
    assert TopicVeteran(case).respond("Do you want to claim your irritable bowel?") == "Yes, claim my IBS."
    case.va["veteran_sim"] = {**ic.va["veteran_sim"], "inguinal_hernias": "No."}
    assert TopicVeteran(case).respond("Should we claim the inguinal hernia?") == "No."  # singular or plural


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
    covered = len(ic.va["ratings"]) + len(ic.va["contestable_issues"])  # complete_review names each
    assert s["findings"] == len(ic.oracle["526"]["disabilities"]) + covered and s["veteran_replies"] == 1
    assert s["marked_routine"] == len(ic.diagnoses())
    assert "poa_filed_for_firm" not in s["checks"] and s["checks_passed"] == s["checks_total"]  # intake's, seeded
    a = aggregate([s, {**s, "reward": 0.0, "trial": 2}])
    assert a["pass_1"] == 0.5 and a["pass_k"] == 0.0
    broken = {"case": "other", "reward": 0.0, "completed": False, "failure": "runtime not built"}
    a = aggregate([s, broken])
    assert a["pass_1"] == 0.5 and a["runs"] == 2 and a["condition_recall"] == 1  # counted in the reward only
    assert a["check_share"] == 0.5  # partial credit counts the broken run as 0 too
    half = {**s, "reward": 0.0, "checks_passed": s["checks_total"] // 2}
    assert aggregate([half])["check_share"] == (s["checks_total"] // 2) / s["checks_total"]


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


def test_the_same_answers_recorded_twice_in_a_turn_keep_one_row(rt, lm, ic):
    # A retried turn (the model's output failed to parse) runs record_confirmations again.
    cid = handed(rt, lm, ic)
    items = [{"item": "left knee", "wants": True}, {"item": "PTSD", "wants": False}]
    lm.turn("investigation", call("record_confirmations", items=items), call("record_confirmations", items=items),
            final(reply="Thanks."))  # fmt: skip
    rt.message(cid, "Yes to the knee, no to PTSD.")
    rt.wait_until_idle()
    rows = rt.store.get_case(cid).investigation.confirmations
    assert [(r["id"], r["item"], r["wants"]) for r in rows] == [("C1", "left knee", True), ("C2", "PTSD", False)]


def test_search_ranks_a_rare_word_above_routine_pages(ic):
    # Mixing a common word with rare ones must not bury the pages holding the rare ones.
    common = max(("respiratory", "pain", "patient"), key=lambda w: ic.search(w)[1])
    rare = "piles"
    assert ic.search(common)[1] > 25 and 0 < ic.search(rare)[1] < 5
    hits, _ = ic.search(f"{common} {rare}")
    assert rare in hits[0]["matched"]


def test_search_pages_through_a_long_result_and_ranks_the_phrase_first(ic):
    first, total = ic.search("sleep apnea")
    assert total > 25 and len(first) == 25  # the model is told how many matched
    second, _ = ic.search("sleep apnea", offset=25)
    assert second and not {h["page"] for h in first} & {h["page"] for h in second}
    low = ic._lower_pages()
    together = [h for h in first if re.search(r"\bsleep\W*apnea", low[h["page"]])]
    apart = [h for h in first if h not in together]
    assert together and all(t["score"] > a["score"] for t in together for a in apart)
