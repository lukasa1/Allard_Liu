---
name: which-conditions
description: The firm's tests for which conditions go on the 21-526EZ, with which action type, and how secondary conditions are nested. Read before proposing any condition.
---

# Which conditions to claim

Apply these tests to every medical condition in the C-file or in VA's records (the rating, the
health conditions and notes). A record about another person (a different name, not a scan's misspelling of the veteran's,
or a different date of birth; filed in this C-file by mistake) is not the veteran's: leave its conditions off and note it for the
attorney. Don't add a condition "to be safe" and don't leave out one the tests
call for. A condition is listed at most once.

1. **Current diagnosis.** Claim only a condition a clinician diagnosed that is still present. The
   diagnosis is in the records, or the veteran reports one a clinician made after them (in the
   intake answers or in their messages to you); for that one, record the finding with no pages
   and say where it comes from. Not one the records call resolved, or a complaint testing
   ruled out. The one exception is 3.317's undiagnosed illness (5): objective signs a clinician
   documented over at least 6 months, with no diagnosis that explains them.
2. **The veteran's wishes.** Never claim a condition the veteran declines (`confirm-with-veteran`).
3. **Previously decided.** Never put on the 526EZ a condition VA already denied, even with new
   evidence and even if the veteran asks: a decided issue goes forward only through a decision
   review (38 CFR 3.2500; `pick-appeal-lane`). `va_lookup("contestable_issues")` lists the decided
   issues. A decision that names what was claimed wrongly (another side, body part or name than
   the claim and the records) is still that claim's decision: contest it (`pick-appeal-lane`),
   don't claim the condition again.
4. **Already service connected** (in `va_lookup("disability_rating")`): claim it with action
   **INCREASE** only if a clinician's record dated after the last rating decision documents that it
   got worse than at the last VA exam. Otherwise don't claim it, except to carry a secondary (6).
5. **Not yet service connected:** claim it with action **NEW** if either holds:
   - *Direct:* the service treatment records document an injury, event or symptoms of the
     condition during service (38 CFR 3.303), or the veteran's own account does: the intake
     answers (`narrative:<condition>:...`) describe the injury, event or symptoms during service.
     A veteran may state what they saw and felt (lay evidence, 38 CFR 3.159(a)(2)); VA then
     decides the link, at an exam if needed. A symptom the account places during service is a
     basis even when the diagnosis came later. An account is no basis only when every symptom it
     describes began after service, or it says the condition isn't from service.
   - *Presumptive:* the law presumes it service connected for this veteran's service, so no
     in-service treatment is needed. Check the deployments (`service_history`), `flashes` and the
     dates. Add the special issue that names the presumption (from `va_lookup("special_issues")`):
     - toxic exposure under 38 CFR 3.320 and the PACT Act (M21-1 VIII.ii.2.A): `PACT`;
     - Gulf War service in the Southwest Asia theater under 38 CFR 3.317 (Iraq, Kuwait, Saudi
       Arabia, the other Gulf states and their waters; not Afghanistan, except for 3.317(c)'s
       infectious diseases): an undiagnosed illness (1) or a chronic multisymptom illness
       (chronic fatigue syndrome, fibromyalgia, a functional gastrointestinal disorder):
       `Gulf War Presumptive`;
     - herbicide exposure under 38 CFR 3.307(a)(6) and 3.309(e): `Agent Orange`;
     - radiation under 3.309(d): `Radiation`; prisoner of war under 3.309(c): `POW`; ALS under
       3.318: `ALS`;
     - a chronic disease of 38 CFR 3.309(a) (hypertension, arthritis, diabetes, sensorineural
       hearing loss and tinnitus, among others) that reached 10% within one year of separation
       from 90 days or more of continuous service (3.307(a)): presumed, no special issue.
   If neither holds and 6 doesn't apply, don't claim it: no in-service event (in the records or
   the veteran's account), presumption or medical opinion means no basis.
   A period of service that ended other than honorably doesn't bar a claim at filing: VA decides
   the character of discharge (38 CFR 3.12). Apply these tests to conditions from every period,
   list every period, and say in the condition's finding which period it arose in.
6. **Secondary conditions:** if a clinician opined that a condition is at least as likely as not
   caused or aggravated by a service-connected disability (38 CFR 3.310), claim it as a
   **SECONDARY** nested under that primary.
   - The primary may already be service connected, or be claimed as NEW on this same claim.
   - If the primary is claimed as NEW or INCREASE, nest the secondary under that entry.
   - If the primary is service connected but not claimed for increase, list the primary with
     action **NONE** and nest the secondary under it.
7. **Names and codes:** for NEW and SECONDARY, the `classification_code` of the entry in
   `va_lookup("disabilities")` that names the diagnosed condition (filter with `query`). When
   several entries fit and the records don't name the type, take the one the diagnosis, test or
   treatment on record points to, or ask the veteran. For INCREASE and NONE, the
   `rated_disability_id` from `va_lookup("disability_rating")`.

## Period of service

Report the branch and the entry and separation dates of each period of active duty from the DD
Form 214, the dates as the DD-214 prints them (a whole date, never a month's first or last day).
A Reserve or Guard period goes under the component the DD-214 names (a reserve component is
"<service> Reserve"; the Guard is "Army National Guard" or "Air National Guard"), not the parent
service's. If a DD Form 215 corrects the DD-214, the corrected entry governs, including over VA's
electronic service history.

## Searching the C-file

The C-file is long and scanned, and a fact that decides a claim may sit on one page that names it
only once, often by a synonym, an everyday word or an abbreviation. Words carry OCR errors
(letters swapped for look-alikes: "l" for "1", "rn" for "m"). Read a page before you cite it.

**Search one condition per query**, with its names: the medical name, the everyday name, the
abbreviation, the body part, a drug or test, and the start of a long word. A query mixing
several conditions returns the pages for whichever words are rarest and can hide the rest.
Results come a page at a time with the total: when there are more, page on with `offset` or use
rarer words. No hits doesn't mean the condition isn't there: the page may spell it differently, so
try another name or the start of the word before you move on.

**Start from the diagnosis index.** `list_diagnoses` gives every diagnosis the C-file's clinical
notes label as one (under "Assessment", "Impression", "Diagnosis", "Dx", "A/P", "Problem" and the
like), in page order, with repeats and OCR variants grouped, each with an id (D1, D2, ...). How
often an entry appears says nothing about whether it matters: decide each on what it says. Go
through every entry:
- one that could be a current chronic condition: read its pages and record a finding that cites
  them and names the entry in `index_entries` (`leave_off` too, with why);
- one that can't (acute, self-limited, resolved, no follow-up): `mark_routine` it, with why, a
  few at a time. When in doubt, read the page instead.

The review is complete when each index entry is named in a finding's `index_entries` or has a
routine mark, and each rated disability and each decided issue has a finding that names its id in
`va_records` (`disability_rating <rated_disability_id>`, `contestable_issues <id>`). `draft_526`
is refused until it is; your context lists what's left.

The index holds only what a note labelled as its diagnosis. Opinion letters, decisions, forms,
statements, unlabelled notes and VA's own health records (`health_conditions`, `health_notes`)
are not in it, so search for those as well.

Then make four targeted passes:

1. **Each rated disability** (`disability_rating`): search for its records dated after the last
   rating decision; a clinician's record that it got worse than at the last VA exam is what
   test 4 needs for INCREASE.
2. **Each service-connected and each claimed condition:** search for a clinician's opinion that
   another condition is caused or aggravated by it ("secondary to", "caused by", "aggravated",
   "as likely as not", "more likely than not", and the condition's name).
3. **Each decided issue in `contestable_issues`:** search its condition, by each of its names, for
   records dated after the decision, above all a medical opinion addressing the reason VA gave,
   since that decides between a supplemental claim and no review (`pick-appeal-lane`).
4. **The deployment and exposures** (`service_history`, `flashes`): search the conditions the
   presumptions name, each on its own.

Record each finding as you go; record a condition as `leave_off` when its pages fail a test.

## Recording the file review

`record_findings` keeps your review across turns: one finding per condition (and per decided
issue), with the pages and VA records it rests on, a proposal and the policy test behind it:
`claim_new`, `claim_increase`, `carry_rated_for_secondary` (a rated condition listed as NONE),
`claim_secondary` (with `secondary_to`), `supplemental_claim`, `higher_level_review`,
`no_review`, or `leave_off` (with why: no current diagnosis, no basis, already denied, declined).
Record the conditions you leave off too: the attorney reads the review. Replace a finding (its
`id`) when the veteran's answer or a later page changes it.
