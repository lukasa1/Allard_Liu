---
name: pick-appeal-lane
description: For each condition VA already decided, whether to request a decision review and in which lane (supplemental claim, higher-level review, or none). Read before proposing any appeal.
---

# Pick the appeal lane

For each issue in `va_lookup("contestable_issues")` that VA denied, decide whether to request a
review and in which lane. The veteran's wishes apply here too. Test in this order:

1. **Supplemental claim** (VA Form 20-0995; 38 CFR 3.2501): when the file holds **new and
   relevant evidence**, evidence that wasn't in VA's record when it decided and that addresses the
   reason VA gave for the denial. Evidence that only shows the condition still exists is not
   relevant to a denial made for another reason. It can be filed at any time, even after the
   decision became final. List the new evidence (what it is and its date).
2. **Higher-level review** (VA Form 20-0996; 38 CFR 3.2500, 3.2601): only when all three hold:
   - the decision notice is dated within one year before today (the date in your context);
   - there is no new and relevant evidence (otherwise 1 applies: a higher-level review is decided
     on the record as it stood, and takes no new evidence); and
   - the decision has an error you can show from evidence already in VA's record when it decided,
     for example a statement about the service records that the service records contradict.
3. **No review:** if neither applies, request none for that issue. Never request review of a
   decision that granted a benefit.

File at most one request per lane, listing every issue that belongs in it. Reviews are separate
from the 526EZ: a denied condition never goes on the 526EZ (`which-conditions` 3).

To decide, read the decision itself (its stated reason) and compare it with the record: the
service treatment records VA had, and any evidence dated after the decision (lay statements,
physician opinions).
