"""The scripted demo (`uv run intake serve --scripted`): one whole case played with no model.

The real runtime, tools, guards, stage table, documents, claims prep's verify, claims
investigation's drafts and filings, and the case panel run as usual; only the model is replaced by
agent/scripted/lm.py, which answers every model call with the text the model gave in one real
end-to-end eval run (agent/scripted/demo_story.json, recorded by agent/scripted/record.py). The
case runs on the clock and IDs the eval pinned for that run, so its dates and confirmation codes
are the run's too. The knowledge base is the offline FAQ (agent/scripted/kb.py): the agents'
replies are the run's, which quote the live web search's answer.

The presenter follows the story: the input box holds the veteran's next line from the run (Enter
sends it; nothing else can be sent), and the cards (secure form, signature, Sign), the
attorney's Countersign and the approval of claims investigation's drafts are used as they appear.

The story: Monique Baptiste (persona e2e-rater_wrong_rating; investigation case rater_wrong_rating),
DeepSeek V4.1 Flash, trial 2 of the end-to-end eval's three (10/10 checks). Intake screens her and
files the 21-22a and the intent to file; claims prep reads her synthetic scanned C-file and writes
the face note; claims investigation confirms her address and each item with her, drafts a 21-526EZ
(GERD, secondary to her migraines) and a 20-0996 higher-level review of her knee rating, and files
them once the attorney approves.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime
from functools import cache
from pathlib import Path

from agent import clock
from agent.scripted.lm import Raw, ScriptedLM

STORY = Path(__file__).with_name("demo_story.json")
OFF_SCRIPT = "(Scripted demo: this step isn't in the recorded run, so no agent answers it. Start case plays the story again.)"
NOT_NEXT = "Scripted demo: send the line in the box (the veteran's next line in the recorded run)."


@dataclass
class Story:
    persona: str
    investigation_case: str
    seed: str  # the seed the eval pinned the run with (intake_eval/e2e_eval.py: persona|condition|trial)
    start: datetime  # the run's pinned clock: the case's date
    veteran: list[str]  # the veteran's lines, in order
    turns: list[tuple[str, list[str]]] = field(default_factory=list)  # (agent, raw model outputs), in order
    # An agent's reply -> the veteran's line that answers it. The input box holds the line for
    # the reply last shown, so a chat that left the script (a canned reply) gets none rather than
    # a wrong one.
    answers: dict[str, str] = field(default_factory=dict)
    chat: list[dict[str, str]] = field(default_factory=list)  # the run's chat: {from, text}

    def suggestion(self, last_reply: str | None) -> str:
        return self.answers.get(last_reply or "", "")

    def load(self, lm: ScriptedLM) -> None:
        """Script the LM and pin the clock: call right before the case opens."""
        lm.reset()
        for agent, outputs in self.turns:
            lm.turn(agent, *(Raw(text) for text in outputs))
        clock.pin(self.seed, self.start, again=True)


@cache
def story() -> Story:
    data = json.loads(STORY.read_text())
    answers: dict[str, str] = {}
    last = None
    for m in data["chat"]:
        if m["from"] == "veteran":
            answers.setdefault(last or "", m["text"])
        else:
            last = m["text"]
    veteran = [m["text"] for m in data["chat"] if m["from"] == "veteran"]
    turns = [(t["agent"], t["outputs"]) for t in data["turns"]]
    return Story(data["persona"], data["investigation_case"], data["seed"], datetime.fromisoformat(data["start"]),
                 veteran, turns, answers, data["chat"])  # fmt: skip
