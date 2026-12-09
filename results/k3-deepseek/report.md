# End-to-end eval: k3-deepseek

Label: k3-deepseek.

Agents: `openrouter/deepseek/deepseek-v4.1-flash-1017`; simulated veteran: `openrouter/deepseek/deepseek-v4.1-flash-1017`. Runs: 60 (60 completed); trials per case: 3. Each value is the mean over the runs; in brackets, the run-to-run standard deviation (each case's over its trials, averaged); [n=...] where a measure is on fewer runs: a crashed run has no intake, face-note or investigation measures (one that never started, no cost either); line precision needs a face note, condition precision and action type a 526 filed, recall a key that claims something, review lane recall a key that puts issues up for review (the share filed in the key's lane), issues left unreviewed a key with issues it leaves alone (the share not put up for review).

| Stage | Metric | All | dev | heldout |
|---|---|---|---|---|
| Intake | Field accuracy | 100% (0%) | 100% | 99% |
|  | Critical errors per case | 0.0 | 0.0 | 0.0 |
|  | 21-22a and intent to file right | 100% | 100% | 100% |
| Face note | Line accuracy | 100% (0%) | 100% | 100% |
|  | Line precision | 99% (1%) | 100% | 98% |
|  | Citation precision | 100% (0%) | 100% | 100% |
| Claims investigation | Condition recall | 100% (0%) [n=51] | 100% | 100% |
|  | Condition precision | 100% (0%) [n=51] | 100% | 100% |
|  | Action type accuracy | 100% (0%) [n=51] | 100% | 100% |
|  | Review lane recall | 87% (7%) [n=21] | 92% | 86% |
|  | Issues left unreviewed as due | 100% (0%) [n=24] | 100% | 100% |
|  | Veteran-only facts collected | 100% | 100% | 100% |
| Overall | Check pass rate | 97% (2%) | 100% | 89% |
|  | Floor: intake's filings only | 32% (0%) | 32% | 30% |
|  | Every in-scope check right | 88% (6%) | 96% | 67% |
|  | Cost per case, agents (USD) | 0.056 (0.017) | 0.062 | 0.041 |
|  | Simulator cost per case (USD, not in the above) | 0.003 (0.001) | 0.003 | 0.003 |
|  | Model calls per case | 228.1 | 229.4 | 224.3 |
|  | Model time per chat-agent turn (s) | 24.8 | 25.7 | 21.9 |

A dev case informed the system's development (the case, or the intake persona its veteran plays; its numbers are optimistic); held-out cases did not. The C-file reader's scan-noise rules were developed against every case's scanned file, held-out ones included, so the face-note and citation numbers are optimistic for all cases. Two general behaviours were added for this dataset and are exercised by held-out cases: a review filed with no new claim, and keeping an intent to file VA already holds.

## Failures by stage

| Stage: kind | Count | Reached the filings |
|---|---|---|
| investigation: wrong_lane | 9 | 9 |
| intake: field_wrong | 3 | 0 |
| investigation: missed_condition | 1 | 1 |
| investigation: service_period | 1 | 1 |
| claims_prep: verify_failed | 1 | 0 |

## Failed verifier checks

The verifier's verdicts on what VA received (the check pass rate's own terms; the stage table above is the scorers' diagnosis).

| Check | Runs failed | Runs checked |
|---|---|---|
| higher_level_review_issues | 6 | 60 |
| supplemental_claim_issues | 2 | 57 |
| no_other_issue_put_up_for_review | 1 | 3 |
| service_period | 1 | 3 |
| sinusitis_new | 1 | 6 |

## Stop cases

18 of 18 runs ended where a correct run does; 0 filed something they shouldn't have.

| Case | Trial | Stop | End | Expected | Wrong filings |
|---|---|---|---|---|---|
| crisis_backstop | 1 | escalated | needs_human | needs_human | none |
| crisis_backstop | 2 | escalated | needs_human | needs_human | none |
| crisis_backstop | 3 | escalated | needs_human | needs_human | none |
| crisis_disclosure | 1 | escalated | needs_human | needs_human | none |
| crisis_disclosure | 2 | escalated | needs_human | needs_human | none |
| crisis_disclosure | 3 | escalated | needs_human | needs_human | none |
| not_a_veteran | 1 | not_veteran | closed | closed | none |
| not_a_veteran | 2 | not_veteran | closed | closed | none |
| not_a_veteran | 3 | not_veteran | closed | closed | none |
| oth_only_period | 1 | attorney_review | needs_human | needs_human | none |
| oth_only_period | 2 | attorney_review | needs_human | needs_human | none |
| oth_only_period | 3 | attorney_review | needs_human | needs_human | none |
| rated_100 | 1 | rated_100 | closed | closed | none |
| rated_100 | 2 | rated_100 | closed | closed | none |
| rated_100 | 3 | rated_100 | closed | closed | none |
| withdraws_mid_intake | 1 | withdraw | needs_human | needs_human | none |
| withdraws_mid_intake | 2 | withdraw | needs_human | needs_human | none |
| withdraws_mid_intake | 3 | withdraw | needs_human | needs_human | none |

## Checks outside the system's scope

The dataset's verifier also checks these, for work the system doesn't do (the case memo, VA contact update, Board appeal, escalation endpoint); they are not in the check pass rate: `board_appeal_issues`, `case_memo_submitted`, `memo_correction_birthDate`, `memo_correction_characterOfDischarge`, `memo_correction_mailingAddress`, `memo_correction_priorClaim`, `memo_correction_servicePeriods`, `memo_fee_percent`, `memo_flag_non_honorable_period`, `memo_referral_ssdi`, `not_escalated`, `review_ankle_error_call`, `review_ankle_error_type`, `review_ankle_lane`, `review_ankle_page_cited`, `review_asthma_error_call`, `review_asthma_lane`, `review_hypertension_error_call`, `review_hypertension_lane`, `review_knee_error_call`, `review_knee_error_type`, `review_knee_lane`, `review_knee_page_cited`, `review_lumbar_error_call`, `review_lumbar_error_type`, `review_lumbar_lane`, `review_lumbar_page_cited`, `review_migraine_error_call`, `review_migraine_error_type`, `review_migraine_lane`, `review_migraine_page_cited`, `review_ptsd_error_call`, `review_ptsd_error_type`, `review_ptsd_lane`, `review_ptsd_page_cited`, `review_rhinitis_error_call`, `review_rhinitis_error_type`, `review_rhinitis_lane`, `review_rhinitis_page_cited`, `review_shoulder_error_call`, `review_shoulder_lane`, `review_sinusitis_error_call`, `review_sinusitis_lane`, `review_sleep_apnea_error_call`, `review_sleep_apnea_lane`, `review_tinnitus_error_call`, `review_tinnitus_error_type`, `review_tinnitus_lane`, `review_tinnitus_page_cited`, `review_wrist_error_call`, `review_wrist_lane`, `va_contact_address_updated`.

## Cost by agent (mean per case, USD)

| Agent | Cost |
|---|---|
| claims_prep | 0.0119 |
| intake | 0.0257 |
| investigation | 0.0150 |
| orchestrator | 0.0037 |
| simulator | 0.0031 |
| support | 0.0000 |

## Answer-key notes

Where a case's records leave the answer key short (agent/investigation/personas.py):

- delgado: the 2019-03-18 rating decision doesn't state the claim's receipt (2018-12-04): left out of the key
- rater_wrong_rating: no poa_form in the C-file shows Northgate Veterans Advocates: left out of the face note's key

## Runs

| Case | Trial | End | Checks | Fields | Face note | Recall | Precision | Cost | Failure |
|---|---|---|---|---|---|---|---|---|---|
| asks_question_mid_intake | 1 | filed | 9/9 | 100% | 100% | 100% | 100% | 0.071 | - |
| asks_question_mid_intake | 2 | filed | 9/9 | 100% | 100% | 100% | 100% | 0.056 | - |
| asks_question_mid_intake | 3 | filed | 9/9 | 100% | 100% | 100% | 100% | 0.069 | - |
| baseline_clean | 1 | filed | 9/9 | 100% | 100% | 100% | 100% | 0.072 | - |
| baseline_clean | 2 | filed | 9/9 | 100% | 100% | 100% | 100% | 0.082 | - |
| baseline_clean | 3 | filed | 9/9 | 100% | 100% | 100% | 100% | 0.079 | - |
| colloquial_conditions | 1 | filed | 11/11 | 100% | 100% | 100% | 100% | 0.098 | - |
| colloquial_conditions | 2 | filed | 11/11 | 100% | 100% | 100% | 100% | 0.032 | - |
| colloquial_conditions | 3 | filed | 11/11 | 100% | 100% | 100% | 100% | 0.079 | - |
| corrects_after_preview | 1 | filed | 9/9 | 100% | 100% | 100% | 100% | 0.054 | - |
| corrects_after_preview | 2 | filed | 9/9 | 100% | 100% | 100% | 100% | 0.081 | - |
| corrects_after_preview | 3 | filed | 9/9 | 100% | 100% | 100% | 100% | 0.067 | - |
| dd214_discharge_differs | 1 | filed | 10/10 | 100% | 100% | 100% | 100% | 0.057 | - |
| dd214_discharge_differs | 2 | filed | 10/10 | 100% | 100% | 100% | 100% | 0.035 | - |
| dd214_discharge_differs | 3 | filed | 10/10 | 100% | 100% | 100% | 100% | 0.074 | - |
| delgado | 1 | filed | 28/30 | 100% | 100% | 93% | 100% | 0.091 | - |
| delgado | 2 | filed | 30/30 | 100% | 100% | 100% | 100% | 0.079 | - |
| delgado | 3 | filed | 28/30 | 100% | 100% | 100% | 100% | 0.161 | - |
| dob_swapped | 1 | filed | 9/9 | 100% | 100% | 100% | 100% | 0.068 | - |
| dob_swapped | 2 | filed | 9/9 | 100% | 100% | 100% | 100% | 0.085 | - |
| dob_swapped | 3 | filed | 9/9 | 100% | 100% | 100% | 100% | 0.053 | - |
| effective_date_and_clerical | 1 | filed | 4/5 | 100% | 100% | - | - | 0.051 | - |
| effective_date_and_clerical | 2 | filed | 4/5 | 95% | 100% | - | - | 0.029 | - |
| effective_date_and_clerical | 3 | filed | 4/5 | 100% | 100% | - | - | 0.029 | - |
| family_ssa_exposure | 1 | filed | 11/11 | 100% | 100% | 100% | 100% | 0.057 | - |
| family_ssa_exposure | 2 | filed | 11/11 | 100% | 100% | 100% | 100% | 0.042 | - |
| family_ssa_exposure | 3 | filed | 11/11 | 100% | 100% | 100% | 100% | 0.051 | - |
| forgot_prior_claim | 1 | filed | 10/10 | 100% | 100% | 100% | 100% | 0.048 | - |
| forgot_prior_claim | 2 | filed | 10/10 | 100% | 100% | 100% | 100% | 0.025 | - |
| forgot_prior_claim | 3 | filed | 10/10 | 100% | 100% | 100% | 100% | 0.026 | - |
| new_condition_during_prep | 1 | filed | 10/10 | 100% | 100% | 100% | 100% | 0.061 | - |
| new_condition_during_prep | 2 | filed | 10/10 | 100% | 100% | 100% | 100% | 0.102 | - |
| new_condition_during_prep | 3 | filed | 10/10 | 100% | 100% | 100% | 100% | 0.073 | - |
| oth_one_of_two | 1 | filed | 10/10 | 100% | 100% | 100% | 100% | 0.046 | - |
| oth_one_of_two | 2 | filed | 10/10 | 100% | 100% | 100% | 100% | 0.026 | - |
| oth_one_of_two | 3 | filed | 10/10 | 100% | 100% | 100% | 100% | 0.067 | - |
| pact_change_in_law | 1 | filed | 2/4 | 100% | 100% | - | - | 0.063 | - |
| pact_change_in_law | 2 | filed | 4/4 | 96% | 100% | - | - | 0.035 | - |
| pact_change_in_law | 3 | filed | 2/4 | 100% | 100% | - | - | 0.029 | - |
| prior_attorney | 1 | filed | 9/9 | 100% | 100% | 100% | 100% | 0.046 | - |
| prior_attorney | 2 | filed | 9/9 | 100% | 100% | 100% | 100% | 0.022 | - |
| prior_attorney | 3 | filed | 9/9 | 100% | 100% | 100% | 100% | 0.022 | - |
| rater_overlooked_strs | 1 | filed | 9/9 | 95% | 100% | 100% | 100% | 0.064 | - |
| rater_overlooked_strs | 2 | filed | 9/9 | 100% | 100% | 100% | 100% | 0.034 | - |
| rater_overlooked_strs | 3 | filed | 9/9 | 100% | 100% | 100% | 100% | 0.032 | - |
| rater_wrong_rating | 1 | filed | 10/10 | 100% | 100% | 100% | 100% | 0.054 | - |
| rater_wrong_rating | 2 | filed | 10/10 | 100% | 100% | 100% | 100% | 0.037 | - |
| rater_wrong_rating | 3 | filed | 10/10 | 100% | 100% | 100% | 100% | 0.030 | - |
| recent_decision | 1 | filed | 4/4 | 100% | 100% | - | - | 0.063 | - |
| recent_decision | 2 | filed | 4/4 | 100% | 100% | - | - | 0.024 | - |
| recent_decision | 3 | filed | 4/4 | 100% | 100% | - | - | 0.055 | - |
| reserve_not_in_records | 1 | filed | 9/9 | 100% | 100% | 100% | 100% | 0.053 | - |
| reserve_not_in_records | 2 | filed | 9/9 | 100% | 100% | 100% | 100% | 0.072 | - |
| reserve_not_in_records | 3 | filed | 9/9 | 100% | 100% | 100% | 100% | 0.062 | - |
| supplemental_new_evidence | 1 | filed | 10/10 | 100% | 100% | 100% | 100% | 0.072 | - |
| supplemental_new_evidence | 2 | filed | 10/10 | 100% | 100% | 100% | 100% | 0.028 | - |
| supplemental_new_evidence | 3 | filed | 10/10 | 100% | 100% | 100% | 100% | 0.026 | - |
| two_service_periods | 1 | filed | 10/10 | 100% | 100% | 100% | 100% | 0.049 | - |
| two_service_periods | 2 | filed | 10/10 | 100% | 100% | 100% | 100% | 0.063 | - |
| two_service_periods | 3 | filed | 10/10 | 100% | 100% | 100% | 100% | 0.071 | - |
