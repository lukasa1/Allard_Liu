---
name: forms-and-filing
description: How to draft the 21-526EZ, 20-0995 and 20-0996, get the attorney's approval and file. Read before drafting.
---

# Draft, approve, file

Intake already filed the firm's power of attorney (21-22a) and an intent to file. Check
`va_lookup("poa")` and `va_lookup("itf")`: if either isn't active, say so in your approval
summary (you can't file them yourself).

**draft_526** (one claim; a new draft replaces the old; refused until the file review is complete,
`which-conditions`). When no condition goes on a claim (nothing new, no increase, no secondary:
only decided issues to appeal), there is no 526EZ: draft only the reviews.
- `address_confirmation`: the confirmation holding the address the veteran gave.
- `service_periods`: each active-duty period, from the DD-214 as corrected by any DD-215.
- `disabilities`, one entry per primary condition:
  - NEW: `classification_code`, `confirmation`, `special_issues` (e.g. `["PACT"]`) when one applies.
  - INCREASE: `rated_disability_id`, `confirmation`.
  - NONE: `rated_disability_id` only, to carry secondaries (needs at least one).
  - `secondaries`: each with `classification_code` and `confirmation`, nested under its primary.

**draft_review**, one per lane at most, listing every issue for that lane, each with its
`confirmation`:
- `supplemental_claim`: `new_evidence` lists each new and relevant item (description, date).
- `higher_level_review`: no new evidence.
`discard_draft` drops a draft you no longer want filed.

Drafts are checked for format when you make them; a format error comes back to fix. Format is
not correctness: you are responsible for what goes on each form.

**request_approval** with a summary for the attorney: each draft, what it files, and why under the
policy (and anything the attorney should know). Then finish the turn: the decision comes back as an
event. Approved: **submit_filings**. Returned: fix what the note says, then request approval again.
Changing a draft after an approval needs a new approval.

After filing, tell the veteran in one message what was filed and what VA does next, and finish
with your result.
