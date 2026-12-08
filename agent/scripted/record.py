"""Record a scripted-demo story from one end-to-end eval run: every model output, word for word.

    uv run python -m agent.scripted.record <run dir> <persona> <trial> "<source>" \
        > agent/scripted/demo_story.json

The arguments: the run directory (`intake eval-e2e` writes one per case and trial, under
results/<name>/runs/), the persona, the trial number the run itself was given (it is part of the
seed the run's clock and IDs were pinned with: `intake eval-e2e --trials 2` numbers its runs 1
and 2, even if a report later merges them with other runs), and a line naming the run for readers.
A run directory holds the case's traces (traces.jsonl: one `lm` line
per model call, with the case, agent and turn) and its events (cases.sqlite). The story keeps,
per agent and in order, the raw text of each model call of each turn (retries and the adapter's
fallback calls included), so the scripted LM (agent/scripted/lm.py) answers the real harness,
parsers and tools exactly as the model did; the chat as it happened, so the demo can suggest the
veteran's next line and a test can check that a replay says the same thing; and the filings with
their confirmation codes, which a replay must match.

The traces hide ID numbers and typed dates of birth (agent/traces.py), in tool arguments too: a
VA record's ID that claims investigation cites, say. A hidden value inside a call's arguments is
put back from the run's own case file and events, which keep what the tools received: the value
in the matching record (the one sharing the most fields with the argument's object) that the
traces would hide the same way. A value it can't pin down to one stops the recording, as do
arguments written in a form JSON encoding doesn't reproduce (the replacement is made in the raw
text). Hidden values in the model's prose (its thoughts) stay hidden: no tool reads them.
"""

from __future__ import annotations

import json
import re
import sqlite3
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from agent.ingest import HIDDEN

ARGS = "[[ ## next_tool_args ## ]]"  # the arguments field, in the default (chat) output format
ARGS_KEY = re.compile(r'"next_tool_args"\s*:\s*')  # in the JSON output format (the adapter's fallback)


def _text(output: Any) -> str:
    """A model call's output as the adapter saw it: DSPy logs a string, or a dict with `text`."""
    first = output[0] if isinstance(output, list) else output
    return first["text"] if isinstance(first, dict) else first


def _dicts(value: Any) -> Iterator[dict]:
    if isinstance(value, dict):
        yield value
        for v in value.values():
            yield from _dicts(v)
    elif isinstance(value, list):
        for v in value:
            yield from _dicts(v)


def _strings(value: Any) -> Iterator[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict | list):
        for v in value.values() if isinstance(value, dict) else value:
            yield from _strings(v)


def _fields(d: dict) -> set:
    return {(k, v) for k, v in d.items() if isinstance(v, str | int | float | bool) and not (isinstance(v, str) and HIDDEN in v)}


def _restored(hidden: str, obj: dict, records: list[dict], everything: list[str]) -> str:
    """`hidden` (a string in `obj`, an object in a call's arguments) with its values put back."""
    from agent.traces import scrub

    pattern = re.compile(re.escape(hidden).replace(re.escape(HIDDEN), "(.+?)"), re.DOTALL)
    best = max((len(_fields(obj) & _fields(r)) for r in records), default=0)
    scopes = [[x for r in records if best and len(_fields(obj) & _fields(r)) == best for x in _strings(r)], everything]
    for scope in scopes:
        found = {x for x in scope if pattern.fullmatch(x) and scrub(x) == hidden}
        if len(found) == 1:
            return found.pop()
    raise ValueError(f"can't put back the hidden value(s) in {hidden[:200]!r}: {len(found)} candidates")


def _unhide(text: str, records: list[dict], everything: list[str]) -> str:
    """A model output with the hidden values in its call's arguments put back (see the docstring)."""
    if HIDDEN not in text:
        return text
    if (at := text.find(ARGS)) >= 0:
        start = at + len(ARGS)
        start += len(text[start:]) - len(text[start:].lstrip())
    elif m := ARGS_KEY.search(text):
        start = m.end()
    else:  # no call in this output: the hidden values are prose
        return text
    args, end = json.JSONDecoder().raw_decode(text, start)
    if HIDDEN not in json.dumps(args, ensure_ascii=False):
        return text
    body, cursor = text[start:end], 0

    def walk(value: Any, obj: dict) -> None:
        nonlocal body, cursor
        if isinstance(value, dict):
            for v in value.values():
                walk(v, value)
        elif isinstance(value, list):
            for v in value:
                walk(v, obj)
        elif isinstance(value, str) and HIDDEN in value:
            new = _restored(value, obj, records, everything)
            for old_s, new_s in ((json.dumps(value, ensure_ascii=a)[1:-1], json.dumps(new, ensure_ascii=a)[1:-1]) for a in (False, True)):
                i = body.find(old_s, cursor)
                if i >= 0:
                    body, cursor = body[:i] + new_s + body[i + len(old_s):], i + len(new_s)
                    return
            raise ValueError(f"can't find {value[:120]!r} in the output's arguments")

    walk(args, args if isinstance(args, dict) else {})
    out = text[:start] + body + text[end:]
    if HIDDEN in json.dumps(json.JSONDecoder().raw_decode(out, start)[0], ensure_ascii=False):
        raise ValueError("a hidden value is left in a call's arguments")
    return out


def story_from_run(run_dir: Path, persona: str, trial: int, source: str) -> dict[str, Any]:
    traces = [json.loads(line) for line in (run_dir / "traces.jsonl").read_text().splitlines() if line.strip()]
    case_ids = {t["case_id"] for t in traces if t.get("case_id")}
    if len(case_ids) != 1:
        raise ValueError(f"{run_dir}: expected one case, found {sorted(case_ids)}")
    turns: list[dict[str, Any]] = []
    for t in traces:
        if t["kind"] != "lm" or t.get("tool"):  # a tool's own model call (the live KB's web search):
            continue  # the scripted demo's KB (agent/scripted/kb.py) answers with no model
        if t.get("error"):  # a call that raised has no output to replay
            raise ValueError(f"{run_dir}: {t['agent']} turn {t['turn']}: a model call failed ({t['error']})")
        if not turns or (turns[-1]["agent"], turns[-1]["turn"]) != (t["agent"], t["turn"]):
            turns.append({"agent": t["agent"], "turn": t["turn"], "outputs": []})
        turns[-1]["outputs"].append(_text(t["output"]))
    agents = {a: [x["turn"] for x in turns if x["agent"] == a] for a in {x["agent"] for x in turns}}
    for agent, numbers in agents.items():  # one block per turn: interleaving would split a turn
        if len(numbers) != len(set(numbers)):
            raise ValueError(f"{agent}: a turn's model calls are interleaved with another turn's")
    db = sqlite3.connect(run_dir / "cases.sqlite")
    try:
        events = [(t, json.loads(d)) for t, d in db.execute("select type, data from events order by seq")]
        cases = [json.loads(r[0]) for r in db.execute("select data from cases")]
    finally:
        db.close()
    chat = [{"from": d["from"], "text": d["text"]} for t, d in events if t == "message"]
    kept = cases + [d for _, d in events]  # what the tools received, unhidden
    records, everything = [d for k in kept for d in _dicts(k)], [x for k in kept for x in _strings(k)]
    for x in turns:
        x["outputs"] = [_unhide(o, records, everything) for o in x["outputs"]]
    from agent.investigation.cases import load_case
    from agent.personas import get_persona
    from intake_eval.e2e_eval import CONDITION, case_start

    ic = get_persona(persona).investigation_case
    if not ic:
        raise ValueError(f"{persona}: not an end-to-end persona (no investigation case)")
    return {
        "persona": persona,
        "investigation_case": ic,
        "source": source,
        "seed": f"{persona}|{CONDITION}|{trial}",  # as intake_eval/e2e_eval.py pins each trial
        "start": case_start(load_case(ic)).isoformat(),
        "turns": [{"agent": x["agent"], "outputs": x["outputs"]} for x in turns],
        "chat": chat,
        # what the run filed, as the eval's store kept it: a replay files the same, with the same codes
        "filings": {form: f.get("confirmation") for form, f in cases[0].get("filings", {}).items()},
    }


def main(argv: list[str]) -> None:
    run_dir, persona, trial, source = Path(argv[0]), argv[1], int(argv[2]), argv[3]
    json.dump(story_from_run(run_dir, persona, trial, source), sys.stdout, indent=1)
    sys.stdout.write("\n")


if __name__ == "__main__":
    main(sys.argv[1:])
