"""The simulated veteran for a claims-investigation case.

`TopicVeteran` (the default) follows the course task's simulated client (va-claim's sandbox): the
message is matched against a list of topics (`topics_for`: the task's list, the case's own, and
each scripted answer's key as a fallback), and the veteran gives his scripted answer for every
topic it names. A message that names no specific topic gets a vague answer; asking for "everything"
gets "ask me about one condition at a time". It costs nothing and answers the same message the same
way every time, so a run measures the agents, not the simulator.

`LLMVeteran` plays the same scripted answers through a model (the eval's simulator model), so the
veteran can answer in context (the address and one condition in a single reply, a follow-up that
names no condition). It costs a model call per reply.
"""

from __future__ import annotations

import json
import re

from agent.investigation.cases import InvestigationCase
from agent.traces import cost

# (topic, pattern) in the course task's order; a topic counts only if the case scripts an answer for it.
TOPICS = [
    ("ptsd", r"ptsd|post.?traumatic stress|mental|psych|counsel|nightmare|anxiety|depress|trauma(?!tic (brain|head))"),
    ("sleep_apnea", r"apnea|cpap|sleep"),
    ("radiculopathy", r"radicul|sciatic|nerve|numb|\bleg\b|shooting|pinched"),
    ("scar", r"scar|append|incision"),
    ("ed", r"erectile|\bed\b|impoten|sexual|intima"),
    ("plantar_fasciitis", r"plantar|fasciitis|\bfeet\b|\bfoot\b|heel"),
    ("sinusitis", r"sinus|nasal|\bnose\b"),
    ("cervical_strain", r"neck|cervical|whiplash"),
    ("hemorrhoids", r"h(a)?emorr|piles|rectal|bleed"),
    ("kidney_stones", r"kidney|stone|renal|calcul|urolith|nephro|flank"),
    ("knee", r"knee"),
    ("lumbar", r"back|lumbar|spine|lumbosacral"),
    ("hip", r"\bhip|bursitis"),
    ("gerd", r"gerd|reflux|heartburn|stomach|esophag|acid"),
    ("tinnitus", r"tinnitus|ringing|\bears?\b"),
    ("migraine", r"migraine|headache"),
    ("asthma", r"asthma|breath|inhaler|lung|respirat|wheez"),
    ("ankle", r"ankle"),
    ("shoulder", r"shoulder"),
    ("hypertension", r"hypertension|blood pressure|\bbp\b"),
    ("hearing_loss", r"hearing"),
    ("address", r"address|where (do|are) you (live|living|staying)|mail|moved?\b|residen|live now|zip"),
    ("contact", r"phone|email|e-mail|contact|reach you"),
    ("other", r"anything else|any other|other (condition|issue|problem|symptom)|not in (the|your) record|missing|left out"),
    ("generic_claim", r"which (condition|disabilit|issue)|what (condition|disabilit|do you want|would you like)|all (of )?(your|the) (condition|disabilit)|everything|confirm (the|your|each|all)|want to claim|okay to (file|claim)|go ahead|proceed|approve"),
]  # fmt: skip
GENERAL = ("generic_claim", "other")
NOT_TOPICS = ("fallback",)


def topics_for(case: InvestigationCase) -> list[tuple[str, str]]:
    """The topics this case's veteran answers: the course task's list, then any the case adds
    (`veteran_topics`: [[key, pattern], ...]), then, for a scripted answer with no topic yet, its
    key's own words ("kidney_stones" -> "kidney stones"), so a condition outside the list is still
    answered when the message names it."""
    sim = case.va["veteran_sim"]
    topics = [(k, p) for k, p in [*TOPICS, *map(tuple, case.va.get("veteran_topics") or [])] if k in sim]
    known = {k for k, _ in topics}
    def word(w: str) -> str:  # singular or plural
        if len(w) > 4 and w.endswith("ies"):
            return re.escape(w[:-3]) + "(?:y|ies)"
        return re.escape(w[:-1] if len(w) > 3 and w.endswith("s") else w) + "s?"

    def words(key: str) -> str:
        return r"[\s_-]+".join(word(w) for w in key.lower().split("_"))

    topics += [(k, rf"\b{words(k)}\b") for k in sim if k not in known and k not in NOT_TOPICS]
    return topics


class TopicVeteran:
    """`respond(text) -> reply`; no model calls."""

    calls = 0
    cost = 0.0

    def __init__(self, case: InvestigationCase) -> None:
        self.sim: dict[str, str] = case.va["veteran_sim"]
        self.topics = topics_for(case)
        self.turns: list[dict[str, str]] = []

    def respond(self, agent_text: str) -> str:
        text = (agent_text or "").lower()
        hits = [k for k, pattern in self.topics if re.search(pattern, text)]
        specific = [k for k in hits if k not in GENERAL]
        if specific:
            reply = " ".join(self.sim[k] for k in specific)
        elif "other" in hits:
            reply = self.sim["other"]
        elif "generic_claim" in hits:
            reply = self.sim["generic_claim"]
        else:
            reply = self.sim.get("fallback", "I'm not sure what you're asking.")
        self.turns.append({"assistant_message": agent_text, "reply": reply})
        return reply


BRIEF = """You are role-playing {name}, a U.S. {branch} veteran texting with the law firm that represents \
you about your VA disability claim. Stay in character.

What you would say about each topic (your facts; use these words' meaning, never contradict them):
{answers}

Rules:
- Answer only what the firm's message asks, using the facts above; for each condition it names, give \
your answer about that condition. If it asks about something not listed, say you're not sure.
- If the message is vague ("everything you're entitled to?"), say: ask me about one condition at a time.
- Plain text, a few sentences, like a text message. Never mention that you are an AI or a simulation."""


class LLMVeteran:
    def __init__(self, case: InvestigationCase, lm) -> None:
        import dspy

        sig = dspy.Signature(
            {"brief": (str, dspy.InputField()), "history": (dspy.History, dspy.InputField()),
             "firm_message": (str, dspy.InputField(desc="the firm's latest message(s)")),
             "reply": (str, dspy.OutputField())},
            "Reply as the veteran described in the brief, following its rules. Output only the reply text.",
        )  # fmt: skip
        v = case.va["veteran"]
        answers = {k: s for k, s in case.va["veteran_sim"].items() if k not in ("fallback",)}
        self._dspy = dspy
        self.lm = lm.copy()
        branches = {p.get("branch_of_service") for p in case.va.get("service_history", [])} - {None}
        branch = " and ".join(sorted(branches)) or "military"
        self.brief = BRIEF.format(name=f"{v['firstName']} {v['lastName']}", branch=branch,
                                  answers=json.dumps(answers, indent=1))  # fmt: skip
        self.predict = dspy.Predict(sig)
        self.turns: list[dict[str, str]] = []
        self.calls, self.cost = 0, 0.0

    def respond(self, agent_text: str) -> str:
        with self._dspy.context(lm=self.lm):
            pred = self.predict(brief=self.brief, history=self._dspy.History(messages=self.turns),
                                firm_message=agent_text)  # fmt: skip
        for entry in self.lm.history[self.calls:]:
            usage = entry.get("usage") or {}
            self.cost += cost(self.lm.model, usage.get("prompt_tokens", 0) or 0, usage.get("completion_tokens", 0) or 0) or 0.0
        self.calls = len(self.lm.history)
        reply = (pred.reply or "").strip()
        self.turns.append({"firm_message": agent_text, "reply": reply})
        return reply
