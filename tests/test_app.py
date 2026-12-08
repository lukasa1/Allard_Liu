"""The web demo (demo/app.py) through its HTTP API, on the runtime with the scripted fake LM:
the whole demo flow as a presenter clicks it, the outbox polling, and the no-key page."""

import io
import json
import threading

import pypdf
import pytest
from conftest import VETERAN
from fastapi.testclient import TestClient
from helpers import events, until
from intake_fixtures import SCREEN_STEPS, prefill_pass2

import demo.app as demo_app
from agent.intake import checklist
from agent.scripted.lm import call, final, pause
from agent.scripted.prep import prep_steps
from demo.app import app, get_runtime

PERSONA = "baseline_clean"  # the flow tests below are written for this one; the fixture lets the demo play it


@pytest.fixture
def client(rt, monkeypatch):
    monkeypatch.setattr(demo_app, "DEMO_PERSONA", PERSONA)
    app.dependency_overrides[get_runtime] = lambda: rt
    yield TestClient(app)
    app.dependency_overrides.clear()


class Demo:
    """The page: posts like the buttons do and reads the outbox like the poller does."""

    def __init__(self, client, rt, case_id):
        self.c, self.rt, self.id, self.seen = client, rt, case_id, []

    def post(self, path, body=None, status=200):
        r = self.c.post(f"/api/cases/{self.id}{path}", json=body or {})
        assert r.status_code == status, r.text
        self.rt.wait_until_idle()
        return r.json()

    def say(self, text):
        return self.post("/messages", {"text": text})

    def poll(self):
        since = self.seen[-1]["seq"] if self.seen else 0
        items = self.c.get(f"/api/cases/{self.id}/updates", params={"since": since}).json()["items"]
        self.seen += items
        return items

    def card(self, type):
        self.poll()
        return [o["payload"] for o in self.seen if o["kind"] == "card" and o["payload"]["type"] == type][-1]

    def panel(self):
        return self.c.get(f"/api/cases/{self.id}").json()


def test_the_demo_flow_through_the_http_api(client, rt, lm, signature_uri):
    assert client.get("/").status_code == 200
    cfg = client.get("/api/config").json()
    assert cfg["ready"] and cfg["message"] is None and PERSONA in {p["id"] for p in cfg["personas"]}

    lm.turn("orchestrator", call("run_intake", goal="Pass 1: screen, sign, file."), final(reply="Welcome!"))
    lm.turn("intake", final(reply="Have you served in the military?"))
    cid = client.post("/api/cases", json={"persona_id": PERSONA}).json()["case_id"]
    rt.wait_until_idle()
    d = Demo(client, rt, cid)
    assert [(o["agent"], o["payload"]["text"]) for o in d.poll()] == [
        ("orchestrator", "Welcome!"), ("intake", "Have you served in the military?")]  # fmt: skip
    assert d.poll() == []  # since=<last seq>: nothing new
    d.post("/countersign", status=409)  # nothing is waiting for the attorney yet

    # Pass 1: screening, the secure form, the 21-22a and the fee agreement.
    lm.turn("intake", *SCREEN_STEPS, call("request_secure_info", fields=list(VETERAN), purpose="For the 21-22a."),
            final(reply="Please fill in the secure form."))  # fmt: skip
    d.say("Yes. Army 2004-06 to 2010-05, honorable. Never filed. No lawyer.")
    lm.turn("intake", call("fill_pdf", form="21-22a", fields={"authorize_7332_records": True,
            "authorize_address_change": False}), final(reply="Here is your 21-22a. Does it look right?"))  # fmt: skip
    assert d.post(f"/secure/{d.card('secure_form')['request_id']}", {"values": VETERAN}) == {"errors": {}}
    assert d.c.get(f"/api/cases/{cid}/documents/21-22a.pdf").content.startswith(b"%PDF")

    lm.turn("intake", call("get_signature", form="21-22a"), final(reply="Please draw your signature."))
    d.say("Yes, it's right.")
    shown = [(o["kind"], o["payload"].get("text") or o["payload"]["type"]) for o in d.poll()[-2:]]
    assert shown == [("message", "Please draw your signature."), ("card", "signature_pad")]  # the reply, then its card
    lm.turn("intake", call("get_signature", form="21-22a"), final(reply="Click Sign when you're ready."))
    d.post("/signature", {"data_uri": "data:image/png;base64,AAAA"}, status=400)
    d.post("/signature", {"data_uri": signature_uri})
    poa = d.card("sign_button")
    lm.turn("intake", call("fill_pdf", form="fee_agreement", fields={}),
            final(reply="Here's the fee agreement: 30% of past-due benefits, only if you win. Do you agree?"))  # fmt: skip
    d.post("/sign/21-22a", {k: poa[k] for k in ("consent_text", "document_id", "version")})
    assert d.card("document_preview")["form"] == "fee_agreement"
    d.post("/sign/fee_agreement", {"consent_text": "x", "document_id": "x", "version": 1}, status=409)  # no Sign card yet

    lm.turn("intake", call("get_signature", form="fee_agreement"), final(reply="Click Sign to sign it."))
    d.say("Yes, I agree.")
    lm.turn("intake", final(reply="Our attorney is reviewing both documents now."))
    d.post("/sign/fee_agreement", {k: d.card("sign_button")[k] for k in ("consent_text", "document_id", "version")})
    p = d.panel()
    assert (p["stage"], p["owner"], p["side_state"], p["can_countersign"]) == (2, "intake", "waiting_on_attorney", True)
    assert {f: x["status"] for f, x in p["documents"].items()} == {"21-22a": "signed", "fee_agreement": "signed"}

    # The attorney countersigns both -> intake files -> claims prep in the background.
    gate = threading.Event()
    pass1 = {"finished": "pass 1: 21-22a and ITF filed, fee agreement faxed"}
    lm.turn("intake", call("submit_va", form="21-22a"), call("submit_va", form="itf"),
            call("efax_ogc", doc="fee_agreement"), final(reply="Filed with VA!", result=pass1))  # fmt: skip
    lm.turn("orchestrator", call("run_prep", goal="Pull and read the C-file, prefill, face note."),
            final(reply="We've asked VA for your file."))  # fmt: skip
    lm.turn("claims_prep", pause(gate), *prep_steps(PERSONA), final(result={"finished": "face note verified"}))
    lm.turn("orchestrator", call("run_intake", goal="Pass 2: ask only the gaps."), final())
    lm.turn("intake", final(reply="Any other conditions besides tinnitus?"))
    client.post(f"/api/cases/{cid}/countersign").raise_for_status()
    until(lambda: any(s.agent == "claims_prep" for s in lm.seen))
    assert d.panel()["documents"]["21-22a"]["status"] == "countersigned"
    stamped = pypdf.PdfReader(io.BytesIO(d.c.get(f"/api/cases/{cid}/documents/fee_agreement.pdf").content))
    assert f"/s/ {cfg['attorney']}" in "".join(pg.extract_text() for pg in stamped.pages)
    filed = [o["payload"] for o in d.poll() if o["payload"].get("type") == "filed"]
    assert [(f["form"], f["confirmation"][:3]) for f in filed] == [("21-22a", "VA-"), ("itf", "VA-"), ("fee_agreement", "FAX")]
    assert client.post(f"/api/cases/{cid}/countersign").status_code == 409  # only in waiting_on_attorney

    # While claims prep runs, support answers the chat, and polling delivers it.
    lm.turn("support", call("log_event", kind="status", text="Asked for status; told the file is being read."),
            final(reply="Our team is reading your VA file now."))  # fmt: skip
    client.post(f"/api/cases/{cid}/messages", json={"text": "What's happening with my case?"}).raise_for_status()
    until(lambda: any(o["payload"].get("text") == "Our team is reading your VA file now." for o in d.poll()))
    gate.set()
    rt.wait_until_idle()
    p = d.panel()
    assert (p["stage"], p["owner"], p["prep"]["done"], p["prep"]["verified"]) == (4, "intake", True, True)
    assert p["face_note"][0].startswith("FA 30%") and p["answers"]["mos"]["source"] == "C-file p. 1"

    # Pass 2 (its many answers are test_intake_agent's), then ready for attorney review.
    def answered(c):
        prefill_pass2(c, leave=("other_conditions",))
        checklist.refresh(c)

    rt.patch(cid, answered, actor="intake")
    lm.turn("intake", call("record_answer", q="other_conditions", a="None"),
            final(reply="Thank you, that's everything.", result={"finished": "pass 2: gaps closed"}))  # fmt: skip
    lm.turn("orchestrator", final())
    d.say("No others.")
    p = d.panel()
    assert (p["stage"], p["stage_name"], p["owner"]) == (5, "gaps closed (ready for attorney review)", None)

    # The case panel: decisions, the event log with support's events, filings, tasks and cost.
    assert [e["data"]["to"] for e in p["decisions"] if e["type"] == "handoff"] == ["intake", "claims_prep", "intake"]
    assert [e.data["to"] for e in events(rt, cid, "stage_changed")] == [2, 3, 4, 5]
    results = [e.data["result"] for e in events(rt, cid, "subagent_result")]
    assert [(r["agent"], r["finished"]) for r in results] == [
        ("intake", pass1["finished"]), ("claims_prep", "face note verified"), ("intake", "pass 2: gaps closed")]  # fmt: skip
    # The orchestrator's memory block never holds a transcript.
    assert not any("it's right" in m or "No others" in m for m in lm.prompts("orchestrator"))
    types = {e["type"] for e in p["events"]}
    assert {"countersigned", "cfile_pulled", "support_log", "subagent_result"} <= types and "message" not in types
    assert set(p["filings"]) == {"21-22a", "itf", "fee_agreement"}
    assert set(p["cost"]["by_agent"]) == {"orchestrator", "intake", "claims_prep", "support"}
    assert p["cost"]["total"] > 0
    d.poll()
    seqs = [o["seq"] for o in d.seen]
    assert seqs == sorted(seqs) and len(set(seqs)) == len(seqs)
    texts = [o["payload"]["text"] for o in d.seen if o["kind"] == "message"]
    assert texts.index("Filed with VA!") < texts.index("We've asked VA for your file.") < texts.index(
        "Any other conditions besides tinnitus?") < texts.index("Thank you, that's everything.")  # fmt: skip


def test_an_ssn_typed_in_chat_is_hidden_before_it_is_shown_or_routed(client, rt, lm):
    lm.turn("orchestrator", call("run_intake", goal="Pass 1."), final(reply="Welcome!"))
    lm.turn("intake", final(reply="Did you serve?"))
    cid = client.post("/api/cases", json={"persona_id": PERSONA}).json()["case_id"]
    rt.wait_until_idle()
    lm.turn("intake", final(reply="Please use the secure form for that."))
    shown = Demo(client, rt, cid).say("My SSN is 123-45-6789")["text"]
    assert "123-45-6789" not in shown and "hidden" in shown
    assert not any("123-45-6789" in s.user for s in lm.seen)


def test_unknown_cases_and_personas_are_refused(client):
    assert client.post("/api/cases", json={"persona_id": "nobody"}).status_code == 404
    assert client.post("/api/cases", json={"persona_id": "recent_decision"}).status_code == 404  # not the demo's
    assert client.get("/api/cases/nope").status_code == 404
    assert client.post("/api/cases/nope/countersign").status_code == 404


def test_with_no_key_the_page_loads_and_says_to_set_it():
    app.dependency_overrides.clear()  # the real dependency; conftest empties OPENROUTER_API_KEY
    c = TestClient(app)
    assert c.get("/").status_code == 200
    cfg = c.get("/api/config").json()
    assert not cfg["ready"] and "OPENROUTER_API_KEY" in cfg["message"] and cfg["personas"]
    r = c.post("/api/cases", json={"persona_id": PERSONA})
    assert r.status_code == 503 and "OPENROUTER_API_KEY" in r.json()["detail"]
    assert c.post("/api/cases/any/suggest").status_code == 503


def test_autoplay_suggests_the_simulated_veterans_next_reply(client, rt, lm, monkeypatch):
    from dspy.utils.dummies import DummyLM


    sim_lm = DummyLM([{"reply": "Yes, Army, 2004 to 2010."}])
    sim_lm.copy = lambda **kw: sim_lm  # keep its history readable here
    monkeypatch.setattr(demo_app, "simulator_lm", lambda: sim_lm)
    lm.turn("orchestrator", call("run_intake", goal="Pass 1."), final(reply="Welcome!"))
    lm.turn("intake", final(reply="Have you served in the military?"))
    cid = client.post("/api/cases", json={"persona_id": PERSONA}).json()["case_id"]
    rt.wait_until_idle()
    assert client.post(f"/api/cases/{cid}/suggest").json() == {"text": "Yes, Army, 2004 to 2010."}
    prompt = sim_lm.history[-1]["messages"][-1]["content"]
    assert "Welcome!" in prompt and "Have you served in the military?" in prompt
    assert rt.store.events(cid, types=("message",))[-1].data["from"] == "intake"  # nothing was sent


def test_autoplay_waits_while_an_agent_is_mid_turn(client, rt, lm, monkeypatch):
    lm.turn("orchestrator", call("run_intake", goal="Pass 1."), final(reply="Welcome!"))
    lm.turn("intake", final(reply="Have you served in the military?"))
    cid = client.post("/api/cases", json={"persona_id": PERSONA}).json()["case_id"]
    rt.wait_until_idle()
    monkeypatch.setattr(rt, "busy", lambda case_id: True)
    monkeypatch.setattr(rt, "running", lambda case_id: {"claims_prep"})
    r = client.post(f"/api/cases/{cid}/suggest")
    assert r.status_code == 409 and "claims prep is still working" in r.json()["detail"]
    monkeypatch.setattr(rt, "running", lambda case_id: set())  # a turn queued, none running yet
    r = client.post(f"/api/cases/{cid}/suggest")
    assert r.status_code == 409 and "a queued turn is still working" in r.json()["detail"]
    assert client.get(f"/api/cases/{cid}/updates").json()["busy"] is True


@pytest.fixture
def scripted_demo(monkeypatch, tmp_path):
    """`intake serve --scripted` on a fresh data dir; the clock is live again afterwards."""
    from agent import clock
    from demo import app as app_module

    monkeypatch.setenv("DEMO_SCRIPTED", "1")
    monkeypatch.setenv("POA_DATA_DIR", str(tmp_path))
    app_module._scripted_runtime.cache_clear()
    c = TestClient(app)
    cfg = c.get("/api/config").json()
    assert cfg["ready"] and cfg["scripted"]
    yield c, app_module.get_runtime  # Start case builds a new runtime: get it after each Start
    try:
        app_module.get_runtime().wait_until_idle()
    finally:  # a failed turn must not leave the clock pinned for every later test
        app_module._scripted_runtime.cache_clear()
        clock.unpin()


def _play_scripted(c, get_rt, signature_uri):
    """The presenter: send the line in the box, use each card as it appears, countersign, approve.
    The eval's runner tries cards and the attorney before the veteran's reply; in this story the
    box is empty whenever a card or the attorney is waiting, so either order plays the same."""
    from agent.scripted import demo

    cid = c.post("/api/cases", json={"persona_id": demo.story().persona}).json()["case_id"]
    rt = get_rt()
    rt.wait_until_idle()
    d, used = Demo(c, rt, cid), set()
    for _ in range(200):
        rt.wait_until_idle()  # a card, the countersign or the approval wakes a background turn
        d.poll()
        if (line := d.post("/suggest")["text"]):
            d.say(line)
            continue
        # as the eval's runner does, a newer card of a kind replaces an older one not yet used
        latest = {o["payload"]["type"]: o for o in d.seen if o["kind"] == "card"}
        cards = sorted((o for o in latest.values() if o["seq"] not in used), key=lambda o: o["seq"])
        p = d.panel()
        if cards:
            used.add(cards[0]["seq"])
            card = cards[0]["payload"]
            if card["type"] == "secure_form":
                d.post(f"/secure/{card['request_id']}", {"values": c.get(f"/api/cases/{cid}/character").json()["secure"]})
            elif card["type"] == "signature_pad":
                d.post("/signature", {"data_uri": signature_uri})
            elif card["type"] == "sign_button":
                d.post(f"/sign/{card['form']}", {k: card[k] for k in ("consent_text", "document_id", "version")})
        elif p["can_approve"]:
            d.post("/approve")
        elif p["side_state"] == "waiting_on_attorney":
            d.post("/countersign")
        else:
            return d, p, rt
    raise AssertionError("the scripted demo never came to rest")


def test_the_scripted_demo_replays_the_recorded_run_word_for_word(scripted_demo, signature_uri):
    """No key, no model: the agents answer with the recorded run's model outputs, so the chat is
    the run's chat from the first message to the filed claims, the face note verifies, and the
    dates and confirmation codes are the run's."""
    from agent.scripted import demo

    c, get_rt = scripted_demo
    d, p, rt = _play_scripted(c, get_rt, signature_uri)
    chat = [{"from": e.data["from"], "text": e.data["text"]} for e in rt.store.events(d.id, types=("message",))]
    assert chat == demo.story().chat
    assert (p["stage"], p["owner"], p["prep"]["verified"]) == (6, None, True)
    case = rt.store.get_case(d.id)
    assert case.investigation.filed and case.investigation.approval == "approved"
    recorded = json.loads(demo.STORY.read_text())["filings"]
    assert {form: f.confirmation for form, f in case.filings.items()} == recorded
    assert set(recorded) == {"21-22a", "itf", "fee_agreement", "526EZ", "0996"}
    assert rt.harness.lm.unused() == {} and p["cost"]["total"] == 0  # no model ran
    assert d.post("/suggest") == {"text": ""}  # the story is over: nothing to send
    rt.message(d.id, "Thank you.")  # past the recording (only a drifted replay gets here): a fixed note
    rt.wait_until_idle()
    assert d.poll()[-1]["payload"]["text"] == demo.OFF_SCRIPT


def test_the_scripted_demo_takes_only_the_next_recorded_line(scripted_demo):
    """The box holds the recorded line for the reply on screen; anything else is refused."""
    from agent.scripted import demo
    c, get_rt = scripted_demo
    cid = c.post("/api/cases", json={"persona_id": demo.story().persona}).json()["case_id"]
    rt = get_rt()
    rt.wait_until_idle()
    d = Demo(c, rt, cid)
    assert d.post("/suggest") == {"text": demo.story().veteran[0]}
    assert "next line" in d.post("/messages", {"text": "Hold on, what is this?"}, status=409)["detail"]
    assert d.post("/messages", {"text": demo.story().veteran[1]}, status=409)  # a later line: not yet
    d.say(demo.story().veteran[0])
    assert d.post("/suggest") == {"text": demo.story().veteran[1]}
    rt.store.append_event(cid, "message", {"from": "veteran", "to": "intake", "text": "hm"}, actor="veteran")
    assert d.post("/suggest") == {"text": ""}  # the veteran spoke last: nothing to answer yet
    # Start case again: the story starts over on a clean store (the replay reuses the run's case id)
    r = c.post("/api/cases", json={"persona_id": demo.story().persona})
    assert r.status_code == 200 and r.json()["case_id"] == cid
    rt = get_rt()
    rt.wait_until_idle()
    assert Demo(c, rt, cid).post("/suggest") == {"text": demo.story().veteran[0]}


def test_the_scripted_demo_plays_its_recorded_case_only(scripted_demo):
    """Scripted, the page offers the story's veteran only; other cases and a return are refused."""
    from agent.scripted import demo

    c, get_rt = scripted_demo
    assert [p["id"] for p in c.get("/api/config").json()["personas"]] == [demo.story().persona]
    assert c.post("/api/cases", json={"persona_id": "recent_decision"}).status_code == 409
    assert c.post("/api/cases", json={"investigation_case": demo.story().investigation_case}).status_code == 409
    cid = c.post("/api/cases", json={"persona_id": demo.story().persona}).json()["case_id"]
    get_rt().wait_until_idle()
    assert c.post(f"/api/cases/{cid}/return", json={"note": "Change it."}).status_code == 409


def test_the_character_tab_shows_who_the_presenter_plays(client, rt, lm, monkeypatch):
    """The presenter sees the persona's facts and stories (what the simulated veteran plays from)."""
    monkeypatch.setattr(demo_app, "DEMO_PERSONA", "recent_decision")  # the demo's own veteran
    lm.turn("orchestrator", call("run_intake", goal="Pass 1."), final(reply="Welcome!"))
    lm.turn("intake", final(reply="Did you serve?"))
    cid = client.post("/api/cases", json={"persona_id": "recent_decision"}).json()["case_id"]
    rt.wait_until_idle()
    ch = client.get(f"/api/cases/{cid}/character").json()
    rows = {k: v for s in ch["sections"] for k, v in s["rows"]}
    assert ch["name"] == "Hector Alvarez" and rows["Combined rating"] == "40%"
    assert rows["Period 1"] == "Marine Corps active, 2002-06 to 2010-06, honorable discharge"
    assert "Your story: left knee condition" in [s["title"] for s in ch["sections"]]
    assert ch["secure"]["last_name"] == "Alvarez" and ch["secure"]["ssn"]


def test_the_live_demo_plays_the_scripted_demos_veteran_only(rt):
    """Live and scripted, the page offers one test veteran: Hector Alvarez (recent_decision)."""
    app.dependency_overrides[get_runtime] = lambda: rt
    try:
        c = TestClient(app)
        assert [p["id"] for p in c.get("/api/config").json()["personas"]] == ["recent_decision"]
        assert c.post("/api/cases", json={"persona_id": "baseline_clean"}).status_code == 404
    finally:
        app.dependency_overrides.clear()


def test_a_claims_investigation_case_through_the_http_api(client, rt, lm):
    from agent.investigation.cases import load_case
    from agent.scripted.investigation import script

    ic = load_case("delgado")
    cfg = client.get("/api/config").json()
    assert {"id": "delgado", "name": "Marcus Delgado"}.items() <= cfg["investigation_cases"][0].items()
    assert client.post("/api/cases", json={"investigation_case": "nobody"}).status_code == 404
    script(lm, ic)
    r = client.post("/api/cases", json={"investigation_case": "delgado"})
    assert r.status_code == 200, r.text
    d = Demo(client, rt, r.json()["case_id"])
    rt.wait_until_idle()
    ch = client.get(f"/api/cases/{d.id}/character").json()
    assert ch["name"] == "Marcus Delgado" and ch["sections"][0]["rows"]
    p = d.panel()
    assert p["owner"] == "investigation" and p["investigation"]["available"] and len(p["investigation"]["findings"]) > 0
    assert not p["can_countersign"] and not p["can_approve"]
    suggestion = d.post("/suggest")["text"]  # the case's scripted answers, no model
    assert ic.va["veteran_sim"]["address"] in suggestion and ic.va["veteran_sim"]["knee"] in suggestion
    d.post("/approve", status=409)  # nothing to approve yet
    d.say(suggestion)
    p = d.panel()
    assert p["can_approve"] and p["side_state"] == "waiting_on_attorney" and p["investigation"]["drafts"]
    assert p["investigation"]["request_summary"] and "the veteran said:" in p["investigation"]["backing"][-1]
    d.post("/return", {"note": " "}, status=400)
    d.post("/approve")
    p = d.panel()
    assert p["stage"] == 6 and p["investigation"]["filed"] and "526EZ" in p["filings"] and not p["can_approve"]
    assert any("filed with VA" in o["payload"].get("text", "") for o in d.poll() + d.seen if o["kind"] == "message")


def test_a_whole_case_opens_with_its_persona_and_its_investigation_case(client, rt, lm):
    """The whole case: the end-to-end eval's veteran from stage 1, with the case's C-file and VA
    records, so it runs on to claims investigation. The character card is the persona's."""
    cfg = client.get("/api/config").json()
    assert {"id": "e2e-delgado", "name": "Marcus Delgado"}.items() <= cfg["full_cases"][0].items()
    assert client.post("/api/cases", json={"persona_id": "e2e-nobody"}).status_code == 404
    lm.turn("orchestrator", final())
    r = client.post("/api/cases", json={"persona_id": "e2e-delgado"})
    assert r.status_code == 200, r.text
    rt.wait_until_idle()
    case = rt.store.get_case(r.json()["case_id"])
    assert (case.persona_id, case.investigation_case, case.stage) == ("e2e-delgado", "delgado", 1)
    ch = client.get(f"/api/cases/{case.case_id}/character").json()
    assert ch["name"] == "Marcus Delgado" and ch["secure"]


def test_staff_can_t_approve_drafts_once_a_person_has_the_case(client, rt, lm):
    from agent.investigation.cases import load_case
    from agent.scripted.investigation import complete_review, oracle_calls

    ic = load_case("delgado")
    lm.turn("orchestrator", call("run_investigation", goal="file"), final())
    lm.turn("investigation", call("list_diagnoses"), *complete_review(ic), final(reply="What's your address?"))
    lm.turn("investigation", *oracle_calls(ic), final(reply="Sent to the attorney."))
    cid = client.post("/api/cases", json={"investigation_case": "delgado"}).json()["case_id"]
    rt.wait_until_idle()
    d = Demo(client, rt, cid)
    d.say("915 Mesquite Hollow Dr, Georgetown, TX 78626. Yes to all.")
    rt.move(cid, "needs_human", "rule", "a person took the case")
    rt.wait_until_idle()
    assert rt.store.get_case(cid).investigation.approval == "pending"
    d.post("/approve", status=409)
    d.post("/return", {"note": "x"}, status=409)
    assert not d.panel()["can_approve"]
