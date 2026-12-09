"""Command line: `uv run intake <command>` (run `uv run intake <command> -h` for options).

serve      the web demo (http://localhost:8000; --scripted: no model, no key)
simulate   watch one synthetic veteran go through a whole case on the runtime (needs the key)
eval       the simulated-veteran evaluation across conditions; writes results/<name>/report.md (needs the key)
support-eval  the customer-support sub-agent on labeled messages (intake_eval/support_messages.yaml)
eval-investigation  claims investigation on the synthetic investigation cases; writes results/<name>/report.md
              (--scripted: the correct run replayed with no model, no key)
eval-e2e   each investigation case end to end, from the first message to the filings (--scripted: free)
eval-validity  each scorer on correct outputs restated and made wrong (no model, no key)
personas   list the synthetic veterans
"""

from __future__ import annotations

import argparse
import sys
import tempfile
from pathlib import Path

from agent import clock, config

CONDITION_HELP = (
    "ask_no_probes | ask | cfile, comma-separated, or 'all'. ask_no_probes = no verification "
    "probes, no C-file prefill; ask = probes, no prefill; cfile = probes + C-file prefill + confirmation"
)
NO_KEY = ("This needs OPENROUTER_API_KEY (in your shell or the repo's .env): the agents and the simulated "
          "veteran run on a model through OpenRouter (DSPY_MODEL; Claude Haiku 5.5 by default). There are "
          "no offline agents, except the --scripted replays.")  # fmt: skip


def _fresh_samples(trials: int = 1) -> None:
    """A paid eval samples the model anew: the response cache is off unless DSPY_CACHE=1 asks for
    a replay of an earlier run (more than one trial always samples anew, or trial 2 replays trial 1)."""
    if trials > 1 or config.os.environ.get("DSPY_CACHE") != "1":
        config.os.environ["DSPY_CACHE"] = "0"


def _conditions(text: str) -> list[str]:
    from intake_eval.runner import CONDITIONS

    if text == "all":
        return list(CONDITIONS)
    wanted = [c.strip() for c in text.split(",") if c.strip()]
    if bad := [c for c in wanted if c not in CONDITIONS]:
        raise SystemExit(f"unknown condition(s) {bad}; choose from {list(CONDITIONS)}")
    return wanted


def unpriced(simulator: bool = True) -> list[str]:
    """The configured model slugs with no price in config.PRICES: a call of theirs is costed only
    when OpenRouter reports its cost (`usage.cost`)."""
    from agent.qa import DEFAULT_QA_MODEL

    env = config.os.environ
    agent = env.get("DSPY_MODEL") or config.DEFAULT_DSPY_MODEL
    models = {agent, env.get("QA_MODEL", DEFAULT_QA_MODEL)} | ({env.get("DSPY_SIM_MODEL") or agent} if simulator else set())
    return sorted(m for m in models if m not in config.PRICES)


def check_prices(max_cost: float | None, simulator: bool = True) -> None:
    """--max-cost can't hold for a model it can't price: refuse. Without --max-cost, warn."""
    if not (bad := unpriced(simulator)):
        return
    if max_cost is not None:
        raise SystemExit(f"--max-cost can't be enforced: no price in agent/config.py PRICES for {bad}, so "
                         "their calls count only when OpenRouter reports their cost (usage.cost) and are left "
                         "out otherwise. Add their prices, or run without --max-cost.")  # fmt: skip
    print(f"WARNING: no price in agent/config.py PRICES for {bad}: the reported cost counts their calls only "
          "when OpenRouter reports their cost (usage.cost).", file=sys.stderr, flush=True)  # fmt: skip


def _live(trials: int = 1, max_cost: float | None = None):
    """(make_rt, make_sim) on the live model, or exit with NO_KEY; the response cache off (see
    `_fresh_samples`)."""
    if not config.os.environ.get("OPENROUTER_API_KEY"):
        raise SystemExit(NO_KEY)
    check_prices(max_cost)
    _fresh_samples(trials)
    from agent.runtime import make_runtime
    from intake_eval.simulator import DSPySimulator

    lm, sim_lm = config.make_lm(), config.make_lm(role="simulator")
    return (lambda data_dir: make_runtime(data_dir, lm)), (lambda persona: DSPySimulator(persona, sim_lm))


def cmd_serve(args: argparse.Namespace) -> None:
    import uvicorn

    if args.scripted:
        config.os.environ["DEMO_SCRIPTED"] = "1"
        mode = "scripted: no model, no key, no cost"
    else:
        key = "set" if config.os.environ.get("OPENROUTER_API_KEY") else "NOT set: the page will say so"
        mode = f"OPENROUTER_API_KEY {key}"
    print(f"Demo: http://{args.host}:{args.port}  ({mode})", flush=True)
    uvicorn.run("demo.app:app", host=args.host, port=args.port, reload=False)


def cmd_simulate(args: argparse.Namespace) -> None:
    from agent.personas import get_persona
    from intake_eval.evaluate import estimated_calls, render_transcript
    from intake_eval.runner import run_case
    from intake_eval.scoring import score_run

    persona, conditions = get_persona(args.persona), _conditions(args.condition)
    if len(conditions) != 1:
        raise SystemExit("simulate runs one condition: ask_no_probes, ask or cfile")
    condition = conditions[0]
    make_rt, make_sim = _live(max_cost=args.max_cost)
    print(f"{persona.id} ({condition}): {estimated_calls(1)}", flush=True)
    data_dir = Path(tempfile.mkdtemp(prefix="simulate-"))
    run = run_case(persona, condition, lambda: make_rt(data_dir), make_sim(persona), max_cost=args.max_cost)
    print(render_transcript(persona, run, score_run(persona, run)))
    print(f"Case data and traces: {data_dir}")


def cmd_eval(args: argparse.Namespace) -> None:
    from agent.personas import load_personas
    from intake_eval.evaluate import aggregate, estimated_calls, headline_line, run_eval

    personas, conditions = load_personas(args.personas), _conditions(args.conditions)
    make_rt, make_sim = _live(args.trials, args.max_cost)
    runs = len(personas) * len(conditions) * args.trials
    print(f"{len(personas)} persona(s) x {len(conditions)} condition(s) x {args.trials} trial(s): "
          f"{estimated_calls(runs)}" + (f"; stops past ${args.max_cost:.2f}" if args.max_cost else ""), flush=True)  # fmt: skip
    from intake_eval.judge import KbAnswerJudge

    judge = KbAnswerJudge(config.make_lm(role="simulator"))  # one call per run with a persona question
    out, scores = run_eval(personas, conditions, make_rt, make_sim, args.name, args.trials, args.max_cost, judge)
    print("\nHeadline (counts only with zero critical errors and field accuracy held):")
    for cond in conditions:
        if sub := [s for s in scores if s.condition == cond]:
            print("  " + headline_line(cond, aggregate(sub)))
    agg = aggregate(scores)
    print(f"Critical errors {agg['critical_errors']} · cost ${agg['cost_total']:.2f}\nReport: {out / 'report.md'}")
    if args.strict and agg["critical_errors"]:
        sys.exit(1)


def cmd_support_eval(args: argparse.Namespace) -> None:
    import json
    import re

    from intake_eval.evaluate import RESULTS_DIR
    from intake_eval.support_eval import (
        estimated_calls,
        load_messages,
        misses,
        run_support_eval,
        summarize,
        write_results,
    )

    if args.name and (not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", args.name) or ".." in args.name):
        raise SystemExit(f"--name must be a plain folder name (letters, digits, . _ -), not {args.name!r}")
    if not config.os.environ.get("OPENROUTER_API_KEY"):
        raise SystemExit(NO_KEY)
    check_prices(args.max_cost, simulator=False)
    _fresh_samples()
    messages = load_messages(core_only=args.core)
    print(estimated_calls(len(messages)) + (f"; stops past ${args.max_cost:.2f}" if args.max_cost else ""), flush=True)
    scores = run_support_eval(messages, max_cost=args.max_cost)
    out = RESULTS_DIR / (args.name or f"support-{clock.now():%Y%m%d-%H%M%S}")
    write_results(out, scores)
    print(json.dumps(summarize(scores), indent=2))
    print(f"Results: {out / 'summary.json'}")
    wrong = misses(scores)
    print("\nMisses:" if wrong else "\nNo misses.")
    for line in wrong:
        print(f"  {line}")
    if args.strict and wrong:
        sys.exit(1)


def cmd_investigation_eval(args: argparse.Namespace) -> None:
    from agent.investigation.cases import load_cases
    from intake_eval.e2e_eval import role
    from intake_eval.investigation_eval import run_eval
    from intake_eval.investigation_veteran import LLMVeteran, TopicVeteran

    cases = load_cases(args.cases)
    if not cases:
        raise SystemExit("no investigation cases (agent/data/investigation_cases/)")
    # a stop case ends in intake, and a Board case needs an appeal the system doesn't file: neither
    # reaches claims investigation (the end-to-end eval scores the stop cases)
    skipped = [ic.case_id for ic in cases if role(ic) != "file"]
    if skipped:
        print(f"not run (they never reach claims investigation): {', '.join(skipped)}")
        cases = [ic for ic in cases if role(ic) == "file"]
    if not cases:
        raise SystemExit("no filing cases selected")
    if args.scripted:  # the correct run, replayed: no model, no key, no cost
        from agent.runtime import make_runtime
        from agent.scripted.investigation import script
        from agent.scripted.kb import FaqKB
        from agent.scripted.lm import ScriptedLM

        lms: dict[str, ScriptedLM] = {}

        def make_rt(data_dir, cases=list(cases)):
            lm = ScriptedLM()
            script(lm, cases.pop(0))
            return make_runtime(data_dir, lm, kb=FaqKB())

        make_sim = TopicVeteran
        if args.trials != 1 or args.veteran != "topic":
            raise SystemExit("--scripted runs one trial with the topic veteran")
        del lms
    else:
        if not config.os.environ.get("OPENROUTER_API_KEY"):
            raise SystemExit(NO_KEY)
        check_prices(args.max_cost, simulator=args.veteran == "llm")
        _fresh_samples(args.trials)
        from agent.runtime import make_runtime

        lm = config.make_lm()

        def make_rt(data_dir):
            return make_runtime(data_dir, lm)

        if args.veteran == "llm":
            sim_lm = config.make_lm(role="simulator")
            make_sim = lambda case: LLMVeteran(case, sim_lm)  # noqa: E731
        else:
            make_sim = TopicVeteran
    print(f"{len(cases)} case(s) x {args.trials} trial(s), veteran: {args.veteran}"
          + (" (scripted: no model)" if args.scripted else "")
          + (f"; stops past ${args.max_cost:.2f}" if args.max_cost else ""), flush=True)  # fmt: skip
    out, scores = run_eval(cases, make_rt, make_sim, args.name, args.trials, args.max_cost, label=args.label or "")
    print(f"Report: {out / 'report.md'}")


def cmd_validity(args: argparse.Namespace) -> None:
    import json

    from agent.investigation.cases import load_cases
    from intake_eval.evaluate import RESULTS_DIR
    from intake_eval.validity import render, run_validity, summarize

    cases = load_cases(args.cases)
    if not cases:
        raise SystemExit("no investigation cases (agent/data/investigation_cases/)")
    summary = summarize(run_validity(cases, print))
    out = RESULTS_DIR / args.name
    out.mkdir(parents=True, exist_ok=True)
    (out / "summary.json").write_text(json.dumps(summary, indent=2, default=str))
    (out / "report.md").write_text(render(summary))
    for scorer, v in summary["scorers"].items():
        print(f"{scorer:<16} variants {v['variants_right']}/{v['variants']}  mistakes {v['mistakes_caught']}/{v['mistakes']}")
    print(f"Report: {out / 'report.md'}")
    if summary["wrong"]:
        raise SystemExit(f"{len(summary['wrong'])} probes scored wrong")


def cmd_e2e_eval(args: argparse.Namespace) -> None:
    from agent.investigation.cases import load_cases
    from intake_eval.e2e_eval import role, run_e2e

    cases = load_cases(args.cases)
    if not cases:
        raise SystemExit("no investigation cases (agent/data/investigation_cases/)")
    skipped = [ic.case_id for ic in cases if role(ic) == "out_of_scope"]
    if skipped:
        print(f"not run (the correct result needs a Board appeal, which the system doesn't file): {', '.join(skipped)}")
        cases = [ic for ic in cases if role(ic) != "out_of_scope"]
    if args.scripted:  # the correct run of each case, replayed: no model, no key, no cost
        from agent.investigation.personas import persona_id
        from agent.personas import get_persona
        from agent.runtime import make_runtime
        from agent.scripted.e2e import ScriptedVeteran, script
        from agent.scripted.kb import FaqKB
        from agent.scripted.lm import ScriptedLM

        if args.trials != 1:
            raise SystemExit("--scripted runs one trial")
        by_id = {ic.case_id: ic for ic in cases}
        current: dict = {}

        def make_rt(data_dir):
            ic = by_id[Path(data_dir).name]  # the run's folder is its case's id (one trial)
            persona, lm = get_persona(persona_id(ic.case_id)), ScriptedLM()
            replies = script(lm, persona, ic)  # inside the run's pinned clock: the case's own date
            rt = make_runtime(data_dir, lm, kb=FaqKB())
            current["vet"].attach(rt, lm, replies)
            return rt

        def make_sim(persona):
            from agent.investigation.cases import load_case

            current["vet"] = ScriptedVeteran(persona, load_case(persona.investigation_case))
            return current["vet"]
    else:
        make_rt, make_sim = _live(args.trials, args.max_cost)
    print(f"{len(cases)} case(s) x {args.trials} trial(s), end to end"
          + (" (scripted: no model)" if args.scripted else "")
          + (f"; stops past ${args.max_cost:.2f}" if args.max_cost else ""), flush=True)  # fmt: skip
    label = args.label or ("scripted (no model; costs are the scripted LM's placeholder tokens)" if args.scripted else "")
    out, scores = run_e2e(cases, make_rt, make_sim, args.name, args.trials, args.max_cost, label=label, not_run=skipped)
    print(f"Report: {out / 'report.md'}")


def cmd_personas(args: argparse.Namespace) -> None:
    from agent.personas import load_personas

    for p in load_personas():
        print(
            f"{p.id:<24} {p.display_name:<18} expected={p.expected_decision:<16} {p.summary[:90]}"
        )


def main(argv: list[str] | None = None) -> None:
    config.load_env()
    parser = argparse.ArgumentParser(
        prog="intake", description="VA claims agent: orchestrator, intake, claims prep, claims investigation, support (synthetic data only)."
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("serve", help="run the web demo")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8000)
    p.add_argument("--scripted", action="store_true",
                   help="replay one recorded eval case with no model (agent/scripted/demo.py): no key, no cost")
    p.set_defaults(func=cmd_serve)

    def max_cost_arg(p: argparse.ArgumentParser) -> None:
        p.add_argument("--max-cost", type=float, default=None,
                       help="stop when the traced cost (USD, every model call) passes this; checked between "
                            "steps, so one step may overshoot. Refused if a configured model has no price")  # fmt: skip

    p = sub.add_parser("simulate", help="watch one synthetic veteran go through a whole case (live model)")
    p.add_argument("--persona", default="baseline_clean")
    p.add_argument("--condition", default="cfile", help="ask_no_probes | ask | cfile")
    max_cost_arg(p)
    p.set_defaults(func=cmd_simulate)

    p = sub.add_parser("eval", help="run the evaluation and write a report (live model)")
    p.add_argument("--personas", default="all", help="comma-separated persona ids, or 'all'")
    p.add_argument("--conditions", default="all", help=CONDITION_HELP)
    p.add_argument("--trials", type=int, default=1, help="trials per persona (pass^k)")
    p.add_argument("--name", default=None, help="results folder name (default: a timestamp)")
    p.add_argument("--strict", action="store_true", help="exit 1 if any critical error")
    max_cost_arg(p)
    p.set_defaults(func=cmd_eval)

    p = sub.add_parser("support-eval", help="score the customer-support sub-agent (live model)")
    p.add_argument("--name", default=None, help="results folder name (default: support-<timestamp>)")
    p.add_argument("--core", action="store_true", help="only the 48-message core set (28 questions, 10 status checks, 5 complaints, 5 changes)")
    p.add_argument("--strict", action="store_true", help="exit 1 if any message is mishandled")
    max_cost_arg(p)
    p.set_defaults(func=cmd_support_eval)

    p = sub.add_parser("eval-investigation", help="score claims investigation on the investigation cases (live model)")
    p.add_argument("--cases", default="all", help="comma-separated case ids (agent/data/investigation_cases), or 'all'")
    p.add_argument("--trials", type=int, default=1, help="trials per case (pass^k)")
    p.add_argument("--veteran", choices=("topic", "llm"), default="topic",
                   help="topic: the scripted answers by topic (no model); llm: the same answers played by the simulator model")
    p.add_argument("--name", default=None, help="results folder name (default: a timestamp)")
    p.add_argument("--label", default=None, help="a label stored in summary.json (e.g. the model, for the figures)")
    p.add_argument("--scripted", action="store_true", help="replay the correct run with no model: no key, no cost")
    max_cost_arg(p)
    p.set_defaults(func=cmd_investigation_eval)

    p = sub.add_parser("eval-e2e", help="run each investigation case's veteran through the whole system, first message to filing (live model)")
    p.add_argument("--cases", default="all", help="comma-separated case ids (agent/data/investigation_cases), or 'all'")
    p.add_argument("--trials", type=int, default=1, help="trials per case")
    p.add_argument("--name", default=None, help="results folder name (default: a timestamp)")
    p.add_argument("--label", default=None, help="a label stored in summary.json (e.g. the model, for the figures)")
    p.add_argument("--scripted", action="store_true", help="replay a correct run with no model: no key, no cost")
    max_cost_arg(p)
    p.set_defaults(func=cmd_e2e_eval)

    p = sub.add_parser("eval-validity", help="check each scorer on correct outputs restated and made wrong (no model, no cost)")
    p.add_argument("--cases", default="all", help="comma-separated case ids (agent/data/investigation_cases), or 'all'")
    p.add_argument("--name", default="validity", help="results folder name")
    p.set_defaults(func=cmd_validity)

    p = sub.add_parser("personas", help="list the synthetic veterans")
    p.set_defaults(func=cmd_personas)

    args = parser.parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()
