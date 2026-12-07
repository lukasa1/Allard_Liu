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
2. **Higher-level review** (VA Form 20-0996; 38 CFR 3.2500, 3.2601): only when all three hold:
   - the decision notice is dated within one year before today (the date in your context);
   - there is no new and relevant evidence (otherwise 1 applies: a higher-level review is decided
     on the record as it stood, and takes no new evidence); and
   - the decision has an error you can show from evidence already in VA's record when it decided
     (38 CFR 3.2601): a fact it got wrong or evidence it didn't weigh, a law or regulation it
     didn't apply or misapplied (the rating schedule and the effective-date rules among them), or
     a clerical mistake.
3. **No review:** if neither applies, request none for that issue. A grant is reviewed only to
   contest its evaluation or effective date, never to undo it; a grant whose evaluation and
   effective date the record supports gets no review. A rated condition that got worse after the
   decision is a 526EZ INCREASE (`which-conditions` 4), not a review: a review contests what VA
   decided on the evidence of its time. For a grant, "the reason VA gave" in 1 is the reason for
   its evaluation or effective date.

File at most one request per lane, listing every issue that belongs in it. Reviews are separate
from the 526EZ: a denied condition never goes on the 526EZ (`which-conditions` 3).

To decide, read the decision itself (its stated reason) and compare it with the record: the
service treatment records VA had, and any evidence dated after the decision (lay statements,
physician opinions).
