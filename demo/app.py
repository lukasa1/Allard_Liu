"""The web demo on the runtime (agent/runtime.py): the veteran's chat and cards, the
attorney's countersign, and the case panel.

Run:  uv run intake serve        then open http://localhost:8000
(or:  uv run uvicorn demo.app:app --port 8000)

It needs OPENROUTER_API_KEY. Without the key the page still loads and says to set it; every
case endpoint answers 503 with the same message. `intake serve --scripted` needs no key:
it plays one recorded whole case (agent/scripted/demo.py) on the same runtime with no model, from
the veteran's first message to the filed claims.

Live, the demo plays one synthetic test veteran, Hector Alvarez (recent_decision; its synthetic
C-file is what claims prep pulls), and can also open a claims-investigation case
(agent/data/investigation_cases) two ways: the whole case, as the end-to-end eval runs it (the
case's veteran from his first message, through intake and claims prep on the case's scanned C-file,
to claims investigation and the filings), or investigation only, starting at stage 5 with intake's
filings done. Either way the staff panel approves or returns claims investigation's drafts. Live
cases run on the real clock, not the eval's pinned one (each case's records are dated as of its
case date). Chat as the veteran. Agents reach the page only through the outbox, which the page polls
(GET /api/cases/<id>/updates?since=<seq>), so a reply from a background turn (the orchestrator's
wake, claims prep's return, pass 2's first question) shows up without the veteran typing.

This is the trusted host: only it captures ID numbers (secure form -> vault), signs (the veteran's
click) and countersigns (the staff panel), through agent.intake.documents. SYNTHETIC DATA ONLY.
"""

from __future__ import annotations

import base64
import binascii
import os
import shutil
import threading
from functools import lru_cache
from io import BytesIO
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel

from agent import config
from agent.casefile import STAGE_NAMES, CaseFile
from agent.ingest import redact_chat
from agent.intake import documents
from agent.investigation import agent as inv_agent
from agent.investigation.cases import case_ids, load_case
from agent.personas import get_persona
from agent.runtime import Runtime, make_runtime
from poa_skill.service import FORMS, WorkflowError

config.load_env()
app = FastAPI(title="VA claims agent demo")
STATIC = Path(__file__).parent / "static"
DEMO_PERSONA = "recent_decision"  # the live demo's own test veteran (scripted: the story's)
NO_KEY = ("Set OPENROUTER_API_KEY (in your shell or the repo's .env) and restart the server: the "
          "demo's agents run on Claude Haiku 5.5 through OpenRouter.")  # fmt: skip
STAFF = "Attorney (demo staff panel)"
PNG_PREFIX = "data:image/png;base64,"
DECISION_EVENTS = ("handoff", "stage_changed", "side_state_changed", "task_created", "refused")


@lru_cache(maxsize=1)
def _live_runtime() -> Runtime:
    return make_runtime(config.data_dir() / "demo", config.make_lm())


def scripted() -> bool:
    """`intake serve --scripted`: one story played with no model (agent/scripted/demo.py)."""
    return os.environ.get("DEMO_SCRIPTED") == "1"


@lru_cache(maxsize=1)
def _scripted_runtime() -> Runtime:
    from agent.scripted.demo import OFF_SCRIPT
    from agent.scripted.kb import FaqKB
    from agent.scripted.lm import ScriptedLM

    # An unpriced model name: the traces cost nothing, as no model runs.
    return make_runtime(_scripted_dir(), ScriptedLM("scripted", fallback=OFF_SCRIPT), kb=FaqKB())


def _scripted_dir() -> Path:
    return config.data_dir() / "demo-scripted"


def _fresh_scripted_runtime() -> Runtime:
    """A new story on an empty store: the replay pins the run's seed, so every case it opens has
    the run's case id and document ids, and the last story's (this server's or an earlier one's)
    would collide."""
    _scripted_runtime.cache_clear()
    shutil.rmtree(_scripted_dir(), ignore_errors=True)
    return _scripted_runtime()


_SCRIPTED_SEND = threading.Lock()  # scripted: a Start, or the check of the next line and its sending


def get_runtime() -> Runtime | None:
    """The live runtime, or None with no key; the scripted one with --scripted. Tests override
    this with a scripted-LM runtime."""
    if scripted():
        return _scripted_runtime()
    return _live_runtime() if os.environ.get("OPENROUTER_API_KEY") else None


MaybeRuntime = Annotated[Runtime | None, Depends(get_runtime)]


def runtime(rt: MaybeRuntime) -> Runtime:
    if rt is None:
        raise HTTPException(503, NO_KEY)
    return rt


Live = Annotated[Runtime, Depends(runtime)]  # 503 with NO_KEY when there is no key


def _case(rt: Runtime, case_id: str) -> CaseFile:
    if not rt.store.exists(case_id):
        raise HTTPException(404, "no such case: press Start")
    return rt.store.get_case(case_id)


def _active(case: CaseFile) -> None:
    """A card does nothing once the case is with a person or closed."""
    if case.parked:
        raise HTTPException(409, f"This case is {case.side_state.replace('_', ' ')}; the card is no longer valid.")


# ------------------------------------------------------------------------------ page and setup


@app.get("/")
def index():
    return FileResponse(STATIC / "app.html")


@app.get("/api/config")
def get_config(rt: MaybeRuntime):
    out = {"ready": rt is not None, "message": None if rt else NO_KEY, "attorney": documents.attorney_name(),
           "scripted": scripted()}  # fmt: skip
    if scripted():
        from agent.scripted import demo

        p = get_persona(demo.story().persona)
        out["personas"] = [{"id": p.id, "name": p.display_name, "summary": "The recorded whole case, replayed with "
                            "no model: intake, claims prep and claims investigation, to the filed claims."}]  # fmt: skip
    else:
        p = get_persona(DEMO_PERSONA)
        out["personas"] = [{"id": p.id, "name": p.display_name, "summary": p.summary}]
    out["investigation_cases"] = [] if scripted() else [_icase_summary(i) for i in demo_cases()]
    out["full_cases"] = [] if scripted() else [_full_summary(i) for i in demo_cases()]
    return out


def demo_cases() -> list[str]:
    """The cases claims investigation can be tried on: those that file (a stop case never reaches it),
    the dev case first."""
    from intake_eval.e2e_eval import role

    cases = [load_case(i) for i in case_ids()]
    return [ic.case_id for ic in sorted(cases, key=lambda ic: (ic.split != "dev", ic.case_id)) if role(ic) == "file"]


def _icase_summary(case_id: str) -> dict:
    v = load_case(case_id).va["veteran"]
    return {"id": case_id, "name": f"{v['firstName']} {v['lastName']}",
            "summary": "Claims investigation: intake is done; review the C-file, confirm each claim, file."}  # fmt: skip


def _full_summary(case_id: str) -> dict:
    p = get_persona(f"e2e-{case_id}")
    return {"id": p.id, "name": p.display_name,
            "summary": "The whole case: intake, claims prep and claims investigation, to the filed claim."}  # fmt: skip


class NewCase(BaseModel):
    persona_id: str | None = None
    investigation_case: str | None = None


@app.post("/api/cases")
def new_case(body: NewCase, rt: Live):
    if scripted():  # one case at a time: a new case starts the story over
        from agent.scripted import demo

        story = demo.story()
        if body.persona_id != story.persona or body.investigation_case is not None:
            raise HTTPException(409, f"The scripted demo plays its recorded case only ({story.persona!r}).")
        with _SCRIPTED_SEND:  # one Start at a time, and no send in between: the seeded IDs are global
            rt.wait_until_idle()
            rt = _fresh_scripted_runtime()
            story.load(rt.harness.lm)
            return {"case_id": rt.open_case(story.persona, investigation_case=story.investigation_case).case_id}
    if body.investigation_case is not None:
        if body.investigation_case not in demo_cases():  # a case that files: the ones the page lists
            raise HTTPException(404, f"no investigation case {body.investigation_case!r}")
        case = inv_agent.imported_case(load_case(body.investigation_case))
        return {"case_id": rt.import_case(case, "subagent_result", inv_agent.INTAKE_DONE, actor="intake").case_id}
    if body.persona_id and body.persona_id.startswith("e2e-"):  # the whole case, as the e2e eval runs it
        if body.persona_id.removeprefix("e2e-") not in demo_cases():
            raise HTTPException(404, f"no end-to-end case {body.persona_id!r}")
        persona = get_persona(body.persona_id)
        return {"case_id": rt.open_case(persona.id, investigation_case=persona.investigation_case).case_id}
    if body.persona_id != DEMO_PERSONA:
        raise HTTPException(404, f"the demo plays {DEMO_PERSONA!r} only")
    return {"case_id": rt.open_case(body.persona_id).case_id}


# ------------------------------------------------------------------------------ chat and delivery


class Chat(BaseModel):
    text: str


@app.post("/api/cases/{case_id}/messages")
def chat(case_id: str, body: Chat, rt: Live):
    """Queue the veteran's message (the runtime redacts, checks for a crisis and routes it).
    Returns the text as the agents see it: ID numbers hidden."""
    _case(rt, case_id)
    if not body.text.strip():
        raise HTTPException(400, "empty message")
    if scripted():  # only the recorded run's next line: the agents' answers are the run's
        from agent.scripted import demo

        with _SCRIPTED_SEND:
            if rt.busy(case_id) or body.text.strip() != _scripted_line(rt, case_id).strip():
                raise HTTPException(409, demo.NOT_NEXT)
            rt.message(case_id, body.text)
        return {"text": redact_chat(body.text)[0]}
    rt.message(case_id, body.text)
    return {"text": redact_chat(body.text)[0]}


@lru_cache(maxsize=1)
def simulator_lm():
    return config.make_lm(role="simulator")


@app.post("/api/cases/{case_id}/suggest")
def suggest(case_id: str, rt: Live):
    """The input box's suggestion (Tab takes it). Live: the eval's simulated veteran (the case's
    persona, intake_eval/simulator.py) writes the next reply from the chat so far, so it follows
    whatever really happened. Scripted: the story's line for the agent's last reply, or none
    once the chat left the script. Like the eval's runner, it waits for idle: 409
    while any turn is queued or running (claims prep in the background included)."""
    from intake_eval.simulator import DSPySimulator, load_chat

    case = _case(rt, case_id)
    if rt.busy(case_id):
        running = ", ".join(sorted(rt.running(case_id))).replace("_", " ") or "a queued turn"
        raise HTTPException(409, f"Wait: {running} is still working.")
    if scripted():  # the story's line for the reply last shown; none once the chat left the script
        return {"text": _scripted_line(rt, case_id)}
    if case.investigation_case and not case.persona_id:  # investigation only: the eval's topic veteran, no model
        from intake_eval.investigation_veteran import TopicVeteran

        chat = [e.data for e in rt.store.events(case_id, types=("message",))]
        last_vet = max((i for i, m in enumerate(chat) if m["from"] == "veteran"), default=-1)
        unread = "\n\n".join(m["text"] for m in chat[last_vet + 1:] if m.get("to") == "veteran")
        done = case.parked or case.investigation.filed
        return {"text": TopicVeteran(load_case(case.investigation_case)).respond(unread) if unread and not done else ""}
    sim = DSPySimulator(get_persona(case.persona_id), simulator_lm())
    unread = load_chat(sim, [e.data for e in rt.store.events(case_id, types=("message",))])
    return {"text": sim.respond(unread or "(The assistant is waiting for you.)")}


def _scripted_line(rt: Runtime, case_id: str) -> str:
    """The recorded run's veteran line for the reply last shown ("" if the veteran spoke last)."""
    from agent.scripted import demo

    chat = rt.store.events(case_id, types=("message",))
    last = chat[-1].data if chat else None
    return demo.story().suggestion(last["text"] if last and last["from"] != "veteran" else None)


@app.get("/api/cases/{case_id}/character")
def character(case_id: str, rt: Live):
    """The Character tab: who the presenter plays (the same facts the simulated veteran plays
    from), and the secure form's test values, filled in for them. Synthetic data only."""
    from intake_eval.runner import SECURE_FIELDS, secure_form_values
    from intake_eval.simulator import character_card

    case = _case(rt, case_id)
    if case.investigation_case and not case.persona_id:  # investigation only: no persona, the case's topics
        ic = load_case(case.investigation_case)
        v = ic.va["veteran"]
        rows = [[k.replace("_", " "), line] for k, line in ic.va["veteran_sim"].items()]
        return {"name": f"{v['firstName']} {v['lastName']}", "secure": {},
                "summary": "Intake is done. Claims investigation will ask you about your address and each condition.",
                "sections": [{"title": "What you say about each topic", "rows": rows}]}  # fmt: skip
    persona = get_persona(case.persona_id)
    return {"name": persona.display_name, "summary": persona.summary, "sections": character_card(persona),
            "secure": secure_form_values(persona, list(SECURE_FIELDS))}  # fmt: skip


@app.get("/api/cases/{case_id}/updates")
def updates(case_id: str, rt: Live, since: int = 0):
    """The outbox after `since`, in order: messages and cards. `running`: agents mid-turn; `busy`:
    any turn queued or running (the input box's suggestion waits for it)."""
    _case(rt, case_id)
    items = rt.updates(case_id, since)
    return {"items": [o.model_dump() for o in items], "running": sorted(rt.running(case_id)), "busy": rt.busy(case_id)}


# ------------------------------------------------------------------------------ the veteran's cards


class SecureForm(BaseModel):
    values: dict[str, str]


@app.post("/api/cases/{case_id}/secure/{request_id}")
def secure_submit(case_id: str, request_id: str, body: SecureForm, rt: Live):
    _active(_case(rt, case_id))
    try:
        return {"errors": documents.submit_secure_form(rt, case_id, request_id, body.values)}
    except WorkflowError as e:
        raise HTTPException(400, str(e)) from e


class Signature(BaseModel):
    data_uri: str


def _check_png(data_uri: str) -> None:
    """Reject anything but a real PNG now, not with a 500 when Sign places it."""
    from PIL import Image, UnidentifiedImageError

    if not data_uri.startswith(PNG_PREFIX):
        raise HTTPException(400, "signature must be a PNG data URI")
    try:
        with Image.open(BytesIO(base64.b64decode(data_uri[len(PNG_PREFIX) :], validate=True))) as img:
            if img.format != "PNG":
                raise ValueError(img.format)
            img.verify()
    except (binascii.Error, UnidentifiedImageError, ValueError, OSError, SyntaxError) as e:
        raise HTTPException(400, "signature is not a valid PNG image") from e


@app.post("/api/cases/{case_id}/signature")
def signature(case_id: str, body: Signature, rt: Live):
    _active(_case(rt, case_id))
    _check_png(body.data_uri)
    try:
        documents.save_signature(rt, case_id, body.data_uri)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    return {"saved": True}


class SignClick(BaseModel):
    consent_text: str
    document_id: str  # from the Sign card that was clicked
    version: int


@app.post("/api/cases/{case_id}/sign/{form}")
def sign(case_id: str, form: str, body: SignClick, request: Request, rt: Live):
    if form not in FORMS:
        raise HTTPException(404, f"no form {form!r}")
    _active(_case(rt, case_id))
    shown = (body.document_id, body.version)
    if not documents.sign_card_open(rt, case_id, form, shown):
        raise HTTPException(409, "This Sign button is no longer valid: the document changed after it was shown.")
    try:
        documents.sign(rt, case_id, form, body.consent_text, ip=request.client.host if request.client else "",
                       user_agent=request.headers.get("user-agent", ""), shown=shown)  # fmt: skip
    except (WorkflowError, ValueError) as e:
        raise HTTPException(400, str(e)) from e
    return {"signed": form}


# ------------------------------------------------------------------------------ staff


@app.post("/api/cases/{case_id}/countersign")
def countersign(case_id: str, rt: Live):
    """The attorney countersigns both documents in one action."""
    if _case(rt, case_id).side_state != "waiting_on_attorney":
        raise HTTPException(409, "Nothing is waiting for the attorney's countersignature.")
    try:
        documents.countersign(rt, case_id, by=STAFF)
    except (WorkflowError, ValueError) as e:
        raise HTTPException(409, str(e)) from e
    return {"countersigned": list(FORMS)}


class ReturnNote(BaseModel):
    note: str


@app.post("/api/cases/{case_id}/approve")
def approve_filings(case_id: str, rt: Live):
    """The attorney approves claims investigation's drafts as they stand."""
    if _case(rt, case_id).owner != "investigation":
        raise HTTPException(409, "Claims investigation isn't working this case now (a person may have it).")
    try:
        inv_agent.approve(rt, case_id, by=STAFF)
    except ValueError as e:
        raise HTTPException(409, str(e)) from e
    return {"approved": True}


@app.post("/api/cases/{case_id}/return")
def return_filings(case_id: str, body: ReturnNote, rt: Live):
    """The attorney sends the drafts back with a note."""
    if scripted():  # the recorded run approved its drafts: a return has no recorded answer
        raise HTTPException(409, "The scripted demo replays an approval: press Approve.")
    if _case(rt, case_id).owner != "investigation":
        raise HTTPException(409, "Claims investigation isn't working this case now (a person may have it).")
    if not body.note.strip():
        raise HTTPException(400, "say what to change")
    try:
        inv_agent.return_drafts(rt, case_id, by=STAFF, note=body.note.strip())
    except ValueError as e:
        raise HTTPException(409, str(e)) from e
    return {"returned": True}


@app.get("/api/cases/{case_id}/documents/{form}.pdf")
def pdf(case_id: str, form: str, rt: Live):
    """The form's latest version: the draft, the veteran-signed PDF, or the countersigned one."""
    _case(rt, case_id)
    doc = documents.service(rt, case_id).live(form) if form in FORMS else None
    if doc is None:
        raise HTTPException(404, f"no {form} yet")
    data = documents.service(rt, case_id).document_pdf(doc.id)
    return Response(data, media_type="application/pdf", headers={
        "Cache-Control": "no-store", "Content-Disposition": f'inline; filename="{form}-v{doc.version}.pdf"'})  # fmt: skip


# ------------------------------------------------------------------------------ the case panel


@app.get("/api/cases/{case_id}")
def panel(case_id: str, rt: Live):
    """Everything the case panel and the staff panel show."""
    case = _case(rt, case_id)
    svc = documents.service(rt, case_id)
    events = rt.store.events(case_id, exclude=("message",))
    docs = {}
    for form in FORMS:
        doc, state = svc.live(form), case.documents.get(form)
        if doc:
            docs[form] = {"status": doc.status, "version": doc.version, "terms": doc.terms,
                          "signed_at": state.signed_at if state else None,
                          "countersigned_at": state.countersigned_at if state else None,
                          "countersigned_by": state.countersigned_by if state else None}  # fmt: skip
    costs = rt.harness.traces.cost_by_agent(case_id)
    return {
        "case_id": case_id, "persona_id": case.persona_id,
        "stage": case.stage, "stage_name": STAGE_NAMES[case.stage],
        "side_state": case.side_state, "side_reason": case.side_reason,
        "owner": case.owner, "goal": case.goal, "running": sorted(rt.running(case_id)),
        "decisions": [e.model_dump() for e in events if e.type in DECISION_EVENTS
                      and (e.actor == "orchestrator" or e.data.get("actor") == "orchestrator")],
        "events": [e.model_dump() for e in events],
        "tasks": [t.model_dump() for t in case.tasks],
        "flags": [f.model_dump() for f in case.flags],
        "answers": {k: {"value": a.value, "unknown": a.unknown, "source": a.source} for k, a in case.answers.items()},
        "conflicts": [c.model_dump() for c in case.conflicts],
        "documents": docs,
        "filings": {k: f.model_dump() for k, f in case.filings.items()},
        "prep": {"pulled": case.prep.pulled, "pages_read": len(case.prep.pages_read), "facts": len(case.prep.facts),
                 "verified": case.prep.verified, "uncertain": case.prep.uncertain,
                 "prefill_done": case.prep.prefill_done, "done": case.prep.done},
        "face_note": case.prep.face_note.splitlines() if case.prep.face_note else [],
        "cost": {"by_agent": costs, "total": round(sum(costs.values()), 6)},
        "can_countersign": case.side_state == "waiting_on_attorney" and case.owner == "intake",
        "investigation": _investigation(case, events),
        "can_approve": case.investigation.approval == "pending" and case.owner == "investigation",
    }  # fmt: skip


def _investigation(case: CaseFile, events) -> dict:
    inv = case.investigation
    asked = [e for e in events if e.type == "approval_requested"]
    return {"request_summary": asked[-1].data.get("summary") if asked else None,
            "backing": inv_agent.backing_lines(case), "available": bool(case.investigation_case), "pages_read": len(inv.pages_read),
            "findings": [{k: f[k] for k in ("id", "condition", "proposal", "secondary_to", "pages", "reason")}
                         for f in inv.findings],
            "confirmations": [{k: c.get(k) for k in ("id", "item", "wants", "address", "source")} for c in inv.confirmations],
            "drafts": inv_agent.drafts_summary(inv.drafts).splitlines() if inv.drafts else [],
            "approval": inv.approval, "approval_note": inv.approval_note, "filed": inv.filed}  # fmt: skip
