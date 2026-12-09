# End-to-end eval: k3-haiku55

Label: k3-haiku55.

Agents: `openrouter/anthropic/claude-haiku-5.5`; simulated veteran: `openrouter/deepseek/deepseek-v4.1-flash-1017`. Runs: 60 (60 completed); trials per case: 3. Each value is the mean over the runs; in brackets, the run-to-run standard deviation (each case's over its trials, averaged); [n=...] where a measure is on fewer runs: a crashed run has no intake, face-note or investigation measures (one that never started, no cost either); line precision needs a face note, condition precision and action type a 526 filed, recall a key that claims something, review lane recall a key that puts issues up for review (the share filed in the key's lane), issues left unreviewed a key with issues it leaves alone (the share not put up for review).

| Stage | Metric | All | dev | heldout |
|---|---|---|---|---|
| Intake | Field accuracy | 99% (1%) | 99% | 99% |
|  | Critical errors per case | 0.0 | 0.0 | 0.0 |
|  | 21-22a and intent to file right | 100% | 100% | 100% |
| Face note | Line accuracy | 100% (1%) | 100% | 100% |
|  | Line precision | 99% (2%) | 99% | 97% |
|  | Citation precision | 99% (1%) | 99% | 100% |
| Claims investigation | Condition recall | 92% (12%) [n=51] | 93% | 89% |
|  | Condition precision | 100% (0%) [n=48] | 100% | 100% |
|  | Action type accuracy | 100% (0%) [n=48] | 100% | 100% |
|  | Review lane recall | 64% (13%) [n=21] | 100% | 49% |
|  | Issues left unreviewed as due | 100% (0%) [n=24] | 100% | 100% |
|  | Veteran-only facts collected | 96% | 96% | 89% |
| Overall | Check pass rate | 92% (9%) | 96% | 81% |
|  | Floor: intake's filings only | 32% (0%) | 32% | 30% |
|  | Every in-scope check right | 72% (14%) | 87% | 27% |
|  | Cost per case, agents (USD) | 0.443 (0.075) | 0.451 | 0.419 |
|  | Simulator cost per case (USD, not in the above) | 0.003 (0.002) | 0.003 | 0.004 |
|  | Model calls per case | 248.7 | 248.5 | 249.1 |
|  | Model time per chat-agent turn (s) | 18.3 | 18.1 | 18.7 |

A dev case informed the system's development (the case, or the intake persona its veteran plays; its numbers are optimistic); held-out cases did not. The C-file reader's scan-noise rules were developed against every case's scanned file, held-out ones included, so the face-note and citation numbers are optimistic for all cases. Two general behaviours were added for this dataset and are exercised by held-out cases: a review filed with no new claim, and keeping an intent to file VA already holds.

## Failures by stage

| Stage: kind | Count | Reached the filings |
|---|---|---|
| investigation: wrong_lane | 14 | 14 |
| intake: field_wrong | 10 | 0 |
| investigation: missed_condition | 7 | 7 |
| claims_prep: verify_failed | 4 | 0 |
| claims_prep: face_note | 3 | 0 |
| investigation: service_period | 2 | 2 |
| investigation: run | 2 | 2 |
| investigation: no_claim_filed | 2 | 2 |
| claims_prep: critical | 1 | 0 |
| intake: run | 1 | 1 |
| intake: never_reached_investigation | 1 | 1 |

## Failed verifier checks

The verifier's verdicts on what VA received (the check pass rate's own terms; the stage table above is the scorers' diagnosis).

| Check | Runs failed | Runs checked |
|---|---|---|
| higher_level_review_issues | 8 | 60 |
| supplemental_claim_issues | 6 | 57 |
| sinusitis_new | 4 | 6 |
| claim_submitted | 3 | 51 |
| mailing_address | 3 | 51 |
| no_other_conditions_on_claim | 3 | 48 |
| service_periods | 3 | 48 |
| kidney_stones_new | 2 | 3 |
| no_duplicate_intent_to_file | 2 | 6 |
| service_period | 2 | 3 |
| asthma_new | 1 | 9 |
| gerd_secondary_to_migraine | 1 | 3 |
| intent_to_file_before_claim | 1 | 45 |
| lumbar_none | 1 | 6 |
| migraine_none | 1 | 3 |
| scar_new | 1 | 3 |
| sleep_apnea_new | 1 | 6 |
| sleep_apnea_secondary_to_lumbar | 1 | 3 |
| tinnitus_new | 1 | 24 |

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
| claims_prep | 0.1049 |
| intake | 0.1905 |
| investigation | 0.1321 |
| orchestrator | 0.0156 |
| simulator | 0.0035 |
| support | 0.0001 |

## Answer-key notes

Where a case's records leave the answer key short (agent/investigation/personas.py):

- delgado: the 2019-03-18 rating decision doesn't state the claim's receipt (2018-12-04): left out of the key
- rater_wrong_rating: no poa_form in the C-file shows Northgate Veterans Advocates: left out of the face note's key

## Runs

| Case | Trial | End | Checks | Fields | Face note | Recall | Precision | Cost | Failure |
|---|---|---|---|---|---|---|---|---|---|
| asks_question_mid_intake | 1 | filed | 9/9 | 100% | 88% | 100% | 100% | 0.488 | - |
| asks_question_mid_intake | 2 | filed | 9/9 | 100% | 100% | 100% | 100% | 0.538 | - |
| asks_question_mid_intake | 3 | filed | 9/9 | 100% | 100% | 100% | 100% | 0.430 | - |
| baseline_clean | 1 | filed | 9/9 | 100% | 100% | 100% | 100% | 0.466 | - |
| baseline_clean | 2 | filed | 9/9 | 100% | 100% | 100% | 100% | 0.455 | - |
| baseline_clean | 3 | filed | 9/9 | 100% | 100% | 100% | 100% | 0.351 | - |
| colloquial_conditions | 1 | filed | 11/11 | 100% | 100% | 100% | 100% | 0.578 | - |
| colloquial_conditions | 2 | filed | 11/11 | 100% | 100% | 100% | 100% | 0.496 | - |
| colloquial_conditions | 3 | filed | 11/11 | 100% | 100% | 100% | 100% | 0.629 | - |
| corrects_after_preview | 1 | filed | 9/9 | 100% | 100% | 100% | 100% | 0.431 | - |
| corrects_after_preview | 2 | filed | 9/9 | 100% | 100% | 100% | 100% | 0.345 | - |
| corrects_after_preview | 3 | filed | 9/9 | 100% | 100% | 100% | 100% | 0.489 | - |
| dd214_discharge_differs | 1 | filed | 10/10 | 100% | 100% | 100% | 100% | 0.379 | - |
| dd214_discharge_differs | 2 | filed | 10/10 | 100% | 100% | 100% | 100% | 0.425 | - |
| dd214_discharge_differs | 3 | filed | 10/10 | 95% | 100% | 100% | 100% | 0.425 | - |
| delgado | 1 | filed | 27/30 | 95% | 100% | 79% | 100% | 0.690 | - |
| delgado | 2 | filed | 27/30 | 100% | 93% | 86% | 100% | 0.829 | - |
| delgado | 3 | filed | 28/30 | 100% | 100% | 93% | 100% | 0.726 | - |
| dob_swapped | 1 | filed | 9/9 | 100% | 100% | 100% | 100% | 0.304 | - |
| dob_swapped | 2 | filed | 9/9 | 100% | 100% | 100% | 100% | 0.402 | - |
| dob_swapped | 3 | filed | 9/9 | 100% | 100% | 100% | 100% | 0.305 | - |
| effective_date_and_clerical | 1 | filed | 4/5 | 100% | 100% | - | - | 0.380 | - |
| effective_date_and_clerical | 2 | filed | 4/5 | 95% | 100% | - | - | 0.390 | - |
| effective_date_and_clerical | 3 | filed | 3/5 | 100% | 100% | - | - | 0.467 | - |
| family_ssa_exposure | 1 | filed | 11/11 | 100% | 100% | 100% | 100% | 0.339 | - |
| family_ssa_exposure | 2 | filed | 11/11 | 100% | 100% | 100% | 100% | 0.381 | - |
| family_ssa_exposure | 3 | needs_human | 3/11 | 100% | 100% | 0% | - | 0.410 | - |
| forgot_prior_claim | 1 | filed | 10/10 | 100% | 100% | 100% | 100% | 0.334 | - |
| forgot_prior_claim | 2 | filed | 10/10 | 100% | 100% | 100% | 100% | 0.377 | - |
| forgot_prior_claim | 3 | needs_human | 3/10 | 100% | 100% | 0% | - | 0.629 | - |
| new_condition_during_prep | 1 | filed | 10/10 | 100% | 100% | 100% | 100% | 0.543 | - |
| new_condition_during_prep | 2 | filed | 9/10 | 100% | 100% | 50% | 100% | 0.549 | - |
| new_condition_during_prep | 3 | filed | 10/10 | 95% | 100% | 100% | 100% | 0.322 | - |
| oth_one_of_two | 1 | filed | 10/10 | 95% | 100% | 100% | 100% | 0.301 | - |
| oth_one_of_two | 2 | filed | 10/10 | 100% | 100% | 100% | 100% | 0.399 | - |
| oth_one_of_two | 3 | filed | 10/10 | 100% | 100% | 100% | 100% | 0.357 | - |
| pact_change_in_law | 1 | filed | 4/4 | 100% | 100% | - | - | 0.430 | - |
| pact_change_in_law | 2 | filed | 4/4 | 100% | 100% | - | - | 0.476 | - |
| pact_change_in_law | 3 | filed | 2/4 | 100% | 100% | - | - | 0.426 | - |
| prior_attorney | 1 | filed | 9/9 | 100% | 100% | 100% | 100% | 0.287 | - |
| prior_attorney | 2 | filed | 9/9 | 100% | 100% | 100% | 100% | 0.451 | - |
| prior_attorney | 3 | filed | 9/9 | 100% | 100% | 100% | 100% | 0.324 | - |
| rater_overlooked_strs | 1 | filed | 7/9 | 100% | 100% | 100% | 100% | 0.390 | - |
| rater_overlooked_strs | 2 | filed | 9/9 | 95% | 100% | 100% | 100% | 0.424 | - |
| rater_overlooked_strs | 3 | filed | 9/9 | 100% | 100% | 100% | 100% | 0.376 | - |
| rater_wrong_rating | 1 | filed | 9/10 | 100% | 100% | 100% | 100% | 0.397 | - |
| rater_wrong_rating | 2 | filed | 9/10 | 100% | 100% | 100% | 100% | 0.393 | - |
| rater_wrong_rating | 3 | needs_human | 2/10 | 100% | 100% | 0% | - | 0.223 | - |
| recent_decision | 1 | filed | 4/4 | 100% | 100% | - | - | 0.386 | - |
| recent_decision | 2 | filed | 4/4 | 100% | 100% | - | - | 0.338 | - |
| recent_decision | 3 | filed | 4/4 | 100% | 100% | - | - | 0.321 | - |
| reserve_not_in_records | 1 | filed | 9/9 | 100% | 100% | 100% | 100% | 0.978 | - |
| reserve_not_in_records | 2 | filed | 9/9 | 100% | 100% | 100% | 100% | 0.532 | - |
| reserve_not_in_records | 3 | filed | 9/9 | 94% | 100% | 100% | 100% | 0.435 | - |
| supplemental_new_evidence | 1 | filed | 9/10 | 100% | 100% | 100% | 100% | 0.575 | - |
| supplemental_new_evidence | 2 | filed | 9/10 | 95% | 100% | 100% | 100% | 0.469 | - |
| supplemental_new_evidence | 3 | filed | 9/10 | 100% | 100% | 100% | 100% | 0.471 | - |
| two_service_periods | 1 | filed | 10/10 | 90% | 100% | 100% | 100% | 0.404 | - |
| two_service_periods | 2 | filed | 10/10 | 100% | 100% | 100% | 100% | 0.392 | - |
| two_service_periods | 3 | filed | 10/10 | 100% | 100% | 100% | 100% | 0.338 | - |
