"""Copy a generated va-claim task into an investigation case folder (agent/investigation/cases.py).

    uv run python -m intake_eval.import_case <task dir> <case id>

<task dir> is a folder laid out like the course task `va-claim` (environment/case/*.txt,
environment/sandbox/data.json, tests/expected.json, solution/solve.sh), as its case generator writes
it. The oracle's filings are read from solve.sh's JSON blocks: the claim, then the supplemental
claim and the higher-level review when present (keyed by their shape).
"""

from __future__ import annotations

import json
import re
import shutil
import sys
from pathlib import Path

from agent.investigation.cases import CASES_DIR, load_case


def oracle_from_solve(text: str) -> dict:
    out: dict = {}
    for block in re.findall(r"<<'JSON'\n(.*?)\nJSON", text, re.S):
        body = json.loads(block)
        if "disabilities" in body:
            out["526"] = body
        elif "newEvidence" in body:
            out["0995"] = body
        elif "issues" in body:
            out["0996"] = body
    return out


def import_case(task: Path, case_id: str, directory: Path = CASES_DIR) -> Path:
    dest = directory / case_id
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
    load_case.cache_clear()
    load_case(case_id, directory)  # fails loudly on a malformed C-file
    return dest


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    print(import_case(Path(sys.argv[1]), sys.argv[2]))
