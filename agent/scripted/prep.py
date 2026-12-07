"""The tool calls a correct reading of a persona's synthetic C-file makes, built from its ground
truth: claims prep's script in the tests and in the scripted demo."""

from __future__ import annotations

from agent import clock
from agent.cfile import vbms
from agent.cfile.facts import truth_facts
from agent.claims_prep.prefill import QUESTIONS
from agent.claims_prep.verify import _field_is, _norm, _period_gaps, _rated, repair, states_combined
from agent.personas import get_persona
from agent.scripted.lm import call
from poa_skill.service import load_representative


def firm() -> str:
    rep = load_representative()
    return f"{rep['first_name']} {rep['last_name']}, {rep['firm_name']}"


def the_cfile(persona: str) -> vbms.CFile:
    """The C-file claims prep will pull: the firm's own 21-22a is filed today. An end-to-end
    persona's is its investigation case's scanned C-file."""
    p = get_persona(persona)
    own = (firm(), clock.today().isoformat())
    return vbms.from_case(p.investigation_case, own) if p.investigation_case else vbms.pull(persona, own)


def _page_with(doc: vbms.Document, word: str) -> int:
    return next((n for n in doc.page_numbers if word in doc.page(n).lower()), doc.page_numbers[-1])


def cite(doc: vbms.Document, last: bool = False) -> dict:
    return {"doc_id": doc.doc_id, "page": doc.page_numbers[-1] if last else doc.first_page}


def truth_batch(persona: str) -> list[dict]:
    """Every fact the face note needs, each citing the page it is on."""
    t, cf = truth_facts(get_persona(persona)), the_cfile(persona)
    of = {k: [d for d in cf.docs if d.type == k] for k in ("dd214", "dd215", "rating_decision", "notification_letter",
                                                            "claim_form", "poa_form")}  # fmt: skip
    dated = {(d.type, d.date): d for d in cf.docs}
    out: list[dict] = []
    for i, sp in enumerate(t.service_periods):
        # the DD-214 of this period: the one whose page shows it (a C-file may hold another person's)
        mine = [d for d in of["dd214"] if not _period_gaps(repair(_norm(d.page(d.first_page))), sp.branch,
                                                            sp.component, sp.start, None, corrected=True)]  # fmt: skip
        c = cite((mine or of["dd214"][i:] or of["dd214"])[0])
        dd = next(d for d in of["dd214"] if d.doc_id == c["doc_id"])
        if i == 0 and t.dob:
            out.append({"kind": "dob", "dob": t.dob, "cite": c})
        period = {"kind": "service_period", "branch": sp.branch, "component": sp.component, "start": sp.start,
                  "end": sp.end, "cite": c}  # fmt: skip
        dd214 = dd.page(c["page"])
        if sp.end and sp.end.replace("-", " ") not in dd214 and sp.end.replace("-", "") not in dd214:
            fixed = next((d for d in of["dd215"] if sp.end.replace("-", " ") in d.pages[0]), None)
            if fixed:  # the DD-214's separation date was corrected by a DD-215
                period["end_cite"] = cite(fixed)
        out += [period, {"kind": "discharge", "period_start": sp.start, "character": sp.discharge, "cite": c}]
        if t.mos:  # every DD-214 shows a specialty (synth reuses the last MOS)
            held = [m for m in t.mos if _field_is(repair(_norm(dd214)), "specialty", _norm(m))]  # the one this DD-214 shows
            out.append({"kind": "mos", "mos": (held or [t.mos[min(i, len(t.mos) - 1)]])[0], "cite": c})
    for d in t.decisions:
        rd = cite(dated[("rating_decision", d.decision_date)])
        out.append({"kind": "decision", "date": d.decision_date, "form": d.form, "filed": d.filed, "cite": rd,
                    "issues": [i.model_dump() for i in d.issues]})  # fmt: skip
        if d.notified:
            out.append({"kind": "notification_letter", "date": d.notified, "decision_date": d.decision_date,
                        "cite": cite(dated[("notification_letter", d.notified)])})  # fmt: skip
    if t.combined_rating is not None:
        # the newest decision stating the combined evaluation; its code sheet (or text) page
        stating = [d for d in of["rating_decision"] if states_combined(" ".join(d.pages))]
        doc = max(stating or of["rating_decision"], key=lambda d: d.date or "")
        newest = {"doc_id": doc.doc_id, "page": next((n for n in doc.page_numbers if states_combined(doc.page(n))),
                                                     doc.first_page)}  # fmt: skip
        out.append({"kind": "combined_rating", "pct": t.combined_rating, "cite": newest})
        for c in t.sc_conditions:  # each on the newest decision that shows its rating (a code sheet shows all)
            shows = [(d, n) for d in of["rating_decision"] for n in d.page_numbers
                     if _rated(repair(_norm(d.page(n))), c.name, c.rating_pct)]  # fmt: skip
            at = newest
            if shows and (doc, newest["page"]) not in shows:
                latest, page = max(shows, key=lambda dn: dn[0].date or "")
                at = {"doc_id": latest.doc_id, "page": page}
            out.append({"kind": "rated_condition", "condition": c.name, "pct": c.rating_pct, "cite": at})
    reps = [*t.prior_reps, None]  # the firm's own 21-22a comes last
    for rep, doc in zip(reps, of["poa_form"], strict=True):
        name, kind, signed = (
            (rep.name, rep.kind, rep.signed)
            if rep
            else (firm(), "attorney", clock.today().isoformat())
        )
        out.append(
            {
                "kind": "prior_representative",
                "name": name,
                "rep_type": kind,
                "signed": signed,
                "cite": cite(doc),
            }
        )
    for pf in t.pending_filings:
        out.append({"kind": "pending_filing", "form": pf.form, "filed": pf.filed, "conditions": pf.conditions,
                    "cite": cite(dated[("claim_form", pf.filed)])})  # fmt: skip
    return out


def reads(persona: str) -> list:
    return [call("read_pages", doc=d.doc_id) for d in the_cfile(persona).docs if d.type != "other"]


def prep_steps(persona: str) -> list:
    """pull -> read -> record -> render -> verify -> prefill (a turn that passes)."""
    return [call("pull_cfile"), *reads(persona), call("record_facts", facts=truth_batch(persona)),
            call("render"), call("verify"), call("prefill", questions=list(QUESTIONS))]  # fmt: skip
