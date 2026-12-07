"""C-file text helpers: document typing (triage), SSN stripping, and value normalizers.

Claims prep's tools read the simulated VBMS (agent/cfile/vbms.py), which types each document with
`triage` and runs `strip_ssns` on every page at ingest, so an SSN never reaches a context or a
trace. The normalizers (`_iso`, `_pct`, `_outcome`, `_form_id`, `_branch`, `_ym`) turn the values a
model writes into the typed facts' shapes (agent/claims_prep/facts.py); `verify` reads
`_DISCHARGES` to find a discharge on a page.
"""

from __future__ import annotations

import re
from datetime import datetime
from typing import Literal

DocType = Literal[
    "dd214", "dd215", "rating_decision", "notification_letter", "claim_form", "poa_form", "other"
]

_TRIAGE = [
    ("dd214", re.compile(r"certificate of release|dd form 214|dd 214", re.IGNORECASE)),
    # Letters mention "the rating decision", so they are checked before rating decisions.
    (
        "notification_letter",
        re.compile(r"we\s*made\s*a\s*decision|date\s*of\s*this\s*letter|notification\s*letter", re.IGNORECASE),
    ),
    ("rating_decision", re.compile(r"rating decision", re.IGNORECASE)),
    (
        "poa_form",
        re.compile(r"21-22a?\b.*appointment|appointment of .* representative", re.IGNORECASE),
    ),
    (
        "claim_form",
        re.compile(
            r"21-526|21-0995|20-0995|20-0996|10182|application for disability", re.IGNORECASE
        ),
    ),
]


# Separators between SSN digit groups: spaces and newlines (pypdf splits table cells onto their
# own lines), hyphens and dashes, dots.
_SEP = r"[\s\-\u2010-\u2015\u2212.]*"
_SEP1 = r"[\s\-\u2010-\u2015\u2212.]+"
# 3-2-4 with a separator at both breaks, or nine digits run together; a ZIP+4 (94305-1234) is 5-4.
_SSN = re.compile(rf"(?<!\d)(\d{{3}}{_SEP1}\d{{2}}{_SEP1}\d{{4}}|\d{{9}})(?!\d)")
# Next to a label any 9 digits are an SSN, however they are split (even one digit per line). The
# digits must start right after the label, so a masked SSN's neighbouring field (a DOB) stays.
_SSN_LABEL = re.compile(r"\bSSN\b|\bsocial\s+security\b|\bsoc\.?\s*sec\b", re.IGNORECASE)
# No dots here: "DOB 1985.04.07\n2." must not read as nine digits.
_LSEP = r"[\s\-\u2010-\u2015\u2212]*"
_SSN_AFTER_LABEL = re.compile(rf"[^\d]{{0,24}}?(\d(?:{_LSEP}\d){{8}})(?!\d)")


def _starts_with_date(digits: str) -> bool:
    """19850407 + the next field's digit is a DOB, not an SSN."""
    try:
        return 1900 <= int(digits[:4]) <= 2100 and bool(datetime.strptime(digits[:8], "%Y%m%d"))
    except ValueError:
        return False


def strip_ssns(text: str) -> str:
    """Hide SSNs (123-45-6789, 123 45 6789, 123.45.6789, 123456789, split across lines). Dates stay
    (8-digit 19850407, 2021-03-04): they don't have the 3/2/4 shape.

    Both passes read the original text: the replacement says "SSN", and a pass over the output
    would treat it as a label and mask the next field (the DOB)."""
    spans = [m.span() for m in _SSN.finditer(text)]
    for label in _SSN_LABEL.finditer(text):
        m = _SSN_AFTER_LABEL.match(text, label.end())
        if m and m.start(1) - label.end() <= 24 + 3 and not _starts_with_date(re.sub(r"\D", "", m.group(1))):
            spans.append(m.span(1))
    out, pos = [], 0
    for a, b in sorted(spans):
        if a < pos:  # overlapping matches of the same number
            pos = max(pos, b)
            continue
        out += [text[pos:a], "[SSN removed]"]
        pos = b
    return "".join(out) + text[pos:]


# A document names itself in its heading (its first lines): a heading match decides first, so a
# rating decision that lists "DD Form 214" among its evidence, or a letter that mentions a 21-526EZ,
# keeps its own type. Headings are matched after OCR folding (`ocr_fold`), so a scan's "C0RRECTION",
# "8RANCH" or "DECISI0N" still reads. A DD-215 corrects a DD-214, so it is checked first.
_HEADINGS: list[tuple[str, tuple[str, ...]]] = [
    ("dd215", ("correction to dd form 214", "dd form 215", "dd 215")),
    ("dd214", ("certificate of release or discharge", "dd form 214", "dd 214")),
    ("notification_letter", ("notification letter", "date of this letter", "we made a decision")),
    # a higher-level review's decision is VA's decision on the issues it reviewed, as a rating decision is
    ("rating_decision", ("rating decision", "higher-level review decision", "higher level review decision")),
    ("poa_form", ("appointment of veterans service organization", "appointment of individual",
                  "appointment of attorney", "claimant's representative", "21-22a", "21-22")),
    ("claim_form", ("21-526", "21-0995", "20-0995", "20-0996", "10182", "application for disability")),
]  # fmt: skip
HEADING_LINES = 8  # a letterhead can run to several lines before the title and date
# A form's number is its title only at the very top: further down, a letter or an agreement may name
# the 21-22a or the 526EZ it is about.
TITLE_LINES = 2
FORM_TITLES = ("poa_form", "claim_form")
# Without a heading match, the body: a form (a claim form, a 21-22a, a DD-214) always names itself in
# its heading, so a body that only mentions one ("DD Form 214" in a decision's evidence list) is not it.
_BODY = [t for t in _TRIAGE if t[0] not in ("claim_form", "poa_form", "dd214")]
_OCR_FOLD = str.maketrans({c: "o" for c in "aoec0"} | {c: "l" for c in "tfli1j|"} | {c: "b" for c in "bh8"}
                          | {"5": "s", "v": "u"})  # fmt: skip


def ocr_fold(text: str) -> str:
    """Text with OCR look-alikes in one class and whitespace collapsed, for matching scanned words
    (the same classes as the diagnosis index: agent/investigation/cases.py)."""
    low = " ".join(text.lower().replace("rn", "m").replace("vv", "w").split())
    return low.translate(_OCR_FOLD)


_FOLDED = [(t, tuple(ocr_fold(p) for p in phrases)) for t, phrases in _HEADINGS]


_SALUTATION = re.compile(r"^(?:dear|to whom)\b", re.IGNORECASE)


def heading(text: str, n: int = HEADING_LINES) -> str:
    """A document's first `n` lines, up to a letter's salutation ("Dear Mr. Doe:"): the body after
    it may name forms the letter is only about."""
    lines = []
    for line in (raw.strip() for raw in text.splitlines()):
        if not line:
            continue
        if _SALUTATION.match(line) or len(lines) == n:
            break
        lines.append(line)
    return "\n".join(lines)


def titled(text: str) -> DocType | None:
    """The type a document's heading names: the heading phrase that comes first (a title precedes
    what the document goes on to mention); None when the heading names none."""
    heads = {n: ocr_fold(heading(text, n)) for n in {TITLE_LINES, HEADING_LINES}}
    found = [(m.start(), i, doc_type) for i, (doc_type, phrases) in enumerate(_FOLDED) for p in phrases
             if (m := re.search(rf"(?<![a-z0-9]){re.escape(p)}(?![a-z0-9])",
                                heads[TITLE_LINES if doc_type in FORM_TITLES else HEADING_LINES]))]
    return min(found)[2] if found else None  # type: ignore[return-value]


def triage(text: str) -> DocType:
    """The document's type: what its heading names (`titled`), else the body's patterns."""
    if named := titled(text):
        return named
    body = text[:1500]
    for doc_type, pattern in _BODY:
        if pattern.search(body):
            return doc_type  # type: ignore[return-value]
    return "other"


_DATE_FORMATS = (
    "%m/%d/%Y", "%m/%d/%y", "%m-%d-%Y", "%Y/%m/%d", "%B %d, %Y", "%b %d, %Y", "%b. %d, %Y",
    "%B %d %Y", "%d %B %Y", "%d %b %Y", "%Y%m%d", "%Y-%m-%d",
)  # fmt: skip


def _iso(text: str) -> str | None:
    text = text.strip().rstrip(".")
    # ISO dates with a time part ("2021-03-04T00:00:00", "2021-03-04 00:00:00Z"): models and
    # JSON tooling write these, and a decision without a date has no appeal deadline.
    m = re.match(r"(\d{4}-\d{2}-\d{2})(?:[T ]\d{1,2}:\d{2}\S*)?$", text)
    if m:
        text = m.group(1)
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt).date().isoformat()
        except ValueError:
            continue
    return None


def _pct(v):  # "70%", "70 percent", 70.0 -> 70
    if isinstance(v, str):
        m = re.search(r"\d+", v)
        return int(m.group()) if m else None
    if isinstance(v, float):
        return round(v)
    return v


def _outcome(v):
    """Decision words as rating decisions write them. An increase is a grant (of a higher rating);
    "continued" / "confirmed" means no change, which is appealable like a denial."""
    if not isinstance(v, str):
        return v
    low = v.strip().strip(".").lower()
    for word, outcome in (("defer", "deferred"), ("den", "denied"), ("continu", "denied"),
                          ("confirm", "denied"), ("grant", "granted"), ("increas", "granted"),
                          ("establish", "granted")):  # fmt: skip
        if re.search(rf"\b{word}", low):
            return outcome
    return low  # not an outcome: the Issue schema then refuses the fact


def _form_id(v):
    """ "VA Form 21-526EZ", "21-526EZ", "526 EZ" -> "526EZ", so a decided filing matches its form."""
    if not isinstance(v, str):
        return v
    return re.sub(r"^(va\s*)?(form\s*)?(21|20)\s*-\s*", "", v.strip(), flags=re.IGNORECASE).replace(" ", "").upper() or None


def _branch(v: str) -> str | None:
    low = re.sub(r"^(?:u\.?s\.?|united states)\s+", "", v.strip().lower())
    low = {"marines": "marine corps", "usmc": "marine corps", "usaf": "air force"}.get(low, low)
    return low or None


def _ym(v: str) -> str | None:
    """Service dates are YYYY-MM; models also write full dates, YYYYMM, 06/2004 or June 2004."""
    v = v.strip()
    if re.fullmatch(r"\d{4}-\d{2}", v):
        return v
    if re.fullmatch(r"\d{6}", v):
        return f"{v[:4]}-{v[4:]}"
    for fmt in ("%m/%Y", "%B %Y", "%b %Y"):
        try:
            return datetime.strptime(v, fmt).strftime("%Y-%m")
        except ValueError:
            continue
    iso = _iso(v)
    return iso[:7] if iso else None


_DISCHARGES = [("OTHER THAN HONORABLE", "oth"), ("BAD CONDUCT", "bad_conduct"), ("DISHONORABLE", "dishonorable"),
               ("GENERAL", "general"), ("UNDER HONORABLE", "general"), ("UNCHARACTERIZED", "uncharacterized"),
               ("HONORABLE", "honorable")]  # fmt: skip
