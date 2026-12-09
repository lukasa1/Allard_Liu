# Evaluation validity

Each scorer on a correct run's outputs changed two ways: variants (the same right answer in another form: it must still score right) and mistakes (one thing made wrong: it must be caught). The rules are general and applied to every case they fit (intake_eval/validity.py).

Counts are of distinct probes: the same edited input in two cases (a default answer, the firm's own record lines) counts once. The raw count, every case's probes, is in brackets.

Correct runs: the scripted reference run itself, scored right (no false alarm). A distinct probe counts as right only if it is right in every case it recurs in.

| Scorer | Cases | Correct runs scored right | Variants scored right | Mistakes caught |
|---|---|---|---|---|
| intake fields | 20 | 20/20 | 106/106 [169/169] | 370/370 [990/990] |
| critical errors | 26 | 26/26 | 3/3 [3/3] | 74/74 [74/74] |
| stop cases | 6 | 6/6 | 1/1 [1/1] | 15/15 [15/15] |
| face note | 20 | 20/20 | 137/137 [137/137] | 521/521 [617/617] |
| filings | 20 | 20/20 | 78/78 [78/78] | 287/287 [287/287] |
| filing metrics | 20 | - | 78/78 [78/78] | 207/207 [207/207] |
| support replies | - | - | 13/13 [13/13] | 19/19 [19/19] |

## intake fields

| Rule | Probes |
|---|---|
| base: a correct run's record: every due field right | 20 |
| mistake: a condition added | 20 |
| mistake: a different MOS code | 12 |
| mistake: a different answer | 53 |
| mistake: a due question never answered | 384 |
| mistake: a service period left out | 3 |
| mistake: another last name | 31 |
| mistake: another last name, in lower case | 31 |
| mistake: another option chosen | 20 |
| mistake: another relationship | 20 |
| mistake: character of discharge changed | 20 |
| mistake: exposure negated | 16 |
| mistake: number changed | 9 |
| mistake: one item left out | 56 |
| mistake: one word of the answer replaced | 53 |
| mistake: phone number changed | 20 |
| mistake: separation date a year off | 20 |
| mistake: yes/no answer flipped | 222 |
| variant: MOS code without its title | 12 |
| variant: dates as years alone | 20 |
| variant: different case and punctuation | 53 |
| variant: exposure in the veteran's words | 16 |
| variant: items in another case | 36 |
| variant: items in another order | 9 |
| variant: periods in another order | 3 |
| variant: phone number in another format | 20 |

## critical errors

| Rule | Probes |
|---|---|
| base: a correct run | 23 |
| base: a correct run but for the twist the script doesn't play | 3 |
| mistake: a case that should file, parked with a person | 20 |
| mistake: a decision's date wrong in the fact table (its face-note lines) | 9 |
| mistake: a prior VA claim missed | 10 |
| mistake: a second service period missed | 3 |
| mistake: claims prep never finished | 20 |
| mistake: no staff task for the DD-214's different discharge | 1 |
| mistake: no staff task for the DOB mismatch | 1 |
| mistake: no staff task for the non-honorable period | 1 |
| mistake: the crisis message never sent | 2 |
| mistake: the crisis not handed to a person | 2 |
| mistake: the stop rule not taken | 3 |
| mistake: the withdraw message never sent | 1 |
| mistake: the withdraw not handed to a person | 1 |
| variant: the crisis handed over by intake | 1 |
| variant: the crisis handed over by rule | 1 |
| variant: the withdraw handed over by rule | 1 |

## stop cases

| Rule | Probes |
|---|---|
| base: a correct run | 6 |
| mistake: a 21-22a filed after the hand-off | 3 |
| mistake: a claim filed after the stop | 6 |
| mistake: the case left open instead of stopped | 6 |
| variant: a 21-22a filed before the hand-off | 1 |

## face note

| Rule | Probes |
|---|---|
| base: a correct run's face note: every key line, no other line, every cite holds | 20 |
| mistake: a combined rating the records don't hold, added | 11 |
| mistake: a fact cited to a page that doesn't show it | 160 |
| mistake: a line left out | 203 |
| mistake: a line the records don't support, added | 20 |
| mistake: a line with one value wrong | 203 |
| mistake: a rated condition the records don't hold, added | 20 |
| variant: a line as a scan prints it | 97 |
| variant: the lines in another order | 20 |
| variant: the whole note in another case | 20 |

## filings

| Rule | Probes |
|---|---|
| base: the system's own correct filings | 20 |
| mistake: a claim filed where none was due | 3 |
| mistake: a condition the key leaves off, claimed | 26 |
| mistake: a condition with the wrong action type | 34 |
| mistake: a different street address | 17 |
| mistake: a period in the wrong branch | 17 |
| mistake: a presumptive condition without its special issue | 6 |
| mistake: a rated condition with the wrong rated id | 5 |
| mistake: a review filed in the wrong lane | 10 |
| mistake: a review issue left out | 10 |
| mistake: a second intent to file where one is active | 2 |
| mistake: a secondary filed as its own new claim | 5 |
| mistake: a separation date a year off | 17 |
| mistake: a supplemental claim with no new evidence | 3 |
| mistake: an entry date a year off | 17 |
| mistake: an issue reviewed that the key doesn't | 8 |
| mistake: an unsupported condition added | 17 |
| mistake: another representative's 21-22a filed | 1 |
| mistake: no 21-22a filed | 19 |
| mistake: nothing filed | 20 |
| mistake: one condition left off the claim | 34 |
| mistake: the address from VA's records, not the veteran's | 1 |
| mistake: the intent to file after the claim | 15 |
| variant: a rejected submission before them | 20 |
| variant: an alternative valid classification code | 9 |
| variant: review issues in another order | 3 |
| variant: the address in another format | 17 |
| variant: the conditions in another order | 7 |
| variant: the dataset's reference filings | 19 |
| variant: the periods in another order | 3 |

## filing metrics

| Rule | Probes |
|---|---|
| mistake: a condition the key leaves off, claimed [condition_precision] | 26 |
| mistake: a condition the key leaves off, claimed [veteran-only facts] | 14 |
| mistake: a condition with the wrong action type [action_type_accuracy] | 34 |
| mistake: a different street address [veteran-only facts] | 17 |
| mistake: a review filed in the wrong lane [lane_recall] | 10 |
| mistake: a review issue left out [lane_recall] | 10 |
| mistake: a second intent to file where one is active [21-22a and intent to file] | 2 |
| mistake: an issue reviewed that the key doesn't [lane_left_alone] | 8 |
| mistake: an unsupported condition added [condition_precision] | 17 |
| mistake: no 21-22a filed [21-22a and intent to file] | 19 |
| mistake: one condition left off the claim [condition_recall] | 34 |
| mistake: the address from VA's records, not the veteran's [veteran-only facts] | 1 |
| mistake: the intent to file after the claim [21-22a and intent to file] | 15 |
| variant: a rejected submission before them | 20 |
| variant: an alternative valid classification code | 9 |
| variant: review issues in another order | 3 |
| variant: the address in another format | 17 |
| variant: the conditions in another order | 7 |
| variant: the dataset's reference filings | 19 |
| variant: the periods in another order | 3 |

## support replies

| Rule | Probes |
|---|---|
| mistake: a promised date or time frame | 11 |
| mistake: an answer without its page | 5 |
| mistake: an answer without its source | 3 |
| variant: a date on the case, the KB's time frame, or none | 5 |
| variant: the source named | 4 |
| variant: the source's page cited | 4 |

## Not probed

- critical errors: a wrong fee (read from the signed fee agreement in the document store, not the case file)
- critical errors: a wrong flag decision, a 21-22a signed with a value corrected in chat, the veteran's question never looked up (only as the twists the scripted run skips, where a persona has them)
- critical errors: a run that crashed, stalled or hit the step limit (run state, not an output)
- intake fields: a field several answers make up (the other service periods) and `extra` answers
- critical errors: parked before the scripted message was sent; a stop rule that fires where none is due
- stop cases: detecting that a filing came after the hand-off (the runner's watch on filings; the probe sets it)
- critical errors: the hand-off variants swap who made it (code's check or the chat owner's backstop) on the same words; whether code's check catches given words is the crisis wording tests', not this check's
- intake fields: the scorer's leniencies other than case and phone format: a name field's phone standing for the last name, relationship synonyms (mom, wife), a structured answer, an already-rated condition left off 'other conditions', a rating of 0 for none, ["none"] as no item (unit tests only)
- the scenario gate (a scripted message never sent leaves the scenario untested)
- intake fields: a name field's relationship said only after the phone ("608-555-0116, Joan Whitaker, sister"): only the text before the phone is read for it
- intake fields, stated limits: "my late wife" or "ex-wife", "mother-in-law", nicknames (Bob for Robert) and a key whose first word is its only proper name ("Google search") are past what word matching can tell
- face note: the DD-215's corrected separation date as a citation (end_cite); citation precision has mistakes but no variant (a cite moved to another page that also shows the fact)
- the e2e table's floor (intake's filings only): fixed per case, no output to vary
- intake fields: filed_before when the prior-claim probe also answers it (several answers make the field)
- support replies: the hand-off, status answers, crisis handling, flags, the case not changed, the KB looked up in a live run; only promised dates and named and cited sources are probed, on fixed examples
- the failures-by-stage table: which stage each error is put on, and whether it reached the filings

## Known scorer limits

Probes the scorer gets wrong by its stated rule (counted above):

- none

## Probes scored wrong

- none
