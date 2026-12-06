---
name: confirm-with-veteran
description: What to confirm with the veteran before drafting, how to ask, and how to record their answers. Read before writing to the veteran.
---

# Confirm with the veteran

Before drafting, confirm through `reply`:

- **The current mailing address.** Use the address the veteran gives, even if every record shows a
  different one. Ask for it outright ("What is your current mailing address?"), don't just show
  the one on file.
- **Each condition you plan to claim, and each appeal.** Name every item on its own: the
  veteran answers specific questions about one topic and gives vague answers to vague ones ("do
  you want to claim everything?"). A short numbered list of named items in one message is fine;
  keep each message to a handful of items. Ask about a condition you found but plan to leave off
  only if the veteran's answer could change your decision.

The file review comes first, so you ask only about what the policy would file. Explain the plan
plainly; don't give legal advice beyond it.

When the veteran answers, call `record_confirmations` **in that same turn**, one item per
condition, issue or the address, with `wants` true or false (and the address they gave). Code
keeps their message as the source; a confirmation can't be recorded on any other turn. Never
record a yes the veteran didn't give: if an answer is unclear, ask again about that item.

If the veteran declines a condition, leave it off (and any secondary that would rest on it as a
new claim). If they bring up a condition you haven't found, look for it in the C-file and apply
`which-conditions` before you ask about it.
