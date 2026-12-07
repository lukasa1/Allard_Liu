"""VA claims agent: an orchestrator over one case, with intake, claims-prep, claims-investigation
and support sub-agents.

agent/runtime.py       the runtime protocol: routing, queued turns, the outbox
agent/harness.py       the shared ReAct turn every agent runs on
agent/orchestrator.py  the orchestrator agent: handoffs, flags, guarded stage moves
agent/stages.py        the stage table, derived from the case file (agent/casefile.py)
agent/store.py         SQLite: cases, the append-only event log, the outbox
agent/traces.py        one JSON line per model call and per tool call
agent/intake/          the intake sub-agent: agent.py (its AgentSpec), checklist.py, documents.py,
                       plus the question bank, parsing and the firm's rules
agent/claims_prep/     the claims-prep sub-agent: the C-file -> cited facts -> prefill -> face note
agent/investigation/   the claims-investigation sub-agent: reads the scanned C-file, asks the veteran,
                       files the 526EZ and decision reviews with VA (a sandbox in the eval)
agent/support/         the customer-support sub-agent (read-only; flags to the orchestrator)
agent/kb.py            kb_search, the knowledge-base tool shared by intake and support
agent/qa.py            kb_search's engine (web search limited to official sites)
agent/ingest.py        the code checks on every message: redaction, crisis, a person, withdraw
agent/cfile/           the simulated VBMS (synthetic C-files) and the face-note template
agent/skills/          each agent's SKILL.md files (read_skill)
agent/crisis.py        the crisis and hand-to-a-person tools the chat agents share
agent/clock.py         the clock: live, or pinned with seeded IDs for evals
agent/config.py        the model, prices and limits, from the environment
agent/scripted/        a scripted model and veteran: tests, the free --scripted runs, the demo
"""
