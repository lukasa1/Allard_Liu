# VA claims agent

A CS329Z project. A multi-agent system helps a law firm take on a veteran's VA disability claim,
from the first chat message to the filed claim. An orchestrator hands each case to four
sub-agents: **intake** (screening, power of attorney, intent to file), **claims prep** (reads the
scanned VA claims file, the "C-file", and writes a cited one-page summary), **claims
investigation** (decides what to claim and which review lane fits each earlier denial, then files
once an attorney approves) and **customer support**. VA, the attorney and filing are simulated.

**All data is synthetic.** Every veteran, C-file and number in this repo is made up.

- Design: [docs/DESIGN.md](docs/DESIGN.md)
- Eval details and full reproduction: [docs/EVAL.md](docs/EVAL.md)
- Results behind the paper: [results/README.md](results/README.md)

## Install

You need Python 3.12+ and [uv](https://docs.astral.sh/uv/getting-started/installation/).

```bash
git clone https://github.com/lukasa1/Allard_Liu.git
cd Allard_Liu
uv sync                 # installs everything from uv.lock
uv run pytest -q        # optional: about 920 tests (39 skip by design), 4 minutes, no key, no network
```

## Quick start

| | A. Free scripted replay | B. Live run |
|---|---|---|
| Needs | nothing | an OpenRouter key |
| Cost | $0 | about $0.06 a whole case on DeepSeek V4.1 Flash, about $0.44 on the default Claude Haiku 5.5 |
| Command | `uv run intake serve --scripted` | `uv run intake serve` |

Both open a web demo at http://localhost:8000. The left half is what the veteran sees (you play
the veteran). The right half is the firm's side, with tabs for the attorney, the case, the
answers, the face note and the event log.

### A. Free scripted replay (no key)

```bash
uv run intake serve --scripted
```

The agents replay one recorded eval run word for word (DeepSeek V4.1 Flash on case
`rater_wrong_rating`, trial 2 of 3). The tools, guards, documents, verifier and filings are the
real code.

1. Open http://localhost:8000 and press **Start case**.
2. The chat box already holds the veteran's next line. Press **Enter** to send it, every time.
3. Use each card as it appears. On the secure form press **Submit securely**. On the signature
   card, draw or press **Type**, then **Save signature**. Then press **Sign** on each document's
   Sign card (the 21-22a, then the fee agreement).
4. When the **Attorney** tab says *waiting for you*, press **Countersign both documents**.
5. Claims prep writes the face note (the **Face note** tab cites a C-file page for each line).
   Keep pressing Enter.
6. When the Attorney tab says *waiting for you* again, press **Approve and let it file**.
7. The case ends at stage 6 with a 21-526EZ and a higher-level review (20-0996) filed.

### B. Live run (paid, needs an OpenRouter key)

1. Create a key at https://openrouter.ai/keys and add a few dollars of credit.
2. Put it in `.env` (gitignored):

   ```bash
   cp .env.example .env
   # edit .env:  OPENROUTER_API_KEY=sk-or-...
   ```

3. Start the demo. The cheapest option is the paper's main model:

   ```bash
   DSPY_MODEL=openrouter/deepseek/deepseek-v4.1-flash-1017 uv run intake serve
   ```

   Without `DSPY_MODEL`, the agents run on Claude Haiku 5.5.

Now you can type anything: ask a question mid-intake, give a wrong answer and correct it, or
reject a document preview. The default veteran runs intake and claims prep only (about $0.20 on
Haiku 5.5). To run a whole case through filing, pick one of the 20 filing cases under **whole
case** in the veteran list. A live reply takes a few seconds to half a minute.

## Reproduce the paper's evaluation

**1. The recorded results (free).** The paper's numbers are committed in `results/`, produced at
commit `08cd465` (later commits change only the demo, docs and helper scripts).
[results/README.md](results/README.md) maps each folder to its table.

| Agent model (folder) | Check pass rate | pass^1 | pass^3 | Stop cases right | Cost per filing case (agents) |
|---|---|---|---|---|---|
| DeepSeek V4.1 Flash (`k3-deepseek`) | 97% | 91% | 88% | 18/18 | $0.056 |
| Claude Haiku 5.5 (`k3-haiku55`) | 92% | 78% | 65% | 18/18 | $0.443 |
| GPT-6 Luna (`k3-gpt6-luna`) | 91% | 77% | 65% | 18/18 | $0.297 |
| gpt-oss-120b (`k3-gptoss-120b`) | 67% | 26% | 19% | 15/18 | $0.081 |
| Llama 3.1 8B (`k3-llama31-8b`) | 20% | 3% | 0% | 2/18 | $0.034 |

**2. Recompute the tables from the recorded runs (free, no model).**

```bash
uv run python scripts/pass_k.py k3-deepseek k3-haiku55 k3-gpt6-luna k3-gptoss-120b k3-llama31-8b
uv run --with matplotlib python scripts/make_paper_assets.py     # tables and figures into paper_assets/
uv run --with matplotlib python scripts/cost_breakdown.py        # the cost-by-agent figure into paper_assets/figures/
```

**3. Check the harness and the scorers (free, no model, about 2 minutes each).**

```bash
uv run intake eval-e2e --scripted --name e2e-scripted   # replays a correct run of every case, no model
uv run intake eval-validity                             # planted variants and mistakes per scorer
```

The scripted run prints dollar costs per case. These come from placeholder token counts; nothing is billed.

**4. Rerun with a live model (paid).** Try one case first (about $0.06 to $0.10 and 5 minutes on DeepSeek;
it prints nothing until the case finishes):

```bash
DSPY_MODEL=openrouter/deepseek/deepseek-v4.1-flash-1017 \
DSPY_SIM_MODEL=openrouter/deepseek/deepseek-v4.1-flash-1017 \
uv run intake eval-e2e --cases baseline_clean --name e2e-try --max-cost 1
```

The full rerun is 26 cases × 3 trials per model (78 runs, so about 78 times the cost per case
above, and hours of time) plus the support eval. The exact loop over all five models is in
[docs/EVAL.md, section 6](docs/EVAL.md#6-rerun-the-eval-paid). Live runs sample the model anew,
so numbers vary a little from the recorded ones.

## Troubleshooting

| Symptom | Fix |
|---|---|
| The page says to set `OPENROUTER_API_KEY` | Add the key to `.env` (quick start B) and restart the server, or use `--scripted` |
| `Address already in use` | `uv run intake serve --port 8001` |
| The signature pad doesn't draw | The page loads it from a CDN, so check the internet connection; you can still press **Type** |
| A live reply says "having trouble" | The model gave an unusable answer twice; send the message again |
| `--max-cost` is refused | The model in `DSPY_MODEL` has no price in `agent/config.py` (`PRICES`); add one, or leave the default model |
| You want to start the data over | Delete `.data/` (cases, the encrypted vault, PDFs). It is recreated on the next run |

The code map is at the end of [docs/DESIGN.md](docs/DESIGN.md#code-map).
