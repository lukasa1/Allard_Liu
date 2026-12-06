"""The synthetic investigation cases: one folder per case under agent/data/investigation_cases/.

    <case>/cfile/claims_file_vol*.txt  the scanned C-file as text; each page starts with a
                                       "==== CLAIMS FILE ... PAGE n OF N ====" header
    <case>/va.json                     what VA's systems hold (served by the simulated
                                       Lighthouse APIs, agent/investigation/sandbox.py), plus
                                       `veteran_sim`: the simulated veteran's answers by topic
    <case>/key.json                    the answer key the scorer reads (never shown to a model)
    <case>/oracle.json                 a correct set of filings (for the scorer's own tests)

Each case is generated from a set of case facts (`intake_eval/import_case.py` copies a generated
case into this layout). The veteran and every record are fictional.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path
from typing import Any

CASES_DIR = Path(__file__).resolve().parent.parent / "data" / "investigation_cases"
PAGE_HEADER = re.compile(r"^==== CLAIMS FILE .*? PAGE (\d+) OF (\d+) ====$", re.M)
SEARCH_HITS = 25
SNIPPET = 90  # characters either side of a hit


@dataclass
class InvestigationCase:
    case_id: str
    pages: dict[int, str]  # page number -> text (header removed)
    va: dict[str, Any]
    key: dict[str, Any] = field(repr=False)
    oracle: dict[str, Any] = field(default_factory=dict, repr=False)

    @property
    def page_count(self) -> int:
        return len(self.pages)

    @property
    def case_date(self) -> str:
        return self.va["case_date"]

    def page(self, n: int) -> str:
        if n not in self.pages:
            raise KeyError(f"no page {n}: the C-file has pages 1-{self.page_count}")
        return self.pages[n]

    def search(self, query: str, limit: int = SEARCH_HITS) -> list[dict[str, Any]]:
        """Keyword search: pages holding the most of the query's words (case-insensitive) first,
        each with a snippet around its first hit. Scanned text has OCR errors, so a word may be
        misspelled on the page: try synonyms and parts of words."""
        words = [w for w in re.findall(r"[a-z0-9]+", query.lower()) if len(w) >= 2]
        if not words:
            return []
        hits = []
        for n, text in self.pages.items():
            low = text.lower()
            found = [w for w in words if w in low]
            if not found:
                continue
            at = min(low.index(w) for w in found)
            snippet = " ".join(text[max(0, at - SNIPPET): at + SNIPPET].split())
            hits.append({"page": n, "matched": len(found), "snippet": snippet})
        hits.sort(key=lambda h: (-h["matched"], h["page"]))
        return hits[:limit]


def parse_pages(text: str) -> dict[int, str]:
    """Split C-file text on its page headers."""
    marks = list(PAGE_HEADER.finditer(text))
    pages = {}
    for i, m in enumerate(marks):
        end = marks[i + 1].start() if i + 1 < len(marks) else len(text)
        pages[int(m.group(1))] = text[m.end():end].strip()
    return pages


def case_ids(directory: Path = CASES_DIR) -> list[str]:
    return sorted(p.name for p in directory.iterdir() if (p / "key.json").exists()) if directory.exists() else []


@cache
def load_case(case_id: str, directory: Path = CASES_DIR) -> InvestigationCase:
    root = directory / case_id
    if not (root / "key.json").exists():
        raise LookupError(f"no investigation case {case_id!r} in {directory}")
    pages: dict[int, str] = {}
    for vol in sorted((root / "cfile").glob("*.txt")):
        pages.update(parse_pages(vol.read_text()))
    if sorted(pages) != list(range(1, len(pages) + 1)):
        raise ValueError(f"{case_id}: C-file pages are not numbered 1..{len(pages)}")
    oracle = json.loads((root / "oracle.json").read_text()) if (root / "oracle.json").exists() else {}
    return InvestigationCase(case_id, pages, json.loads((root / "va.json").read_text()),
                             json.loads((root / "key.json").read_text()), oracle)  # fmt: skip


def load_cases(selection: str = "all", directory: Path = CASES_DIR) -> list[InvestigationCase]:
    """'all', or comma-separated case ids."""
    ids = case_ids(directory) if selection == "all" else [s.strip() for s in selection.split(",") if s.strip()]
    return [load_case(i, directory) for i in ids]
