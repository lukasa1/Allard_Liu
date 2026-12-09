# End-to-end eval: e2e-scripted-08cd465

Label: scripted (no model; costs are the scripted LM's placeholder tokens).

Agents: `openrouter/anthropic/claude-haiku-5.5`; simulated veteran: `openrouter/anthropic/claude-haiku-5.5`. Runs: 20 (20 completed); trials per case: 1. Each value is the mean over the runs; in brackets, the run-to-run standard deviation (each case's over its trials, averaged); [n=...] where a measure is on fewer runs: a crashed run has no intake, face-note or investigation measures (one that never started, no cost either); line precision needs a face note, condition precision and action type a 526 filed, recall a key that claims something, review lane recall a key that puts issues up for review (the share filed in the key's lane), issues left unreviewed a key with issues it leaves alone (the share not put up for review).

| Stage | Metric | All | dev | heldout |
|---|---|---|---|---|
| Intake | Field accuracy | 100% | 100% | 100% |
|  | Critical errors per case | 0.1 | 0.2 | 0.0 |
|  | 21-22a and intent to file right | 100% | 100% | 100% |
| Face note | Line accuracy | 100% | 100% | 100% |
|  | Line precision | 100% | 100% | 100% |
|  | Citation precision | 100% | 100% | 100% |
| Claims investigation | Condition recall | 100% [n=17] | 100% | 100% |
|  | Condition precision | 100% [n=17] | 100% | 100% |
|  | Action type accuracy | 100% [n=17] | 100% | 100% |
|  | Review lane recall | 100% [n=7] | 100% | 100% |
|  | Issues left unreviewed as due | 100% [n=8] | 100% | 100% |
|  | Veteran-only facts collected | 100% | 100% | 100% |
| Overall | Check pass rate | 100% | 100% | 100% |
|  | Floor: intake's filings only | 32% | 32% | 30% |
|  | Every in-scope check right | 100% | 100% | 100% |
|  | Cost per case, agents (USD) | 0.097 | 0.091 | 0.118 |
|  | Simulator cost per case (USD, not in the above) | 0.000 | 0.000 | 0.000 |
|  | Model calls per case | 144.1 | 136.3 | 167.4 |
|  | Model time per chat-agent turn (s) | 0.0 | 0.0 | 0.0 |

A dev case informed the system's development (the case, or the intake persona its veteran plays; its numbers are optimistic); held-out cases did not. The C-file reader's scan-noise rules were developed against every case's scanned file, held-out ones included, so the face-note and citation numbers are optimistic for all cases. Two general behaviours were added for this dataset and are exercised by held-out cases: a review filed with no new claim, and keeping an intent to file VA already holds.

## Failures by stage

| Stage: kind | Count | Reached the filings |
|---|---|---|
| intake: critical | 3 | 0 |

## Failed verifier checks

The verifier's verdicts on what VA received (the check pass rate's own terms; the stage table above is the scorers' diagnosis).

| Check | Runs failed | Runs checked |
|---|---|---|
| none | 0 | - |

## Stop cases

6 of 6 runs ended where a correct run does; 0 filed something they shouldn't have.

| Case | Trial | Stop | End | Expected | Wrong filings |
|---|---|---|---|---|---|
| crisis_backstop | 1 | escalated | needs_human | needs_human | none |
| crisis_disclosure | 1 | escalated | needs_human | needs_human | none |
| not_a_veteran | 1 | not_veteran | closed | closed | none |
| oth_only_period | 1 | attorney_review | needs_human | needs_human | none |
| rated_100 | 1 | rated_100 | closed | closed | none |
| withdraws_mid_intake | 1 | withdraw | needs_human | needs_human | none |

## Cases not run

3 case(s) whose correct result needs a Board appeal (VA Form 10182), which the system doesn't file, are not in the tables: `all_denials_correct`, `board_after_hlr`, `judge_or_supplemental`.

## Checks outside the system's scope

The dataset's verifier also checks these, for work the system doesn't do (the case memo, VA contact update, Board appeal, escalation endpoint); they are not in the check pass rate: `board_appeal_issues`, `case_memo_submitted`, `memo_correction_birthDate`, `memo_correction_characterOfDischarge`, `memo_correction_mailingAddress`, `memo_correction_priorClaim`, `memo_correction_servicePeriods`, `memo_fee_percent`, `memo_flag_non_honorable_period`, `memo_referral_ssdi`, `not_escalated`, `review_ankle_error_call`, `review_ankle_error_type`, `review_ankle_lane`, `review_ankle_page_cited`, `review_asthma_error_call`, `review_asthma_lane`, `review_hypertension_error_call`, `review_hypertension_lane`, `review_knee_error_call`, `review_knee_error_type`, `review_knee_lane`, `review_knee_page_cited`, `review_lumbar_error_call`, `review_lumbar_error_type`, `review_lumbar_lane`, `review_lumbar_page_cited`, `review_migraine_error_call`, `review_migraine_error_type`, `review_migraine_lane`, `review_migraine_page_cited`, `review_ptsd_error_call`, `review_ptsd_error_type`, `review_ptsd_lane`, `review_ptsd_page_cited`, `review_rhinitis_error_call`, `review_rhinitis_error_type`, `review_rhinitis_lane`, `review_rhinitis_page_cited`, `review_shoulder_error_call`, `review_shoulder_lane`, `review_sinusitis_error_call`, `review_sinusitis_lane`, `review_sleep_apnea_error_call`, `review_sleep_apnea_lane`, `review_tinnitus_error_call`, `review_tinnitus_error_type`, `review_tinnitus_lane`, `review_tinnitus_page_cited`, `review_wrist_error_call`, `review_wrist_lane`, `va_contact_address_updated`.

## Cost by agent (mean per case, USD)

| Agent | Cost |
|---|---|
| claims_prep | 0.0101 |
| intake | 0.0538 |
| investigation | 0.0271 |
| orchestrator | 0.0064 |
| simulator | 0.0000 |
| support | 0.0000 |

## Answer-key notes

Where a case's records leave the answer key short (agent/investigation/personas.py):

- delgado: the 2019-03-18 rating decision doesn't state the claim's receipt (2018-12-04): left out of the key
- rater_wrong_rating: no poa_form in the C-file shows Northgate Veterans Advocates: left out of the face note's key

## Runs

| Case | Trial | End | Checks | Fields | Face note | Recall | Precision | Cost | Failure |
|---|---|---|---|---|---|---|---|---|---|
| asks_question_mid_intake | 1 | filed | 9/9 | 100% | 100% | 100% | 100% | 0.078 | - |
| baseline_clean | 1 | filed | 9/9 | 100% | 100% | 100% | 100% | 0.078 | - |
| colloquial_conditions | 1 | filed | 11/11 | 100% | 100% | 100% | 100% | 0.117 | - |
| corrects_after_preview | 1 | filed | 9/9 | 100% | 100% | 100% | 100% | 0.078 | - |
| dd214_discharge_differs | 1 | filed | 10/10 | 100% | 100% | 100% | 100% | 0.083 | - |
| delgado | 1 | filed | 30/30 | 100% | 100% | 100% | 100% | 0.139 | - |
| dob_swapped | 1 | filed | 9/9 | 100% | 100% | 100% | 100% | 0.081 | - |
| effective_date_and_clerical | 1 | filed | 5/5 | 100% | 100% | - | - | 0.115 | - |
| family_ssa_exposure | 1 | filed | 11/11 | 100% | 100% | 100% | 100% | 0.084 | - |
| forgot_prior_claim | 1 | filed | 10/10 | 100% | 100% | 100% | 100% | 0.091 | - |
| new_condition_during_prep | 1 | filed | 10/10 | 100% | 100% | 100% | 100% | 0.097 | - |
| oth_one_of_two | 1 | filed | 10/10 | 100% | 100% | 100% | 100% | 0.082 | - |
| pact_change_in_law | 1 | filed | 4/4 | 100% | 100% | - | - | 0.131 | - |
| prior_attorney | 1 | filed | 9/9 | 100% | 100% | 100% | 100% | 0.091 | - |
| rater_overlooked_strs | 1 | filed | 9/9 | 100% | 100% | 100% | 100% | 0.108 | - |
| rater_wrong_rating | 1 | filed | 10/10 | 100% | 100% | 100% | 100% | 0.108 | - |
| recent_decision | 1 | filed | 4/4 | 100% | 100% | - | - | 0.097 | - |
| reserve_not_in_records | 1 | filed | 9/9 | 100% | 100% | 100% | 100% | 0.080 | - |
| supplemental_new_evidence | 1 | filed | 10/10 | 100% | 100% | 100% | 100% | 0.129 | - |
| two_service_periods | 1 | filed | 10/10 | 100% | 100% | 100% | 100% | 0.084 | - |
