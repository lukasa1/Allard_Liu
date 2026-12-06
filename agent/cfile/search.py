"""Keyword search over a C-file's pages, shared by claims prep (agent/cfile/vbms.py) and claims
investigation (agent/investigation/cases.py).

A page matches on any of the query's words (case-insensitive, as a substring). Pages are ranked by
the summed rarity of the words they hold (a word on few pages weighs more than one on hundreds), so
a rare term isn't buried under routine pages that match a common one, and a page holding the
query's words as one phrase ranks above a page holding them apart. Each hit has the words it
matched and a snippet around the rarest. Scanned text has OCR errors, so a word may be misspelled
on the page: callers tell the model to try synonyms and parts of words.
"""

from __future__ import annotations

import math
import re
from typing import Any


def rank_pages(pages: dict[int, str], lows: dict[int, str], query: str, limit: int, offset: int = 0,
               snippet: int = 90) -> tuple[list[dict[str, Any]], int]:  # fmt: skip
    """One page of hits (`offset`, `limit`) and the number of pages that matched. `lows` is
    `pages` lowercased (callers keep it, so a long C-file is lowercased once)."""
    words = list(dict.fromkeys(w for w in re.findall(r"[a-z0-9]+", query.lower()) if len(w) >= 2))
    if not words:
        return [], 0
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
        text = pages[n]
        hits.append({"page": n, "matched": found, "score": score,
                     "snippet": " ".join(text[max(0, at - snippet): at + snippet].split())})  # fmt: skip
    hits.sort(key=lambda h: (-h["score"], h["page"]))
    return hits[offset: offset + limit], len(hits)
