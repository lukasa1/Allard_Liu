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
import math
import re
from collections import Counter
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path
from typing import Any

CASES_DIR = Path(__file__).resolve().parent.parent / "data" / "investigation_cases"
PAGE_HEADER = re.compile(r"^==== CLAIMS FILE .*? PAGE (\d+) OF (\d+) ====$", re.M)
SEARCH_HITS = 25
SNIPPET = 90  # characters either side of a hit
DIAGNOSIS_TEXT = 2000  # characters a labelled block can run to (it usually ends much earlier)
DIAGNOSIS_ITEMS = 20  # entries one block can give
# The labels a clinical note puts its diagnosis under. A label is matched after OCR normalisation
# (`_label_key`), so a misread letter or a split word ("Assessrnent", "lmpression", "Impres sion")
# still counts; labels of three letters or fewer are matched as written (punctuation aside: "A/P",
# "A&P"), since one misread letter there makes another word ("O:" is the exam, "A:" the assessment).
DIAGNOSIS_LABELS = ("assessment", "assessments", "impression", "impressions", "diagnosis", "diagnoses",
                    "assessment and plan", "assessment plan", "impression and plan", "impression plan",
                    "diagnosis and plan", "dx plan", "imp plan", "clinical impression", "final diagnosis",
                    "discharge diagnosis", "working diagnosis", "preoperative diagnosis",
                    "postoperative diagnosis", "problem", "problems", "problem list")  # fmt: skip
SHORT_DIAGNOSIS_LABELS = ("a", "dx", "imp", "ap")
LABEL_BEFORE = re.compile(r"((?:[A-Za-z0-9/&#-]+[ \t]+){0,3}[A-Za-z0-9/&#-]+)[ \t]*:")  # up to four words, a colon
LABEL_NUMBER = re.compile(r"#?\d{1,2}")  # "Dx 1:", "Diagnosis #2:"
# The one-letter label "A:" counts only where it starts a field: at the start of a line or the
# text, after punctuation, or after a gap of two or more spaces (a column); "Hepatitis A:",
# "Plan A:" and "Section A:" aren't diagnoses. Longer labels count anywhere, since scanned text
# runs fields together ("Surgeon: ... MC Preoperative diagnosis:").
FIELD_START = re.compile(r"(?:^|\n|[.;,:)\]?!][ \t]*|[ \t]{2,})$")
# The index is a recall aid: a rule that could drop a diagnosis is worse than one that adds a noise
# entry. A labelled block ends at the SOAP plan ("P:"), a "Plan" that starts a line, a blank line
# (a list goes on past these when its next item follows), a signature, or "//". Inside it, each
# list item and each sentence is its own entry, so a multi-condition assessment gives one entry
# per condition; an item that opens another field ("Plan:", "Procedure:", a diagnosis label) is
# skipped in a list, and ends a prose block once it has given an entry.
BLOCK_END = re.compile(r"(?:^|(?<=[\s.;,]))P\s*:|\n[ \t]*P[l1]an\b|//|\n[ \t]*\n"
                       r"|(?:(?<=\n)|(?<=  )|(?<=\. )|(?<=\.))[A-Z][\w.'-]*(?:[ \t]+[A-Z0-9][\w.'-]*){0,3},[ \t]*"
                       r"(?:MD|DO|PA-C|NP|AuD|RN|PhD|DPM|PT)\b(?![,\s]+(?:[a-z]|NOT\b))")  # a signature: "Grace Lee, MD"
# list markers: "1." "1)" "#1" anywhere, a bullet ("-", "*", "\u2022") only at the start of a line
# list markers: "1." "1)" at the start of a line or after punctuation ("type 2. Neuropathy" isn't
# one), "#1" anywhere, a bullet ("-", "*", "\u2022") at the start of a line; and "; " in a list
MARKER = r"(?:(?:^|\n)[ \t]*|(?<=[:;.,])[ \t]*)\d{1,2}[.)][ \t]+|(?:^|\s)#\d{1,2}\s+|(?:^|\n)[ \t]*[-*\u2022][ \t]+"
# items: list markers, sentence ends, "; ", and a line that opens a field ("Plan: ...")
ITEM_SPLIT = re.compile(MARKER + r"|(?<=[A-Za-z]{2})\.(?=\s+[A-Z(]|\s*$)|;\s|\n(?=[ \t]*(?:[A-Za-z]+ )?[A-Za-z]+[ \t]*:)")
LIST_ITEM = re.compile(MARKER)
MEASUREMENT = re.compile(r"\d+\s*(?:degrees|\u00b0|/10)\b")  # "Abduction today 124 degrees", "Pain 4/10"
OTHER_FIELD = re.compile(r"(?:[A-Za-z]+ )?(?:S|O|P[l1]an|Rx|Tx|Treatment|Recommendations?|Procedure|Disposition|Follow[- ]?up|"
                         r"Comments?|[O0]pinion|Signed|HPI|History|Exam|Vitals|Labs?|Meds|Medications)\s*:", re.IGNORECASE)  # fmt: skip
# OCR look-alikes: characters a scan swaps for each other share one class.
_OCR = str.maketrans({c: "o" for c in "aoec0"} | {c: "l" for c in "tfli1j"} | {c: "b" for c in "bh8"}
                     | {"5": "s", "v": "u"})  # fmt: skip


def _ocr_key(line: str) -> str:
    """Lines that differ only by OCR errors share a key: words of four or more characters with
    look-alikes in one class ("rn" and "vv" read as "m" and "w"), shorter words, signs and digits in
    them kept as they are, spaces and other punctuation dropped. Lines that differ in letter count or
    in a letter that isn't a look-alike stay apart ("hypothyroidism" and "hyperthyroidism", a routine
    line and a longer line that starts with it), and so do short words where one letter is the whole
    difference ("hepatitis A" and "hepatitis C", "T4" and "L4", "OSA" and "CSA", "+" and "-") as long
    as OCR kept the space before them. A few real words still share a key ("left" and "felt",
    "focal" and "local"); two lines merge only if everything else in them matches too."""
    words = re.findall(r"[a-z0-9]+|[+-]", line.lower())
    return "".join(w.replace("rn", "m").replace("vv", "w").translate(_OCR) if len(w) >= 4 else w for w in words)


def _label_key(label: str) -> str:
    """A label's letters with OCR look-alikes merged, like `_ocr_key` but for one short phrase
    ("Assessment/Plan" and "Assessment & Plan" read as "assessment plan")."""
    spaced = re.sub(r"[/&]", " ", label.lower()).replace("-", "")
    letters = re.sub(r"[^a-z0-9 ]", "", spaced).replace("rn", "m").replace("vv", "w")
    return " ".join(letters.split()).translate(_OCR)


_LABEL_KEYS = {_label_key(label) for label in DIAGNOSIS_LABELS}
_LABEL_KEYS_UNSPACED = {k.replace(" ", "") for k in _LABEL_KEYS}


def _is_diagnosis_label(words: list[str]) -> bool:
    if len(words) == 1 and len(compact := re.sub(r"[^a-z0-9]", "", words[0].lower())) <= 3:
        return compact in SHORT_DIAGNOSIS_LABELS  # digits count: "A1:" and "Item 12a:" aren't "A:"
    key = _label_key(" ".join(words))
    return key in _LABEL_KEYS or key.replace(" ", "") in _LABEL_KEYS_UNSPACED  # "Impres sion:"


def _is_list(text: str) -> bool:
    return bool(LIST_ITEM.match(text.lstrip("\n"))) or len(LIST_ITEM.findall(text)) >= 2 or text.count("; ") >= 2


def _block_entries(raw: str) -> list[str]:
    """The entries of one labelled block (`BLOCK_END`, `ITEM_SPLIT`)."""
    for end in BLOCK_END.finditer(raw):
        head, tail = raw[: end.start()], raw[end.end():]
        lines = tail.split("\n")
        next_lines = [ln for ln in (lines[:2] if end.group().endswith("\n") else lines[1:3]) if ln.strip()]
        if _is_list(head) and end.group().lstrip(" \t").startswith(("\n", "P")) and next_lines \
                and LIST_ITEM.match("\n" + next_lines[0]):
            continue  # the list goes on: its own "Plan" line or a blank line between items
        raw = head
        break
    is_list = _is_list(raw)
    out = []
    for item in ITEM_SPLIT.split(raw):
        item = " ".join(item.split()).strip(" .,;:'")
        if OTHER_FIELD.match(item) or _opens_diagnosis_label(item):
            if is_list or not out:
                continue
            break
        if not is_list and out and MEASUREMENT.search(item):
            continue  # a prose block's later measurements
        if len(item) >= 3:
            out.append(item)
    return out[:DIAGNOSIS_ITEMS]


def _opens_diagnosis_label(item: str) -> bool:
    m = re.match(r"((?:[A-Za-z0-9/&#-]+ ){0,3}[A-Za-z0-9/&#-]+)\s*:", item)
    return bool(m) and len(m.group(1)) > 1 and _is_diagnosis_label(m.group(1).split())


def diagnosis_lines(text: str) -> list[str]:
    """Every diagnosis a page's notes label as such: the block after a diagnosis label (one to
    four words before a colon; "A" only where it starts a field), across line breaks, one entry
    per list item or sentence (`_block_entries`)."""
    out = []
    for m in LABEL_BEFORE.finditer(text):
        spans = [(w.start() + m.start(1), w.group()) for w in re.finditer(r"\S+", m.group(1))]
        if spans and LABEL_NUMBER.fullmatch(spans[-1][1]):
            spans = spans[:-1]
        labelled = any(_is_diagnosis_label([w for _, w in spans[-k:]])
                       and (spans[-k][1].lower() != "a" or FIELD_START.search(text[max(0, spans[-k][0] - 4): spans[-k][0]])
                            or spans[-k][0] == 0)
                       for k in range(1, len(spans) + 1))  # fmt: skip
        if labelled:
            out += _block_entries(text[m.end(): m.end() + DIAGNOSIS_TEXT])
    return out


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

    def search(self, query: str, limit: int = SEARCH_HITS, offset: int = 0) -> tuple[list[dict[str, Any]], int]:
        """Keyword search: a page matches on any of the query's words (case-insensitive, as a
        substring). Pages are ranked by the summed rarity of the words they hold (a word on few
        pages weighs more than one on hundreds), so a rare term isn't buried under routine pages
        that match a common one, and a page holding the query's words as one phrase ranks above a
        page holding them apart. Returns one page of hits (`offset`, `limit`) and the number of
        pages that matched. Each hit has the words it matched and a snippet around the rarest.
        Scanned text has OCR errors, so a word may be misspelled on the page: try synonyms and
        parts of words."""
        words = list(dict.fromkeys(w for w in re.findall(r"[a-z0-9]+", query.lower()) if len(w) >= 2))
        if not words:
            return [], 0
        lows = self._lower_pages()
        on = {w: {n for n, low in lows.items() if w in low} for w in words}
        weight = {w: math.log((len(lows) + 1) / (len(ns) + 0.5)) for w, ns in on.items()}
        # the words in order, as whole-word starts, with or without what's between them (OCR drops spaces)
        phrase = re.compile(r"\b" + r"\W*".join(map(re.escape, words))) if len(words) > 1 else None
        hits = []
        for n, low in lows.items():
            found = [w for w in words if n in on[w]]
            if not found:
                continue
            score = sum(weight[w] for w in found)
            if phrase and len(found) == len(words) and phrase.search(low):
                score += sum(weight.values())  # the words together, as the query has them
            rarest = max(found, key=lambda w: weight[w])
            at = low.index(rarest)
            text = self.pages[n]
            snippet = " ".join(text[max(0, at - SNIPPET): at + SNIPPET].split())
            hits.append({"page": n, "matched": found, "score": score, "snippet": snippet})
        hits.sort(key=lambda h: (-h["score"], h["page"]))
        return hits[offset: offset + limit], len(hits)

    def diagnoses(self) -> list[dict[str, Any]]:
        """The C-file's diagnosis index: its diagnosis lines (what a note puts under "A:",
        "Assessment:", "Impression:", "Diagnosis:", "Dx:", "A/P:", "Problem:" ...), with lines that
        say the same thing up to OCR look-alikes grouped. Each entry has an id (D1, D2, ... in order of first page), the text (its most common
        spelling) and every page it appears on. Scanned text breaks some lines, so an entry may be
        cut off: read the page."""
        if not hasattr(self, "_diagnoses"):
            groups: dict[str, dict[str, Any]] = {}
            for n, text in self.pages.items():
                for line in diagnosis_lines(text):
                    g = groups.setdefault(_ocr_key(line), {"spellings": Counter(), "pages": []})
                    g["spellings"][line] += 1
                    if n not in g["pages"]:
                        g["pages"].append(n)
            ordered = sorted(groups.values(), key=lambda g: g["pages"][0])
            self._diagnoses = [{"id": f"D{i}", "text": g["spellings"].most_common(1)[0][0], "pages": g["pages"]}
                               for i, g in enumerate(ordered, 1)]  # fmt: skip
        return self._diagnoses

    def _lower_pages(self) -> dict[int, str]:
        if not hasattr(self, "_lows"):
            self._lows = {n: t.lower() for n, t in self.pages.items()}
        return self._lows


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
