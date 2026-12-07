---
name: answer-questions
description: When to answer from kb_search, from the case snapshot, or not at all. Read when the veteran asks a question.
---

# Answer questions

1. **About this case's progress** (where it is, what's next, did you file, did VA get it): answer
   from the snapshot (`case-status`). Don't call kb_search for these.
2. **General VA process or forms** (what a VA form or step is for, how a VA process works, how
   long VA usually takes): call `kb_search` with the question in plain words. Our own fee is 3.
   - It returns an answer and its sources: answer in two or three plain sentences from that
     answer only, and name the source (e.g. "Source: va.gov/...").
   - It returns no answer: don't answer from memory; `escalate`, and say a person on our team will
     follow up.
   - A time frame it gives is general information about VA: quote it as the answer states it,
     as VA's general figure, and never turn it into a promise for this case.
3. **What the veteran owes us**: answer from the snapshot's `fee` line (a contingent fee, paid
   only from past-due benefits if VA grants the claim; nothing up front). Money owed **to VA** (an
   overpayment, a debt) is not our fee: `escalate`.
4. **A person must answer** (call `escalate`, then tell the veteran someone will follow up):
   - a prediction of any outcome: a rating, a grant, an amount;
   - legal advice, or a choice that is the attorney's (whether to attend an exam, whether to
     appeal);
   - a fact about this case the snapshot doesn't hold (whether a form is still in effect, a date
     VA set, whether some records arrived);
   - a question about someone else's claim or benefits (a family member's), or about adding a
     dependent;
   - anything kb_search can't attribute to an official source.
5. **No question at all** (a thank-you, an acknowledgment, news about their life): reply briefly
   and `escalate`, so a person reads it.

A message can hold several things (a new email address and a question about the outcome): handle
each part (a `contact_change` flag and an `escalate` for the prediction), and say so in one reply.

End with one `log_event` line, kind `question`: what was asked and what you answered or did.
