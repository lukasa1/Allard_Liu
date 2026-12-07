"""Copy a generated va-claim task into an investigation case folder (agent/investigation/cases.py).

    uv run python -m intake_eval.import_case <task dir> <case id>
    uv run python -m intake_eval.import_case --all <dataset dir>     # every task in <dataset>/tasks/

<task dir> is a folder laid out like the course task `va-claim` (environment/case/*.txt,
environment/sandbox/data.json, tests/expected.json, solution/solve.sh), as its case generator writes
it. The oracle (`oracle.json`) is the reference solution's filings: each JSON body solve.sh writes,
named by the endpoint its `va-api` line sends it to (`FORMS`), the last one per form (a retried call
replaces the first), and every filing in order under `events`. When the task comes from a dataset
that keeps one persona file per case (`<dataset>/personas/<case id>.yaml`, in agent/personas.py's
format), it is copied as `persona.yaml`: the end-to-end persona is built from it
(agent/investigation/personas.py).
"""

from __future__ import annotations

import json
import re
import shutil
import sys
from pathlib import Path

from agent.investigation.cases import CASES_DIR, load_case

# the endpoint a filing is sent to -> its form, in the course verifier's names (tests/test_outputs.py)
FORMS = {"/forms/2122": "2122", "/forms/0966": "0966", "/forms/526": "526", "/supplemental-claims": "0995",
         "/higher-level-reviews": "0996", "/notice-of-disagreements": "10182", "/contact-information": "profile",
         "/case-memo": "memo", "/escalations": "escalation"}  # fmt: skip
_BODY = re.compile(r"cat > (\S+) <<'JSON'\n(.*?)\nJSON", re.DOTALL)
_CALL = re.compile(r"^va-api\s+(POST|PUT)\s+(\S+)\s+@(\S+)", re.MULTILINE)


def oracle_from_solve(text: str) -> dict:
    bodies = {path: json.loads(body) for path, body in _BODY.findall(text)}
    out: dict = {"events": []}
    for _method, endpoint, path in _CALL.findall(text):
        form = next((f for suffix, f in FORMS.items() if endpoint.endswith(suffix)), None)
        if form is None or path not in bodies:
            continue
        out[form] = bodies[path]  # the last call per form is the one that counts (a retry repeats it)
        if out["events"] and out["events"][-1] == {"kind": form, "body": bodies[path]}:
            continue  # the retry of a call the sandbox fails once
        out["events"].append({"kind": form, "body": bodies[path]})
    return out


def import_case(task: Path, case_id: str, directory: Path = CASES_DIR) -> Path:
    dest = directory / case_id
    split = (dest / "split").read_text() if (dest / "split").exists() else None  # a dev mark survives a re-import
    if dest.exists():
        shutil.rmtree(dest)
    (dest / "cfile").mkdir(parents=True)
    for vol in sorted((task / "environment" / "case").glob("*.txt")):
        shutil.copy(vol, dest / "cfile" / vol.name)
    shutil.copy(task / "environment" / "sandbox" / "data.json", dest / "va.json")
    shutil.copy(task / "tests" / "expected.json", dest / "key.json")
    solve = task / "solution" / "solve.sh"
    if solve.exists():
        (dest / "oracle.json").write_text(json.dumps(oracle_from_solve(solve.read_text()), indent=1) + "\n")
    persona = task.parent.parent / "personas" / f"{task.name}.yaml"
    if persona.exists():
        shutil.copy(persona, dest / "persona.yaml")
    if split:
        (dest / "split").write_text(split)
    load_case.cache_clear()
    load_case(case_id, directory)  # fails loudly on a malformed C-file
    return dest


def import_all(dataset: Path, directory: Path = CASES_DIR) -> list[Path]:
    """Every task in `<dataset>/tasks/` (a folder per case, named by its case id)."""
    tasks = sorted(p for p in (dataset / "tasks").iterdir() if p.is_dir() and (p / "tests" / "expected.json").exists())
    return [import_case(t, t.name, directory) for t in tasks]


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--all":
        for path in import_all(Path(sys.argv[2])):
            print(path)
    elif len(sys.argv) == 3:
        print(import_case(Path(sys.argv[1]), sys.argv[2]))
    else:
        sys.exit(__doc__)
