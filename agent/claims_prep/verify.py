"""`verify`: code checks every face-note line against the C-file pages its facts cite.

A line passes when it has source facts and each one holds:
  path          the fact's cited page shows its key values (`missing`)
  case:<field>  the firm's own record exists (the fee agreement's terms, the ITF date)
  none:<type>:<kind>  "nothing found" holds: every document of that type has a fact of that kind
                recorded from it (so a DD-214 in the file fails a "DOB: (unknown)" line)
Separator lines have no sources and are skipped.

Matching normalizes first: dates in every way documents write them (ISO, MM/DD/YYYY, YYYYMMDD,
"March 14, 2024"), service months (YYYY-MM, YYYYMM, MM/YYYY), percentages ("10%", "10 percent")
and condition names (`normalize_condition` and its synonyms). A rating is matched to its
condition: the first percentage after the condition's name must be the fact's. Values are
anchored to their labels (a DOB after "date of birth", a decision's date after "decision date"
and its filing after "received", a letter's date after "date of this letter"), a service period
must match as one (the DD-214's branch field and its entry and separation dates, or one narrative
"{branch} from {start} to {end}"), the MOS and a representative's name must be the whole field
value, and a decision must list every condition the page decides.

`coverage` catches what a line check can't, omissions: every DD-214 needs a service period, a
discharge (if it shows one) and a MOS (if its specialty is filled in), every rating decision a
decision, every letter a letter fact and every appointment form a representative fact recorded
from it; every claim form is a decision's filing or a pending filing; every condition on the
newest code sheet's SERVICE CONNECTED list has a rated_condition; the combined rating and the
rated conditions cite the newest rating decision (or its letter); no fact is left unlinked.
Its items come back as lines numbered after the note's, like any other failure.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from functools import lru_cache

from agent.cfile.extract import _DISCHARGES, ocr_fold
from agent.cfile.facenote import FaceNote
from agent.cfile.vbms import CFile, _heading_date
from agent.claims_prep.facts import Fact, unlinked
from agent.intake.conditions import SYNONYMS, normalize_condition

_PCT = re.compile(r"(\d{1,3})\s*(?:%|percent)")
_OUTCOME = re.compile(r"\b(?:granted|increased|established|denied|continued|confirmed|deferred)\b")
_OUTCOMES = {"granted": "granted", "increased": "granted", "established": "granted", "denied": "denied",
             "continued": "denied", "confirmed": "denied", "deferred": "deferred"}  # fmt: skip


@dataclass(frozen=True)
class Failure:
    line: int
    text: str
    problem: str

    def __str__(self) -> str:
        return f"line {self.line} {self.text.strip()!r}: {self.problem}"


def _norm(text: str) -> str:
    return " ".join(text.lower().split())


# The words a check reads as labels or outcomes. A scan misreads letters ("SPEClALTY", "conncction",
# "DECISI0N", "8RANCH"), so before any check a page's words that match one of these up to OCR
# look-alikes (agent/cfile/extract.ocr_fold) are written as the label; values are left as they are.
LABEL_PHRASES = ("date of birth", "primary specialty", "specialty", "branch", "component", "entered", "active duty",
                 "separation date", "character of service", "service connection", "service connected", "combined",
                 "evaluation", "percent", "representative", "organization", "received", "rating decision",
                 "decision", "granted", "denied", "increased", "continued", "deferred", "honorable", "general",
                 "dishonorable", "other than honorable", "under honorable conditions", "bad conduct", "correction",
                 "corrected", "date signed", "revoked", "revocation", "attorney", "agent", "letter")  # fmt: skip
_LABEL_WORDS = [tuple(p.split()) for p in LABEL_PHRASES]


# A scan reads a letter as the digit it looks like ("0RDER", "PERI0D", "8OARD", "5ERVICE"). In a
# word of letters and such digits only, with at least three letters (so a code like "88M", "A1Q" or
# "E04" stays as it is, and a number run into a word, "10percent", too), each digit is read back as
# its letter ("FR0M" is "FROM").
_DIGIT_LETTER = str.maketrans({"0": "o", "1": "l", "5": "s", "8": "b"})
_MISREAD_WORD = re.compile(r"(?<![a-z0-9])(?![0158]{2})(?![0158]+percent)(?=[a-z0158]*[0158])(?=(?:[0158]*[a-z]){3})[a-z0158]+(?![a-z0-9])")


# A scan splits a word ("SEPAR ATION", "CHARAC TER"): two neighbouring words that make one of
# the label words, six letters or more, are read as it. The pair must spell it but for a digit read
# for its letter or an l for an i ("SEPAR AT1ON", "SERV lCE"): OCR look-alikes are too loose here
# ("or write" folds to "letter").
_SPLIT_WORDS = {ocr_fold(w): w for p in LABEL_PHRASES for w in p.split() if len(w) >= 6}


_NEAR_EXACT = str.maketrans({"0": "o", "1": "i", "l": "i", "5": "s", "8": "b"})  # a digit for its letter, l for i


def _rejoin(page: str) -> str:
    tokens = list(re.finditer(r"[a-z0-9]+", page))
    out, pos, i = [], 0, 0
    while i < len(tokens) - 1:
        a, b = tokens[i], tokens[i + 1]
        joined = a.group() + b.group()
        word = _SPLIT_WORDS.get(ocr_fold(joined)) if page[a.end():b.start()] == " " else None
        word = word if word and joined.translate(_NEAR_EXACT) == word.translate(_NEAR_EXACT) else None
        if word:
            out += [page[pos:a.start()], word]
            pos, i = b.end(), i + 2
        else:
            i += 1
    return "".join(out) + page[pos:] if out else page


@lru_cache(maxsize=4096)
def repair(page: str) -> str:
    """`page` (normalized) with letters a scan read as digits written back as letters, and
    OCR-misread label words written as the label."""
    page = _MISREAD_WORD.sub(lambda m: m.group().translate(_DIGIT_LETTER), page)
    page = _rejoin(page)
    tokens = list(re.finditer(r"[a-z0-9]+", page))
    folded = [ocr_fold(t.group()) for t in tokens]
    fixes: dict[int, str] = {}
    for words in _LABEL_WORDS:
        want = [ocr_fold(w) for w in words]
        k = len(words)
        for i in range(len(tokens) - k + 1):
            if folded[i:i + k] == want:
                for j, w in enumerate(words):
                    if tokens[i + j].group() != w:
                        fixes[i + j] = w
    if not fixes:
        return page
    out, pos = [], 0
    for i in sorted(fixes):
        out += [page[pos:tokens[i].start()], fixes[i]]
        pos = tokens[i].end()
    return "".join(out) + page[pos:]


def date_forms(iso: str) -> list[str]:
    d = date.fromisoformat(iso)
    month = d.strftime("%B").lower()
    return [iso, f"{d.month:02d}/{d.day:02d}/{d.year}", f"{d.month}/{d.day}/{d.year}", d.strftime("%Y%m%d"),
            f"{month} {d.day}, {d.year}", f"{month} {d.day} {d.year}", f"{month[:3]} {d.day}, {d.year}",
            f"{d.day} {month} {d.year}", f"{d.day:02d} {month[:3]} {d.year}", f"{d.day} {month[:3]} {d.year}",
            f"{d.year} {d.month:02d} {d.day:02d}"]  # fmt: skip


def month_forms(ym: str) -> list[str]:
    year, month = ym.split("-")
    name = date(int(year), int(month), 1).strftime("%B").lower()
    return [ym, f"{year}{month}", f"{month}/{year}", f"{name} {year}", f"{year} {month}"]


def _found(page: str, form: str, after: str = "", label: str = "") -> bool:
    """`form` as a whole token: 1/2/2004 is not inside 11/2/2004, nor 06/2004 inside 12/06/2004.
    With `label` (a regex), only right after it."""
    return re.search(rf"{label}(?<![\d/]){re.escape(form)}{after}(?![\d/])", page) is not None


def _has_date(page: str, iso: str, label: str = "") -> bool:
    return any(_found(page, f, label=label) for f in date_forms(iso))


def _day_after(form: str) -> str:
    """YYYYMM may run on into a day (the DD-214's YYYYMMDD), and "YYYY MM" into " DD"."""
    return r"(?:\d\d)?" if form.isdigit() else r"(?: \d\d)?" if re.fullmatch(r"\d{4} \d{2}", form) else ""


def _has_month(page: str, ym: str, label: str = "") -> bool:
    return any(_found(page, f, _day_after(f), label) for f in month_forms(ym))


# The labels a value must follow (a DOB is not just any date on the DD-214). `[^:\d]{0,40}:?\s*`
# skips the rest of the label: "date entered active duty this period (yyyymmdd): 20040601".
def _label(*names: str) -> str:
    """A label's words may run together on a scan ("DATE OFSEPARATION")."""
    return rf"(?:{'|'.join(n.replace(' ', r'\s*') for n in names)})[^:\d]{{0,40}}:?\s*"


_DOB = _label("date of birth", r"\bdob", r"\bborn(?: on)?")
_START = _label("entered", r"\bfrom")
_END = _label("separation date", "released", r"\bto", r"\bthrough")
_DECISION_DATE = _label("decision date", "rating decision", "review decision")  # a heading "RATING DECISION March 18, 2019" too
_RECEIVED = _label("received")
_LETTER_DATE = _label("date of this letter", r"\bletter dated")
_DECIDED = re.compile(rf"service connection for (.+?) is {_OUTCOME.pattern}")
# A label's value runs to the next numbered DD-214 block ("12a. ") or the next label of the form.
_NEXT = r"(?=\s+\d{1,2}[a-z]?\.\s|\s+(?:type of|date|revocation|veteran)\b|\s*$)"


# What a scan confuses in a value: a letter and the digit it looks like (O/0, l/I/1, S/5, B/8, with l
# and I one stroke, so taken as one), "rn" and "m", "vv" and "w". No other two letters are confused (a
# value's 11B is not 11H, Allen is not Ellen), unlike the label words verify repairs against a known
# vocabulary (`repair`).
VALUE_LOOKALIKES = [set("o0"), set("li1"), set("s5"), set("b8")]


def ocr_literal(value: str) -> str:
    """A regex for `value` (normalized) as a scan may show it: a letter as the digit it looks like
    and back ("0perator" for "operator", "rn" for "m"), with a space optional (a scan runs words
    together: "ofservice") and one between letters allowed (it splits one: "opera tor")."""
    out = []
    for i, ch in enumerate(value):
        cls = next((c for c in VALUE_LOOKALIKES if ch in c), None)
        if i and ch != " " and value[i - 1] != " ":
            out.append(r"\s?")  # or splits one ("OPERA TOR")
        if ch == " ":
            out.append(r"\s*")
        elif ch == "m":
            out.append("(?:m|rn)")
        elif ch == "w":
            out.append("(?:w|vv)")
        else:
            out.append("[" + re.escape("".join(sorted(cls))) + "]" if cls else re.escape(ch))
    return "".join(out)


def _field_is(page: str, label: str, value: str) -> bool:
    """`value` is the whole value after `label`, or one whole entry of a list ("; " or " // "): the
    MOS is "88m motor transport operator", not "88m"; the representative "alan smith", not "smith".
    The value may show OCR look-alikes (`ocr_literal`)."""
    sep = r"\s*(?:;|//)\s*"
    # a DD-214's item 11 may add the time in the specialty after the title ("- 7 yrs 9 mos")
    tail = r"(?:\s+-\s+\d+\s+yrs?\b[^:;/]*?)?"
    head = rf"{label}(?:[^:]{{0,20}}:|\b[ \t]*)\s*"  # with a colon or, on a scanned form, without
    junk = r"(?:\s*[^\w\s;/:]{1,2})?"  # a scan's stray marks after the value ("CLERK '", "CLERK ~")
    return re.search(rf"{head}(?:[^:;/]*{sep})*{ocr_literal(value)}{tail}{junk}(?:{sep}|[.,;]?{_NEXT})", page) is not None


_GLUED = r"(?:(?<![a-z])|(?<=\bfor)|(?<=\bof)|(?<=\band)|(?<=\bthe))"


def mentions(page: str, condition: str) -> list[int]:
    """Where the page names the condition (its canonical name or a synonym), as end offsets."""
    canon = normalize_condition(condition)
    phrases = {canon, condition.lower(), *(p for p in SYNONYMS.get(canon, []) if len(p) > 3)}
    # a scan may run the name into the word before it ("service connection forleft wrist")
    return [m.end() for p in phrases for m in re.finditer(rf"{_GLUED}{re.escape(p)}(?![a-z])", page)]


_CLAUSE_END = re.compile(r"[.;](?=\s|$)|\(diagnostic code")


def _window(page: str, at: int, window: int) -> int:
    """Where a value after a condition's name may be: `window` characters, or on to the end of its
    sentence when VA's long name ("left knee strain with limitation of flexion is granted with an
    evaluation of 10 percent") runs past it; never into the next sentence (another issue's)."""
    m = _CLAUSE_END.search(page, at)
    end = m.start() if m else len(page)
    return min(max(at + window, end), at + 4 * window) if m and end > at + window else min(at + window, end)


def _pct_after(page: str, at: int, window: int = 80) -> int | None:
    m = _PCT.search(page, at, _window(page, at, window))
    return int(m.group(1)) if m else None


def _outcome_after(page: str, at: int, window: int = 40) -> str | None:
    m = _OUTCOME.search(page, at, _window(page, at, window))
    return _OUTCOMES[m.group()] if m else None


def discharges(page: str) -> set[str]:
    """The characters of discharge a page states; a longer phrase hides the shorter one inside it
    ("other than honorable" is not also "honorable")."""
    # a scan may split or join the words ("HONOR ABLE", "UNDERHONORABLE CONDITIONS"): compared without spaces
    text, found = re.sub(r"\s+", "", page.upper()), set()
    for phrase, code in _DISCHARGES:
        if (bare := phrase.replace(" ", "")) in text:
            found.add(code)
            text = text.replace(bare, " ")
    return found


def _month_re(ym: str) -> str:
    return "(?:" + "|".join(rf"(?<![\d/]){re.escape(f)}{_day_after(f)}(?![\d/])" for f in month_forms(ym)) + ")"


_ENTERED = re.compile(r"\bentered\s*(?:active\s*duty|ad)(?:\b|this)")  # a scan may run the label's words together
BRANCH_ABBREVIATIONS = {"army": ["usa"], "navy": ["usn"], "air force": ["usaf"], "marine corps": ["usmc"],
                        "coast guard": ["uscg"], "space force": ["ussf"]}  # fmt: skip
_COMPONENT = r"active(?: duty)?|reserves?|(?:national )?guard"
# The DD-214 branch field's component abbreviations ("ARMY/RA", "NAVY/USNR", "AIR FORCE/ANGUS"), by
# prefix: the Guard, the reserves, else the regular (active) forces.
_GUARD = ("arng", "ang")
_RESERVE = ("usar", "usnr", "usmcr", "usafr", "uscgr", "afres", "usafres", "ar")
_ACTIVE = ("ra", "usa", "usn", "usaf", "regaf", "usmc", "uscg", "ussf", "regular")


def _component(text: str | None) -> str | None:
    """The component a branch field shows, in words ("active duty", "reserve", "national guard") or
    as an abbreviation; None when it shows none."""
    m = re.search(rf"\b(?:{_COMPONENT})\b", text or "")
    if m:
        return next(c for c in ("active", "reserve", "guard") if c in m.group())
    for token in re.findall(r"[a-z]+", text or ""):
        if token.startswith(_GUARD):
            return "guard"
        if token in _RESERVE or token.startswith(_RESERVE[:-1]):
            return "reserve"
        if token in _ACTIVE:
            return "active"
    return None


def _period_gaps(page: str, branch: str, component: str, start: str, end: str | None,
                 corrected: bool = False) -> list[str]:  # fmt: skip
    """A service period as one: on a DD-214 (one period a form) its branch field, which must show
    the component too, and its labeled dates; anywhere else one "{branch} from {start} to {end}",
    so a narrative listing two periods can't lend one period's dates to the other, or merge them
    (a component it names, "Navy Reserve from ...", must be the fact's)."""
    b = re.escape(branch.lower())
    if _ENTERED.search(page):  # a DD-214: its labeled fields
        # the branch field may give the service's abbreviation ("USN/USNR", "USMC/USMCR")
        b = "(?:" + "|".join(ocr_literal(x) for x in [branch.lower(), *BRANCH_ABBREVIATIONS.get(branch.lower(), [])]) + ")"
        # "branch" may run on from the label's "and" ("COMPONENT ANDBRANCH")
        field = re.search(rf"branch\b[^:\w]{{0,5}}:?\s*(?:u\.?s\.?\s+)?{b}\b(.*?){_NEXT}", page)
        out = [] if field else [f"{branch} as the branch"]
        # a DD-214 releases from active duty: a branch field with no component reads as active
        if field and (_component(field.group(1)) or "active") != component:
            out.append(f"{component} as the component in the branch field")
        if not _has_month(page, start, _START):
            out.append(f"{start} as the entry date")
        if end and not _has_month(page, end, _END):
            out.append(f"{end} as the separation date")
        if not end and not corrected and "separation date" in page:
            out.append("no separation date (the page has one: record `end`)")
        return out
    to = r"\s+(?:to|through|-)\s+"
    tail = f"{to}{_month_re(end)}" if end else rf"(?!{to})"
    m = re.search(rf"(?<![a-z]){b}(?:\s+({_COMPONENT}))?\s+from\s+{_month_re(start)}{tail}", page)
    if m:
        return [] if m.group(1) is None or _component(m.group(1)) == component else [f"{component} as the component"]
    return [f"{branch} from {start} to {end or '(no end)'} as one period"]


def _rated(page: str, condition: str, pct: int) -> bool:
    return any(_pct_after(page, at) == pct for at in mentions(page, condition))


def corrected_end(f: Fact, page_text: str) -> list[str]:
    """A service period's separation date on the DD-215 its `end_cite` names: the page must be a
    correction and show the date."""
    page = repair(_norm(page_text))
    out = [] if "correction" in page or "corrected" in page else ["a correction (a DD-215)"]
    if not f.end or not _has_month(page, f.end):
        out.append(f"{f.end} as the corrected separation date")
    return out


_APPEAL_NOTICE = re.compile(r"\bif you disagree with (?:this|our|the) decision", re.IGNORECASE)


def cited(cfile: CFile, page: int) -> str:
    """The text a cite to `page` stands on: that page and the rest of its document (a decision's
    issues or its combined evaluation may run on to a continuation page), up to VA's appeal notice,
    which closes a decision and names forms (20-0995, 20-0996, 10182) the decision wasn't on."""
    doc = cfile.owner(page)
    text = "\n".join(doc.page(n) for n in doc.page_numbers if n >= page)
    m = _APPEAL_NOTICE.search(text)
    return text[: m.start()] if m else text


def missing(f: Fact, page_text: str) -> list[str]:
    """The fact's key values its cited page doesn't show (empty: the cite holds)."""
    page, out = repair(_norm(page_text)), []

    def need(ok: bool, what: str) -> None:
        if not ok:
            out.append(what)

    if f.kind == "dob":
        need(_has_date(page, f.dob, _DOB), f"{f.dob} as the date of birth")
    elif f.kind == "service_period":
        # a corrected separation date is checked on its DD-215 (`corrected_end`), not here
        out += _period_gaps(page, f.branch, f.component, f.start, None if f.end_cite else f.end,
                            corrected=bool(f.end_cite))  # fmt: skip
    elif f.kind == "discharge":
        need(f.character in discharges(page), f"discharge {f.character}")
        need(_has_month(page, f.period_start, _START), f"the period starting {f.period_start}")
    elif f.kind == "mos":
        labeled = "specialty" in page
        need(_field_is(page, "specialty", _norm(f.mos)) if labeled else bool(re.search(rf"(?<![a-z0-9]){ocr_literal(_norm(f.mos))}(?![a-z0-9])", page)),
             f"{f.mos} as the whole MOS (code and title)")  # fmt: skip
    elif f.kind == "rated_condition":
        need(_rated(page, f.condition, f.pct), f"{f.condition} {f.pct}%")
    elif f.kind == "combined_rating":
        need(any(_pct_after(page, m.end(), 40) == f.pct for m in re.finditer("combined", page)),
             f"combined rating {f.pct}%")  # fmt: skip
    elif f.kind == "decision":
        need(_has_date(page, f.date, _DECISION_DATE), f"{f.date} as the decision date")
        if f.form:
            need(f.form.lower() in page, f"form {f.form}")
        if f.filed:
            need(_has_date(page, f.filed, _RECEIVED), f"{f.filed} as the date the form was received")
        listed = {i.condition for i in f.issues}
        for decided in _DECIDED.findall(page):
            need(normalize_condition(decided) in listed, f"every decided issue (record {decided!r} too)")
        for issue in f.issues:
            at = mentions(page, issue.condition)
            need(any(_outcome_after(page, a) == issue.outcome for a in at), f"{issue.condition} {issue.outcome}")
            if issue.outcome == "granted" and issue.pct is not None:
                need(_rated(page, issue.condition, issue.pct), f"{issue.condition} {issue.pct}%")
    elif f.kind == "notification_letter":
        # labeled, or the date a letter (one with a salutation) carries at its head: the heading's first date
        letter = re.search(r"^\s*(?:dear|to whom)\b", page_text, re.IGNORECASE | re.MULTILINE) is not None
        dated = _has_date(page, f.date, _LETTER_DATE) or (letter and _heading_date(page_text) == f.date)
        need(dated, f"{f.date} as the letter's date")
        need(_has_date(page, f.decision_date, _DECISION_DATE), f"{f.decision_date} as the decision's date")
    elif f.kind == "prior_representative":
        labeled = "representative:" in page
        # the name as the scan prints it ("TEXA5 VETERANS ALLIANCE") is on the page: look-alikes allowed
        whole = re.search(rf"(?<![a-z0-9]){ocr_literal(_norm(f.name))}(?![a-z0-9])", page) is not None
        need(_field_is(page, "representative", _norm(f.name)) if labeled else whole,
             f"{f.name} as the whole representative name")  # fmt: skip
        typed = {"vso": "organization" in page, "agent": "agent" in page,
                 "attorney": "attorney" in page and "organization" not in page}  # fmt: skip
        need(typed[f.rep_type], f"a {f.rep_type}")
        if f.signed:
            need(_has_date(page, f.signed), f"signed {f.signed}")
        if f.revoked:
            need(_has_date(page, f.revoked) and "revok" in page, f"revoked {f.revoked}")
        else:
            need("revok" not in page, "no revocation details (the page has them: record `revoked`)")
    elif f.kind == "pending_filing":
        need(f.form.lower() in page, f.form)
        need(_has_date(page, f.filed), f"filed {f.filed}")
        for c in f.conditions:
            need(bool(mentions(page, c)), c)
    return out


_NEEDS = {"dd214": "service_period", "rating_decision": "decision", "notification_letter": "notification_letter",
          "poa_form": "prior_representative"}  # the firm's own 21-22a too
CORRECTION = "corrected end"  # what a DD-215 needs: a service period whose end_cite names it
_SPECIALTY = re.compile(r"specialty[^:]{0,20}:\s*(?!\d{1,2}[a-z]?\.\s)[a-z0-9]")
_SC_LIST = re.compile(r"(?<!not )\bservice connected:\s*(.*?)(?=\s+(?:not service connected|combined)\b|$)")


def _needs(d) -> set[str]:
    """The fact kinds a document needs recorded from it."""
    text = repair(_norm(" ".join(d.pages)))
    out = {_NEEDS[d.type]} if d.type in _NEEDS else set()
    if d.type == "dd214":
        out |= {"discharge"} if discharges(text) else set()
        out |= {"mos"} if _SPECIALTY.search(text) else set()
    return out


def _sc_list(d) -> list[str]:
    """The conditions a rating decision's code sheet lists as service connected."""
    names = []
    for page in (repair(_norm(p)) for p in d.pages):
        for listed in _SC_LIST.findall(page):
            names += [re.sub(r"\s*\d{1,3}\s*(?:%|percent).*$", "", e).strip() for e in listed.split(";")]
    return [normalize_condition(n) for n in names if n]


def _corrects_separation(d) -> bool:
    """A DD-215 that corrects the separation date: it lists DD-214 item 12b (the separation date), or
    says the separation date was in error or is corrected."""
    text = repair(_norm(" ".join(d.pages)))
    return bool(re.search(r"\b12b\b|separation date.{0,80}\b(?:error|correct)|correct.{0,80}separation date", text))


# "Your combined evaluation is 30 percent", "COMBINED RATING: 40%", "COMBINED: 30%" (not an exam's
# "combined range of motion"): "combined" with a percentage in the same sentence
_COMBINED = re.compile(r"\bcombined\b(?!\s+range)[^.%]{0,80}?\d{1,3}\s*(?:%|percent)")


def states_combined(text: str) -> bool:
    return _COMBINED.search(repair(_norm(text))) is not None


def _states_combined(d) -> bool:
    return states_combined(" ".join(d.pages))


def coverage(table: list[Fact], cfile: CFile) -> list[tuple[str, str]]:
    """What the fact table leaves out: [(item, problem)]."""
    kinds: dict[str, set[str]] = {}
    for f in table:
        kinds.setdefault(f.cite.doc_id, set()).add(f.kind)
    for f in table:
        if f.kind == "service_period" and f.end_cite:
            kinds.setdefault(f.end_cite.doc_id, set()).add(CORRECTION)
    out = [(f"{d.type} {d.doc_id}", f"no {kind} fact is recorded from it: read it and record it")
           for d in cfile.docs for kind in sorted(_needs(d)) if kind not in kinds.get(d.doc_id, set())]  # fmt: skip
    out += [(f"dd215 {d.doc_id}", "a correction to a DD-214: if it corrects a separation date, record the "
             "service_period's corrected `end` with `end_cite` on this page")
            for d in cfile.docs if d.type == "dd215" and CORRECTION not in kinds.get(d.doc_id, set())
            and _corrects_separation(d)]  # fmt: skip
    filed = {f.filed for f in table if f.kind == "decision"}
    unfiled = "no decision lists it as filed and no pending_filing fact is recorded from it: read it and record it"
    out += [(f"claim_form {d.doc_id}", unfiled) for d in cfile.docs if d.type == "claim_form"
            and d.date not in filed and "pending_filing" not in kinds.get(d.doc_id, set())]  # fmt: skip
    decisions = [d for d in cfile.docs if d.type == "rating_decision"]
    if decisions:
        # the current ratings: the newest decision that states a combined evaluation (a code sheet,
        # or a decision's text); a later decision that only denies something doesn't restate them
        stating = [d for d in decisions if _states_combined(d)]
        newest = max(stating or decisions, key=lambda d: d.date or "")
        combined = [f for f in table if f.kind == "combined_rating"]
        if not combined and stating:  # only denials so far: no decision states a combined evaluation
            out.append(("combined rating", f"no combined_rating fact: record it from {newest.doc_id}'s code sheet"))
        rated = list({f.condition: f for f in table if f.kind == "rated_condition"}.values())
        out += [(f"{c}, rated on the {newest.doc_id} code sheet", f"no rated_condition fact: record it from {newest.doc_id}")
                for c in _sc_list(newest) if c not in {f.condition for f in rated}]  # fmt: skip

        def letters(d) -> set[str]:  # a decision's notification letter may state the same ratings
            return {f.cite.doc_id for f in table if f.kind == "notification_letter" and f.decision_date == d.date}

        for f in combined[-1:]:
            if f.cite.doc_id not in {newest.doc_id} | letters(newest):
                why = f"cites {f.cite.doc_id}, not the newest rating decision {newest.doc_id} ({newest.date}) or its letter"
                out.append((f"fact {f.id}", f"{why}: re-record it from {newest.doc_id}'s code sheet"))
        for f in rated:
            # a condition's current rating: the newest decision that rates it (its code sheet lists
            # every rating; a decision's text, the conditions it decided)
            rating = [d for d in decisions if any(_rated(repair(_norm(p)), f.condition, f.pct) or
                      any(_pct_after(repair(_norm(p)), at) is not None for at in mentions(repair(_norm(p)), f.condition))
                      for p in d.pages)]  # fmt: skip
            latest = max(rating, key=lambda d: d.date or "") if rating else newest
            if f.cite.doc_id not in {latest.doc_id, newest.doc_id} | letters(latest) | letters(newest):
                why = f"cites {f.cite.doc_id}, not the newest rating decision that rates it, {latest.doc_id} ({latest.date})"
                out.append((f"fact {f.id}", f"{why}: re-record it from {latest.doc_id}"))
    return out + [("fact table", f"{u}: record what it links to, or correct it") for u in unlinked(table)]


def check(note: FaceNote, cites: dict[str, Fact], table: list[Fact], cfile: CFile, case: dict[str, bool]) -> list[Failure]:
    """Every failing line of the note, with what to fix."""
    failures, cited_docs = [], {}
    for f in table:
        cited_docs.setdefault(f.cite.doc_id, set()).add(f.kind)
    for n, line in enumerate(note.lines, 1):
        if line.sources is None:
            continue
        if not line.sources:
            failures.append(Failure(n, line.text, "no source fact"))
        for src in line.sources:
            if src.startswith("case:"):
                if not case.get(src[5:]):
                    failures.append(Failure(n, line.text, f"the case file has no {src[5:]} on record"))
            elif src.startswith("none:"):
                doc_type, kind = src[5:].split(":")
                # a decision that states no combined evaluation (it only denies) holds no combined rating
                lacking = [d.doc_id for d in cfile.docs if d.type == doc_type and kind not in cited_docs.get(d.doc_id, set())
                           and (kind != "combined_rating" or _states_combined(d))]  # fmt: skip
                if lacking:
                    failures.append(Failure(n, line.text, f"says nothing was found, but {doc_type} {', '.join(lacking)} "
                                            f"has no {kind} fact recorded from it: read it and record it"))  # fmt: skip
            else:
                f = cites[src]
                gaps = missing(f, cited(cfile, f.cite.page))
                if f.kind == "service_period" and f.end_cite:
                    gaps += [f"(on {f.end_cite}) {g}" for g in corrected_end(f, cfile.owner(f.end_cite.page).page(f.end_cite.page))]
                if gaps:
                    failures.append(Failure(n, line.text, f"fact {f.id} cites {f.cite}, which does not show "
                                            f"{'; '.join(gaps)}: re-record or re-cite fact {f.id}"))  # fmt: skip
    after = len(note.lines)
    return failures + [Failure(after + n, item, problem) for n, (item, problem) in enumerate(coverage(table, cfile), 1)]
