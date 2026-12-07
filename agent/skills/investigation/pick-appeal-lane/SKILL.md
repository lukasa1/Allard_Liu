---
name: pick-appeal-lane
description: For each condition VA already decided, whether to request a decision review and in which lane (supplemental claim, higher-level review, or none). Read before proposing any appeal.
---

# Pick the appeal lane

For each issue in `va_lookup("contestable_issues")`, decide whether to request a review and in
which lane: an issue VA denied, and one it granted with an evaluation (the percent) or an
effective date the record shows is wrong. The veteran's wishes apply here too. Test in this order:

1. **Supplemental claim** (VA Form 20-0995; 38 CFR 3.2501): when the file holds **new and
   relevant evidence**, evidence that wasn't in VA's record when it decided and that addresses the
   reason VA gave for the denial. Evidence that only shows the condition still exists is not
   relevant to a denial made for another reason. A change in law since the decision that now
   presumes the condition service connected for this veteran's service (the PACT Act's
   presumptions, 38 CFR 3.320, from 2022-08-10) is a basis on its own: list the change in law as
   the new evidence. It can be filed at any time, even after the decision became final. List the
   new evidence (what it is and its date).
2. **Higher-level review** (VA Form 20-0996; 38 CFR 3.2500, 3.2601): only when all four hold:
   - the decision notice is dated within one year before today (the date in your context);
   - the decision isn't itself a higher-level review's (one can't be reviewed again that way);
   - there is no new and relevant evidence (otherwise 1 applies: a higher-level review is decided
     on the record as it stood, and takes no new evidence); and
   - on the record VA had when it decided, the decision is wrong (38 CFR 3.2601): the law or the
     facts misapplied (the regulations, the rating schedule, the effective-date rules below), the
     evidence it had not weighed or another conclusion warranted on it (for an evaluation: the
     record shows the criteria of a higher one met), a mistake in writing it up, or VA's duty to
     assist unmet (the review sends that back to be corrected).
3. **No review:** if neither applies, request none for that issue. A grant is reviewed only to
   contest its evaluation or effective date, never to undo it; a grant whose evaluation and
   effective date the record supports gets no review. A rated condition that got worse after the
   decision is a 526EZ INCREASE (`which-conditions` 4), not a review: a review contests what VA
   decided on the evidence of its time. For a grant, "the reason VA gave" in 1 is the reason for
   its evaluation or effective date.

An appeal to the Board (VA Form 10182) is the attorney's choice, never yours: when an issue's
only lane left is the Board, or the veteran asks for the Board, request no 0995/0996 for it and
say so in its finding for the attorney.

File at most one request per lane, listing every issue that belongs in it. Reviews are separate
from the 526EZ: a denied condition never goes on the 526EZ (`which-conditions` 3).

To decide, read the decision itself (its stated reason) and compare it with the record: the
service treatment records VA had, and any evidence dated after the decision (lay statements,
physician opinions).

## Effective dates (38 CFR 3.400)

A grant is effective from the later of the date VA received the claim and the date entitlement
arose, where:
- an intent to file counts as the claim's receipt when the complete claim followed within one
  year of it (3.155(b));
- a claim received within one year after separation dates from the day after separation
  (3.400(b)(2));
- an increase may date from up to one year before the claim, when the record shows the
  worsening then (3.400(o)(2));
- a supplemental claim filed within one year of the decision keeps the earlier claim's date
  (3.2500(h)).
A decision's effective date that these rules put later than the record supports is an error a
higher-level review corrects.
