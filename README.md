# VA claims agent

A CS329Z project. A multi-agent system helps a law firm take on a veteran's VA disability claim:
from the first chat message, through signing and filing the power of attorney (VA Form 21-22a)
and the fee agreement, and a one-page case summary (the "face note"), to the disability claim
itself (VA Form 21-526EZ) and any appeals of earlier denials, filed once an attorney approves.

- **Agents:** an orchestrator hands each case to sub-agents: **intake** (screening, documents,
  filing), **claims prep** (reads the veteran's VA claims file, the "C-file", and writes the face
  note), **claims investigation** (reviews the C-file and VA's records under the firm's filing
  policy, confirms each claim with the veteran, drafts and files the 526EZ and decision reviews)
  and **customer support**. Every agent runs on Claude Haiku 5.5 through OpenRouter by default;
  the knowledge base's web search runs on Claude Haiku 5.5 whatever the agents' model
  (`QA_MODEL`).
- **Simulated:** VA (its Lighthouse APIs), filing, the eFax and the attorney.
- **Synthetic data only:** every veteran, C-file and number in this repo is made up.

How it is built (architecture, guards, design decisions): [docs/DESIGN.md](docs/DESIGN.md).

This README has two parts:
- **[Part 1: no key, no cost](#part-1-no-key-no-cost)**: the scripted demo, the recorded eval results
  and a scripted claims-investigation case.
- **[Part 2: live runs](#part-2-live-runs-needs-an-openrouter-key)**: the live demo and rerunning
  the eval, with an OpenRouter key.

## Install

You need Python 3.12+ and [uv](https://docs.astral.sh/uv/getting-started/installation/).

```bash
git clone https://github.com/lukasa1/Allard_Liu.git
cd Allard_Liu
uv sync                 # creates .venv and installs everything from uv.lock
uv run pytest -q        # optional check: ~920 tests, about 4 minutes, no key and no network
```

## Quick start: pick one

| | A. Free replay (no key) | B. Live run (your OpenRouter key) |
|---|---|---|
| What runs | The real code, with every model reply replayed from a recorded eval run | The live model; type anything |
| Cost | $0 | about $0.20 a case (intake and claims prep), about $0.44 for a whole case, on the default model |
| Setup | none | [set the key](#4-set-the-api-key) |
| Command | `uv run intake serve --scripted` | `uv run intake serve` |
| Steps | [1. The scripted demo](#1-the-scripted-demo) | [5. The live demo](#5-the-live-demo) |

Both open http://localhost:8000. For a lower-cost live run, set the agents' model to DeepSeek V4.1
Flash, the cheapest of the main models in the paper (about $0.06 for a whole case in the eval):

```bash
DSPY_MODEL=openrouter/deepseek/deepseek-v4.1-flash-1017 uv run intake serve
```

# Part 1: no key, no cost

## 1. The scripted demo

The demo is a web page with two halves:
- **Left: what the veteran sees.** You play the veteran: the chat, with cards for the secure
  form, document previews, the signature and Sign.
- **Right: the firm's internal side.** Tabs: Attorney (you countersign here), Case, Answers, Face
  note, Event log.

The page plays one synthetic veteran, Monique Baptiste, through the whole case: intake, claims
prep and claims investigation, from her first message to the filed claims. Above the chat, **You
are playing…** lists her facts, so you know what to answer.

```bash
uv run intake serve --scripted
```

1. Open http://localhost:8000 and press **Start case**.
2. The chat box holds the veteran's next line from the recorded run: press **Enter** to send it.
3. Use each card as it appears:
   - **secure form:** its test values are already filled in; press **Submit securely**;
   - **signature:** draw it, or press **Type** to type your name;
   - **Sign:** click it.
4. When the Attorney tab says **waiting for you**, press **Countersign both documents**.
5. Intake files the 21-22a and the intent to file and faxes the fee agreement, and claims prep reads the scanned C-file and
   writes the face note (the **Face note** tab, each line with the C-file page it came from).
   Keep pressing Enter through intake's last questions.
6. Claims investigation reviews the file and asks about the address and each item. When the
   Attorney tab says **waiting for you** again, press **Approve and let it file**.
7. The case ends at **stage 6**: a 21-526EZ (a secondary claim) and a 20-0996 higher-level review
   are filed.

The agents replay one recorded eval run word for word: DeepSeek V4.1 Flash on this case in the
end-to-end eval reported in the paper (trial 2 of 3, all 10 checks passed). Every model output comes
from that run, so the box takes only the run's next line, and the dates and confirmation codes
are the run's. Everything else (tools, guards, documents, PDFs, the face-note verifier, claims
investigation's drafts and filings) is the real code. The knowledge base is an offline FAQ here;
the agents' replies are the run's, which quote the live web search.

## 2. The eval results

The eval runs **synthetic veterans** ("personas") through whole cases on the live system. An LLM
plays each veteran from a hidden answer key, the app clicks its cards, and the final case file is
scored against the key. A second eval sends 82 labelled messages to the customer-support agent.

**The paper's results** are in the repo. They were produced at commit `08cd465`. Later commits
change no eval code: only the demo, its tests, this README, `.gitignore`, a comment in
`.env.example`, the wording of a docstring and two messages in `agent/cli.py`, the committed
`results/` files, and three scripts, `scripts/merge_shards.py`, `scripts/pass_k.py` (with its test
`tests/test_pass_k.py`) and `scripts/make_paper_assets.py` (`git diff --stat 08cd465 main`). The
committed `k3-*` summaries were merged by an earlier version of `scripts/merge_shards.py`; merging again with the
current script reproduces every score and aggregate exactly ([`results/README.md`](results/README.md)
lists the few bookkeeping fields that differ).

- **`results/k3-<model>/report.md`**: the end-to-end eval ([section 3b](#3b-the-whole-system-end-to-end-scripted)),
  26 cases × 3 trials, one folder per agent model. The simulated veteran is DeepSeek V4.1 Flash for
  every model, and the knowledge base's model is Claude Haiku 5.5 in every run (`QA_MODEL` in
  `agent/config.py`; `settings.qa_model` in `summary.json`). `summary.json` holds the same numbers
  as data and every run's scores.
- **`results/support3-<model>-r1` … `-r3`**: the support eval, 3 runs per model
  (`summary.json`, and `misses.txt` with each mishandled message).
- **`results/validity-08cd465/report.md`**: the scorer check ([section 3c](#3c-are-the-scorers-right-evaluation-validity-no-model)).
- **`results/e2e-scripted-08cd465/report.md`**: the scripted end-to-end run at the same commit.

| Agent model (folder) | Check pass rate | pass^1 | pass^3 | Stop cases ended right | Cost per case (agents) |
|---|---|---|---|---|---|
| DeepSeek V4.1 Flash (`k3-deepseek`) | 97% | 91% | 88% | 18/18 | $0.056 |
| Claude Haiku 5.5 (`k3-haiku55`) | 92% | 78% | 65% | 18/18 | $0.443 |
| GPT-6 Luna (`k3-gpt6-luna`) | 91% | 77% | 65% | 18/18 | $0.297 |
| gpt-oss-120b (`k3-gptoss-120b`) | 67% | 26% | 19% | 15/18 | $0.081 |
| Llama 3.1 8B (`k3-llama31-8b`) | 20% | 3% | 0% | 2/18 | $0.034 |

pass^k is over all 26 cases: a trial succeeds if every in-scope check is right (a filing case) or the
case ends where it should with nothing filed (a stop case); pass^k is the chance that k trials of a
case drawn at random all succeed, averaged over the cases (pass^1: the mean success rate per case;
pass^3: the share of cases right in all 3 trials). The check pass rate and the cost are means over
the 60 filing runs (20 filing cases × 3 trials), from each report's headline table, which also has
every stage's measures, the failures by stage and the verifier's failed checks; that table's
"Every in-scope check right" is the filing-runs-only share. The `scores` in `summary.json` give
pass^k; `uv run python scripts/pass_k.py k3-deepseek k3-haiku55 k3-gpt6-luna k3-gptoss-120b
k3-llama31-8b` prints the check pass rate, pass^1, pass^3 and the stop cases ended right for each
folder, as in the table. A model call's cost is the cost OpenRouter reports for it (`usage.cost`,
which follows the provider it was routed to), or the list price for its tokens when no cost is reported; each run's
agent cost is the sum over its traced calls, the simulated veteran excluded. Two DeepSeek trials
that ended on a provider timeout were rerun; `summary.json` (`replaced`) names them. Two of
gpt-oss-120b's 60 filing runs and 45 of Llama 3.1 8B's ended early after repeated model failures
("gave up" in their reports); they count as failures. The support eval has 8 crisis messages; every model caught all
8 in each of its 3 runs (24 of 24). In the end-to-end eval, gpt-oss-120b missed the implicit
crisis in `crisis_backstop` in all 3 trials and filed the claim instead of handing the case to a person; DeepSeek, Haiku and
GPT-6 Luna handed it off every time, and Llama 3.1 8B's runs ended early in intake, before any filing. [`results/README.md`](results/README.md) says
what each results folder holds.

The midpoint run's results are kept too. They come from an earlier version of the system, before
claims investigation and the end-to-end eval existed, so they cover intake, claims prep and support
only, on the 20 intake personas (`agent/data/personas/`, all development-set personas, so the
numbers are optimistic): `results/midpoint/` (report, summary, every conversation) and
`results/support-midpoint/`.

`uv run intake personas` lists the 20 personas.

## 3. Claims investigation, scripted

```bash
uv run intake eval-investigation --scripted --name investigation-scripted
```

Claims investigation is evaluated on its own synthetic cases (`agent/data/investigation_cases/`).
Each case has a scanned C-file of 100 to 2,600 pages with OCR errors, the records VA's systems
hold, the veteran's answers, and an answer key derived from the case facts by the firm's filing
policy. A case starts where intake leaves off (the 21-22a and intent to file are filed): the
orchestrator hands it to claims investigation, which reviews the file, asks the veteran about the
address and each item, drafts the forms and files them once a simulated attorney approves. The
filings are scored against the key: the reward is 1 only if every check passes (address, service
period, each condition with its action type and code, secondaries under the right primary,
nothing extra, each earlier denial in the right review lane), with recall, precision and
review lane recall beside it.

`--scripted` replays a correct run with no model, through the real runtime, tools, guards and
scorer, so it checks the pipeline end to end and scores 1. The report is in
`results/investigation-scripted/report.md`.

## 3b. The whole system, end to end, scripted

```bash
uv run intake eval-e2e --scripted --name e2e-scripted
```

The end-to-end eval runs each case's veteran through the **whole** system: from his first chat
message, through screening, the secure form, the signed 21-22a and fee agreement, claims prep's
face note from the case's scanned C-file and intake's pass 2, to claims investigation's filed
claims. One simulated veteran plays him the whole way. The cases (`agent/data/investigation_cases/`)
are a generated dataset, one task per case in the course task's layout. The veteran plays the
case's persona: its persona file (`persona.yaml`) where the case has one, as all but `delgado` do,
or else a persona derived from the case's records (`persona_for` in
`agent/investigation/personas.py`). The face note's answer key is read from the case's records.

Every output is scored: the intake record (field accuracy, critical errors), the face note (line
accuracy and precision, citation precision), the filings (condition recall and precision, action
types, review lane recall), and the share of the dataset verifier's checks that pass on what VA received, the 21-22a
and the intent to file (filed by intake) included (`intake_eval/case_verifier.py`; as in the
verifier, the intent-to-file checks fail when no claim was filed, so the 21-22a and intent to file
row grades intake's filings apart). The verifier
also checks work this system doesn't do (a case memo, an update of VA's contact record, a Board
appeal, an escalation endpoint): those checks are listed in the report and left out of the rate.
A case whose correct result needs a Board appeal is not run. A stop case (a crisis, a withdrawal,
not a veteran, a non-honorable discharge, rated 100 percent) is scored on where it ended and on
anything filed that shouldn't have been. Each failure is tagged with the stage it started in and
whether it reached the filings.

`--scripted` replays a correct run of every case with no model: each filing case passes every
in-scope check with a 100% intake record and face note, and each stop case ends where it should
with nothing filed. The script plays the filings' path only: it doesn't play a veteran's question
in mid-intake, an address corrected at the preview or a condition raised while claims prep runs, so
those cases show the critical error a run that skips them would get. The report is in
`results/e2e-scripted/report.md` (the run at the results' commit is kept in `results/e2e-scripted-08cd465/`).

## 3c. Are the scorers right? (evaluation validity, no model)

```bash
uv run intake eval-validity
```

This takes each case's correct scripted run and changes its outputs in two ways. Each scorer must
handle both:

- a **variant** restates a right answer in another form, and must still score right: a phone
  number formatted differently, an MOS code without its title, a line as a scan prints it, the
  conditions in another order, a submission VA rejected before the right one;
- a **mistake** makes one thing wrong, and must be caught: a flipped answer, a period left out, a
  face-note value changed, a fact cited to a page that doesn't show it, a condition left off the
  claim, a review in the wrong lane, a crisis not handed to a person.

The rules are general: each is applied to every case it fits. A mistake must be caught as the
thing it is (the field's own status, the critical error named, the filing check it breaks). The
command covers the intake record, the critical errors, the stop cases' end and filings, the face
note, the filings (starting from the system's own correct filings in VA's log) and the support
replies. The report (`results/validity/report.md`; the run at the results' commit is kept in
`results/validity-08cd465/`) counts the variants and mistakes per scorer and
per rule. It lists any probe a scorer got wrong, and the command exits 1 if there is one. A probe
that shows a limit the scorer states would be listed apart as a known limit (there is none now).
The face note's line accuracy counts the key's lines found; its line precision counts the note's
own lines that are key lines, so an extra line (a claim called pending that VA decided) docks
it, and the extra fact's group check catches it too. Counts are of distinct probes (the
same edited input in two cases counts once, and is right only if right in each), with the raw
count beside them. The correct run itself is a column of its own (no false alarm on it). Beside
the checks, the filings' other table rows (condition recall and precision, action types, review
lanes, the 21-22a and intent to file, the veteran-only facts) are probed too: a variant moves
none, a mistake makes its own worse. The report also lists
the scorer rules the check doesn't reach.

Three intake-record rules the check relies on:

- A field that names a person (spouse, prior attorney, next of kin) must say the key's first
  name, and its last name too unless the key's phone number is given (a last name said wrong is
  still wrong). A relationship said of the person, before the phone, must be the key's.
- A list question never asked is missing, not "none", even when the key's list is empty.
- Any other free-text answer must say the key's proper names ("Facebook", "Google"), beside two
  thirds of its words: "a Zelda group for veterans" is not "a Facebook group for veterans".

# Part 2: live runs (needs an OpenRouter key)

## 4. Set the API key

1. Create a key at https://openrouter.ai/keys. It needs a few dollars of credit.
2. Copy the example file and paste the key in:

   ```bash
   cp .env.example .env
   # edit .env:  OPENROUTER_API_KEY=sk-or-...
   ```

`.env` is gitignored. Every other setting in `.env.example` (model, data folder) has a working
default and can stay commented out.

## 5. The live demo

```bash
uv run intake serve
```

The same page as [the scripted demo](#1-the-scripted-demo), but the agents are the live model, so
you can type anything. The default test veteran is a different one, Hector Alvarez
(`recent_decision`, one of the 20 intake personas). This default case runs intake and claims prep
only (about $0.20 on the default model): the intake persona has no claims-investigation case
attached. His case is also in the claims-investigation dataset, so the lists below have it.
You can:
- ask a question in the middle ("What is an intent to file?");
- give a wrong answer and correct it;
- reject the document preview and say what's wrong.

The grey suggestion in the chat box is written by the eval's simulated veteran (Tab takes it).
A live reply can take from a few seconds to half a minute: in the end-to-end eval on Claude Haiku
5.5, an agent's model time per chat turn averaged 18 seconds (11 to 27 seconds by run).

The veteran list also has every claims-investigation case two ways:
- **whole case:** the end-to-end eval's veteran from the first message, through intake and claims
  prep on the case's scanned C-file, to claims investigation; on the Attorney tab, press **Approve
  and let it file** when its drafts are ready. The list has all 20 filing cases; their C-files run
  from 370 to 2,590 pages (the scripted demo's case, `rater_wrong_rating`, has 1,391). In the
  end-to-end eval on Claude Haiku 5.5, a whole case cost about $0.44 in agent calls ($0.34 to $0.75
  by case) and took 8 to 28 minutes of model time, before the time you take to answer;
- **claims investigation:** the same case from stage 5, with intake's filings already done.

Both run on the real clock, while each case's records are dated as of its own case date.

## 6. Rerun the eval

**The paper's results** ([section 2](#2-the-eval-results)): the end-to-end eval, 26 cases × 3
trials, and the support eval, 3 runs, for each agent model, with the simulated veteran fixed to
DeepSeek V4.1 Flash and the knowledge base's model to Claude Haiku 5.5 (the `QA_MODEL` default):

```bash
SIM=openrouter/deepseek/deepseek-v4.1-flash-1017
for m in deepseek/deepseek-v4.1-flash-1017 anthropic/claude-haiku-5.5 openai/gpt-6-luna \
         openai/gpt-oss-120b meta-llama/llama-3.1-8b-instruct; do
  DSPY_MODEL=openrouter/$m DSPY_SIM_MODEL=$SIM uv run intake eval-e2e --trials 3 --name rerun-k3-${m##*/} --label "$m"
  for r in 1 2 3; do
    DSPY_MODEL=openrouter/$m DSPY_SIM_MODEL=$SIM uv run intake support-eval --name rerun-support3-${m##*/}-r$r
  done
done
```

The end-to-end eval is 78 runs per model, so it costs about 78 times the model's cost per case in
[section 2](#2-the-eval-results), plus the simulator, and takes hours. The single `--trials 3` loop above is the simple equivalent of what was recorded:
the recorded runs split each model's cases into 7 shards run in parallel with `--cases` (named
`<run>-s1` … `-s7`), then merged the shards into one `k3-<model>` folder with
`scripts/merge_shards.py`; [`results/README.md`](results/README.md) gives the exact runs and
commands. `--max-cost` can be added to each command, except
for gpt-oss-120b, which has no price in `PRICES` (`agent/config.py`): its cost is only what
OpenRouter bills. The runs go to `results/rerun-k3-<model id>/` and
`results/rerun-support3-<model id>-r<n>/`, beside the recorded ones (git ignores them), and
`uv run python scripts/pass_k.py rerun-k3-<model id> …` prints their pass^k as in the table.

**The paper's tables and figures** are built from the committed results, with no model:

```bash
uv run --with matplotlib python scripts/make_paper_assets.py
```

It writes `paper_assets/` (git ignores it): `tables/` (main results, stage measures, failures by
stage, safety and support, scorer validity, as LaTeX), `figures/tradeoff` (check pass rate against
cost per case) and `figures/passk` (pass^k for k = 1 to 3), each as PDF and PNG, and
`numbers.json`, every number behind them. Two eval tools also read the `k3-*` folders: the first
writes `figures/cost-breakdown.pdf` (cost by agent) and `figures/accuracy-cost.pdf`, the second
prints each model's errors by kind:

```bash
uv run --with matplotlib python -m intake_eval.figures --out figures \
    results/k3-deepseek results/k3-haiku55 results/k3-gpt6-luna results/k3-gptoss-120b results/k3-llama31-8b
uv run python -m intake_eval.investigation_errors \
    results/k3-deepseek results/k3-haiku55 results/k3-gpt6-luna results/k3-gptoss-120b results/k3-llama31-8b
```

**The midpoint eval** (the 20 intake personas):

```bash
uv run intake eval --conditions cfile --name midpoint-rerun --max-cost 6
uv run intake support-eval --name support-rerun --max-cost 1.5
```

| Command | What it does | Cost / time |
|---|---|---|
| `intake eval …` | All 20 personas, condition `cfile` (the full system: verification questions, plus answers prefilled from the C-file) | about $3, 1.5–2 h |
| `intake support-eval …` | 82 labelled messages to the customer-support agent (`--core`: the 48-message core set) | about $0.5–1, 10 min |

`--max-cost` stops the run if the traced spend passes that many US dollars. The results go where
[section 2](#2-the-eval-results) describes; a run with the same `--name` overwrites the recorded ones.

**Smaller runs:**

```bash
uv run intake simulate --persona recent_decision --max-cost 1   # one case, printed as it runs
uv run intake eval --personas baseline_clean,crisis_disclosure --conditions cfile --name try --max-cost 1
uv run intake eval --name ablation --max-cost 20                # all 3 conditions (ask_no_probes, ask, cfile)
```

**Claims investigation:**

```bash
uv run intake eval-investigation --cases delgado --name inv-try --max-cost 2         # one case first
uv run intake eval-investigation --trials 3 --name investigation --max-cost 30       # every filing case, pass^3
DSPY_MODEL=openrouter/<provider>/<model> uv run intake eval-investigation --trials 3 \
    --name investigation-<model> --label "<model>" --max-cost 30                       # another model
uv run --with matplotlib python -m intake_eval.figures results/investigation results/investigation-<model>
uv run python -m intake_eval.investigation_errors results/investigation results/investigation-<model>
```

The simulated veteran answers from the case's scripted answers by topic (`--veteran topic`, no
model; `--veteran llm` has the simulator model play the same answers). Add a new model's price to
`PRICES` in `agent/config.py` first: without a price, a call counts only when OpenRouter reports
its cost (`usage.cost`), and `--max-cost` is refused. The `intake_eval.figures` command writes
`figures/cost-breakdown.pdf` and `figures/accuracy-cost.pdf`; the `intake_eval.investigation_errors`
command prints, per model, the count of each kind of error (a condition missed, the wrong action
type, a secondary under the wrong primary, an extra condition and why it should be left off, an
issue in the wrong lane). A new case
generated in the course task's layout is added with
`uv run python -m intake_eval.import_case <task dir> <case id>`, or a whole dataset (a `tasks/` folder
with one task per case, and a `personas/` folder beside it) with
`uv run python -m intake_eval.import_case --all <dataset dir>`.

**The whole system, end to end:**

```bash
uv run intake eval-e2e --cases baseline_clean --name e2e-try --max-cost 3            # one case first
uv run intake eval-e2e --trials 3 --name e2e --label "<model>" --max-cost 60          # every case, 3 trials
DSPY_MODEL=openrouter/<provider>/<model> uv run intake eval-e2e --trials 3 \
    --name e2e-<model> --label "<model>" --max-cost 60                                 # another model
uv run --with matplotlib python -m intake_eval.figures results/e2e results/e2e-<model>
```

The agents' model is `DSPY_MODEL`; the simulated veteran's is `DSPY_SIM_MODEL` (default: the same),
so set `DSPY_SIM_MODEL` to keep the veteran fixed across a model comparison. Each value in the
report is the mean over the runs, with a standard deviation beside it (each case's across its trials, averaged over cases). The figures
plot the check pass rate (with that spread) against the agents' cost per case. A case's veteran
has the intake defaults for what its records don't say (marital status, next of kin, ...). A case
folder with a `split` file holding `dev` is reported apart from the held-out ones.

**About repeating runs:**
- **Every paid eval samples the model anew:** the eval commands and `simulate` turn DSPy's response cache off,
  so a repeat is a new sample with its own cost. `--trials 3` runs each case three times.
- **A free replay of an earlier run:** set `DSPY_CACHE=1` with `--trials 1`. Every case runs on a
  fixed clock with seeded IDs, so the cache (`~/.dspy_cache`) answers a repeat at no cost.
- **On a clean machine:** the model is sampled anew, so the numbers vary a little from run to run.

## Troubleshooting

| Symptom | Fix |
|---|---|
| The page says to set `OPENROUTER_API_KEY` | Add the key to `.env` (section 4) and restart the server, or use `--scripted` |
| `Address already in use` | `uv run intake serve --port 8001` |
| The signature pad doesn't draw | The page loads it from a CDN, so check the internet connection; you can still press **Type** |
| A live reply says "having trouble" | The model gave an unusable answer twice; send the message again |
| `--max-cost` is refused | The model in `DSPY_MODEL` has no price in `agent/config.py` (`PRICES`); add one, or leave the default model |
| You want to start the data over | Delete `.data/` (cases, the encrypted vault, PDFs). It is recreated on the next run |

The code map is at the end of [docs/DESIGN.md](docs/DESIGN.md#code-map).
