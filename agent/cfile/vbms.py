"""The simulated VBMS: a case's synthetic C-file as typed documents whose pages
carry one global page number.

Two sources: `pull` builds a persona's small synthetic C-file from its facts (agent/cfile/synth.py);
`from_case` serves an investigation case's scanned C-file (agent/investigation/cases.py: one record
per page, thousands of pages), each page one document typed by its heading (pages that continue
a rating decision or letter are merged into it), so claims prep reads
the same file claims investigation does.

`pull` builds the persona's synthetic C-file (agent/cfile/synth.py) and, once the firm's own
21-22a is filed, that form too: VA files it into the C-file, which is why the C-file is pulled
only after it. Each PDF page's text layer is read, SSNs are stripped right there (so no tool can
return one), and each document is typed in code (`triage`). The documents are concatenated in
order with page offsets, so every page has one number across the whole C-file and a citation is
just `p. N`. Read-only: nothing here changes a C-file.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache
from io import BytesIO

from pypdf import PdfReader

from agent.cfile.extract import FORM_TITLES, DocType, _iso, heading, strip_ssns, titled, triage
from agent.cfile.facts import PriorRep, truth_facts
from agent.cfile.search import rank_pages
from agent.cfile.synth import appointment, build_documents
from agent.personas import get_persona

_US_DATE = re.compile(r"\d{2}/\d{2}/\d{4}")
SEARCH_HITS = 10
# a date as a scanned heading writes it: "March 18, 2019", "30 OCT 2009", "03/18/2019", "2019-03-18"
_HEADING_DATE = re.compile(r"(?i)\b(?:[a-z]{3,9}\.? \d{1,2}, \d{4}|\d{1,2} [a-z]{3,9} \d{4}|\d{1,2}/\d{1,2}/\d{4}|\d{4}-\d{2}-\d{2})\b")
SUBJECT_CHARS = 90


@dataclass(frozen=True)
class Document:
    doc_id: str
    type: DocType
    subject: str
    date: str | None  # YYYY-MM-DD, from the eFolder listing (the subject), when it has one
    first_page: int
    pages: tuple[str, ...]  # text per page, SSNs already stripped

    @property
    def page_numbers(self) -> range:
        return range(self.first_page, self.first_page + len(self.pages))

    def page(self, n: int) -> str:
        if n not in self.page_numbers:  # no wrap-around on a page before this document
            raise KeyError(f"{self.doc_id} has {self.summary()['pages']}, not page {n}")
        return self.pages[n - self.first_page]

    def summary(self) -> dict:
        last = self.first_page + len(self.pages) - 1
        span = f"p. {self.first_page}" if last == self.first_page else f"pp. {self.first_page}-{last}"
        return {"doc_id": self.doc_id, "type": self.type, "subject": self.subject, "date": self.date, "pages": span}


@dataclass(frozen=True)
class CFile:
    docs: tuple[Document, ...]

    @property
    def page_count(self) -> int:
        return sum(len(d.pages) for d in self.docs)

    def doc(self, doc_id: str) -> Document:
        for d in self.docs:
            if d.doc_id == doc_id:
                return d
        raise KeyError(f"no document {doc_id!r}; ids: {', '.join(d.doc_id for d in self.docs)}")

    def owner(self, page: int) -> Document:
        for d in self.docs:
            if page in d.page_numbers:
                return d
        raise KeyError(f"no page {page}; the C-file has pages 1-{self.page_count}")

    def search(self, query: str, limit: int = SEARCH_HITS, offset: int = 0) -> tuple[list[dict], int]:
        """Keyword search over pages, rarest words first (agent/cfile/search.py): one page of hits,
        each with its document, and the number of pages that matched."""
        if not hasattr(self, "_pages"):
            pages = {n: d.page(n) for d in self.docs for n in d.page_numbers}
            object.__setattr__(self, "_pages", pages)
            object.__setattr__(self, "_lows", {n: t.lower() for n, t in pages.items()})
        hits, total = rank_pages(self._pages, self._lows, query, limit, offset)
        return [{"doc_id": self.owner(h["page"]).doc_id, "type": self.owner(h["page"]).type, **h} for h in hits], total


def _pages(pdf: bytes) -> tuple[str, ...]:
    return tuple(strip_ssns(p.extract_text() or "") for p in PdfReader(BytesIO(pdf)).pages)


def _heading_date(text: str) -> str | None:
    for m in _HEADING_DATE.finditer(heading(text)):
        if iso := _iso(m.group().title() if not m.group()[0].isdigit() or " " in m.group() else m.group()):
            return iso
    return None


# A VA decision or letter is prose that runs on until its closing: VA's notice of appeal rights ("If
# you disagree with this decision ..."). A page continues one when it names no title of its own and
# either the decision's last page broke off mid-sentence (by the grammar of the break, see below) or
# the page is that closing notice (a form number the notice names is no title of its own). Any
# other page opens a record of its own (a C-file's records are filed one after another).
RUNS_ON = ("rating_decision", "notification_letter")
_APPEAL_RIGHTS = re.compile(r"^\W*if you disagree with (?:this|our|the) decision", re.IGNORECASE)
_SENTENCE_END = re.compile(r"[.!?:;)\"']\s*$")
# words a sentence doesn't end on: articles, prepositions, conjunctions, auxiliaries
_NO_END = {"a", "an", "the", "of", "to", "in", "on", "at", "by", "for", "with", "from", "and", "or", "but", "that",
           "which", "is", "are", "was", "were", "be", "been", "has", "have", "had", "not", "as", "than", "if"}  # fmt: skip


def continues(text: str, before: Document | None) -> bool:
    """Does the page `text` continue the record `before` (the one the page before it is part of)?"""
    if before is None or before.type not in RUNS_ON:
        return False
    notice = bool(_APPEAL_RIGHTS.match(text.strip()))
    last = re.sub(r"[\s,~`^*_|-]+$", "", before.pages[-1])  # a scan's stray marks aside
    # broke off mid-sentence: the next page goes on in lower case ("is denied."), or the last page
    # ended on a word a sentence can't end on ("The examination of" / "April 17 ...") - not on a
    # signature block or a closing ("Sincerely", "Veterans Service Representative")
    broke_off = not _SENTENCE_END.search(last) and (
        text.strip()[:1].islower() or (last.split() or [""])[-1].lower() in _NO_END)  # fmt: skip
    own = titled(text)
    # a form number in the notice's first lines is no title of its own: the notice names the forms
    if own is not None and not ((notice or text.strip()[:1].islower()) and own in FORM_TITLES):
        return False
    return notice or broke_off


def case_docs(ic) -> tuple[Document, ...]:
    """An investigation case's scanned pages as documents (see `from_case`): a record from its
    titled page through the pages that continue it (`continues`)."""
    docs: list[Document] = []
    for n in sorted(ic.pages):
        text = strip_ssns(ic.pages[n])
        if docs and continues(text, docs[-1]):
            last = docs[-1]
            docs[-1] = Document(last.doc_id, last.type, last.subject, last.date, last.first_page, (*last.pages, text))
            continue
        first = " ".join(heading(text).split("\n")[:2])
        docs.append(Document(f"D{n}", triage(text), " ".join(first.split())[:SUBJECT_CHARS], _heading_date(text), n, (text,)))
    return tuple(docs)


@lru_cache(maxsize=8)
def from_case(case_id: str, firm_rep: tuple[str, str] | None = None) -> CFile:
    """An investigation case's scanned C-file: each record one document (`case_docs`), typed by its heading, its
    subject the heading's first line and its date the heading's first date. `firm_rep`: (name, date
    signed) of the firm's own filed 21-22a, which VA adds at the end."""
    from agent.investigation.cases import load_case

    ic = load_case(case_id)
    docs = list(case_docs(ic))
    if firm_rep:
        name, signed = firm_rep
        v = ic.va.get("veteran", {})
        form_id, lines = appointment(f"{v.get('lastName', '').upper()}, {v.get('firstName', '').upper()}",
                                     PriorRep(name=name, kind="attorney", signed=signed))  # fmt: skip
        n = docs[-1].page_numbers[-1] + 1 if docs else 1  # the page after the last (a record may span pages)
        docs.append(Document(f"D{n}", "poa_form", f"VA {form_id} {name}", signed, n, ("\n".join(lines),)))
    return CFile(tuple(docs))


@lru_cache(maxsize=32)
def pull(persona_id: str, firm_rep: tuple[str, str] | None = None) -> CFile:
    """The persona's C-file. `firm_rep`: (name, date signed) of the firm's own filed 21-22a."""
    persona = get_persona(persona_id)
    facts = truth_facts(persona)
    if firm_rep:
        name, signed = firm_rep
        facts.prior_reps.append(PriorRep(name=name, kind="attorney", signed=signed))
    docs, page = [], 1
    for n, (_, subject, pdf) in enumerate(build_documents(persona, facts), 1):
        pages = _pages(pdf)
        dated = _US_DATE.search(subject)
        docs.append(Document(f"D{n}", triage(pages[0]), strip_ssns(subject), _iso(dated.group()) if dated else None, page, pages))
        page += len(pages)
    return CFile(tuple(docs))
