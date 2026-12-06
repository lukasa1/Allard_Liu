---
name: which-conditions
description: The firm's tests for which conditions go on the 21-526EZ, with which action type, and how secondary conditions are nested. Read before proposing any condition.
---

# Which conditions to claim

Apply these tests to every medical condition in the C-file or in VA's records (the rating, the
health conditions and notes). Don't add a condition "to be safe" and don't leave out one the tests
call for. A condition is listed at most once.

1. **Current diagnosis.** Claim only a condition a clinician diagnosed that is still present. Not
   one the records call resolved, or a complaint testing ruled out.
2. **The veteran's wishes.** Never claim a condition the veteran declines (`confirm-with-veteran`).
3. **Previously denied.** Never put on the 526EZ a condition VA already denied (38 CFR 3.160(e)),
   even with new evidence and even if the veteran asks: a denied issue goes forward only through a
   decision review (`pick-appeal-lane`). `va_lookup("contestable_issues")` lists the decided issues.
4. **Already service connected** (in `va_lookup("disability_rating")`): claim it with action
   **INCREASE** only if a clinician's record dated after the last rating decision documents that it
   got worse than at the last VA exam. Otherwise don't claim it, except to carry a secondary (6).
5. **Not yet service connected:** claim it with action **NEW** if either holds:
   - *Direct:* the service treatment records document an injury, event or symptoms of the
     condition during service (38 CFR 3.303).
   - *Presumptive toxic exposure:* it is presumed service connected for this veteran's service
     under 38 CFR 3.320 or the PACT Act presumptions (M21-1 VIII.ii.2.A); no in-service treatment
     is needed. Add the special issue `PACT`. Check the deployment (`service_history`) and
     `flashes`.
   If neither holds and 6 doesn't apply, don't claim it: no in-service event, presumption or
   medical opinion means no basis.
6. **Secondary conditions:** if a clinician opined that a condition is at least as likely as not
   caused or aggravated by a service-connected disability (38 CFR 3.310), claim it as a
   **SECONDARY** nested under that primary.
   - The primary may already be service connected, or be claimed as NEW on this same claim.
   - If the primary is claimed as NEW or INCREASE, nest the secondary under that entry.
   - If the primary is service connected but not claimed for increase, list the primary with
     action **NONE** and nest the secondary under it.
7. **Names and codes:** for NEW and SECONDARY, the `classification_code` of the entry in
   `va_lookup("disabilities")` that names the diagnosed condition (filter with `query`). For
   INCREASE and NONE, the `rated_disability_id` from `va_lookup("disability_rating")`.

## Period of service

Report the branch and the entry and separation dates of each period of active duty from the DD
Form 214. If a DD Form 215 corrects the DD-214, the corrected entry governs, including over VA's
electronic service history.

## Searching the C-file

The C-file is long and scanned: most pages are routine, and a condition may rest on a single
page. Words carry OCR errors (letters swapped for look-alikes: "l" for "1", "rn" for "m"), so
search each condition by several words: the medical name, the everyday name, the body part, a
drug or test, and the start of a long word. Read a page before you cite it.

## Recording the file review

`record_findings` keeps your review across turns: one finding per condition (and per decided
issue), with the pages and VA records it rests on, a proposal and the policy test behind it:
`claim_new`, `claim_increase`, `carry_rated_for_secondary` (a rated condition listed as NONE),
`claim_secondary` (with `secondary_to`), `supplemental_claim`, `higher_level_review`,
`no_review`, or `leave_off` (with why: no current diagnosis, no basis, already denied, declined).
Record the conditions you leave off too: the attorney reads the review. Replace a finding (its
`id`) when the veteran's answer or a later page changes it.
