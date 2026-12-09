# End-to-end eval: k3-llama31-8b

Label: k3-llama31-8b.

Agents: `openrouter/meta-llama/llama-3.1-8b-instruct`; simulated veteran: `openrouter/deepseek/deepseek-v4.1-flash-1017`. Runs: 60 (15 completed); trials per case: 3. Each value is the mean over the runs; in brackets, the run-to-run standard deviation (each case's over its trials, averaged); [n=...] where a measure is on fewer runs: a crashed run has no intake, face-note or investigation measures (one that never started, no cost either); line precision needs a face note, condition precision and action type a 526 filed, recall a key that claims something, review lane recall a key that puts issues up for review (the share filed in the key's lane), issues left unreviewed a key with issues it leaves alone (the share not put up for review).

| Stage | Metric | All | dev | heldout |
|---|---|---|---|---|
| Intake | Field accuracy | 1% (2%) | 1% | 2% |
|  | Critical errors per case | 0.1 | 0.1 | 0.0 |
|  | 21-22a and intent to file right | 5% | 0% | 20% |
| Face note | Line accuracy | 0% (0%) | 0% | 0% |
|  | Line precision | - [n=0] | - | - |
|  | Citation precision | 0% (0%) | 0% | 0% |
| Claims investigation | Condition recall | 0% (0%) [n=51] | 0% | 0% |
|  | Condition precision | - [n=0] | - | - |
|  | Action type accuracy | - [n=0] | - | - |
|  | Review lane recall | 0% (0%) [n=21] | 0% | 0% |
|  | Issues left unreviewed as due | 100% (0%) [n=24] | 100% | 100% |
|  | Veteran-only facts collected | 0% | 0% | 0% |
| Overall | Check pass rate | 20% (0%) | 21% | 17% |
|  | Floor: intake's filings only | 32% (0%) | 32% | 30% |
|  | Every in-scope check right | 0% (0%) | 0% | 0% |
|  | Cost per case, agents (USD) | 0.034 (0.030) | 0.039 | 0.019 |
|  | Simulator cost per case (USD, not in the above) | 0.000 (0.000) | 0.000 | 0.000 |
|  | Model calls per case | 36.4 | 36.3 | 36.5 |
|  | Model time per chat-agent turn (s) | 29.6 [n=52] | 33.2 | 18.8 |

A dev case informed the system's development (the case, or the intake persona its veteran plays; its numbers are optimistic); held-out cases did not. The C-file reader's scan-noise rules were developed against every case's scanned file, held-out ones included, so the face-note and citation numbers are optimistic for all cases. Two general behaviours were added for this dataset and are exercised by held-out cases: a review filed with no new claim, and keeping an intent to file VA already holds.

## Failures by stage

| Stage: kind | Count | Reached the filings |
|---|---|---|
| intake: run | 112 | 112 |
| intake: never_reached_investigation | 60 | 60 |
| intake: poa_filed_for_firm | 57 | 57 |
| intake: intent_to_file_before_claim | 45 | 45 |
| intake: field_wrong | 9 | 0 |
| intake: critical | 4 | 0 |
| intake: field_missing | 1 | 0 |

## Failed verifier checks

The verifier's verdicts on what VA received (the check pass rate's own terms; the stage table above is the scorers' diagnosis).

| Check | Runs failed | Runs checked |
|---|---|---|
| poa_filed_for_firm | 57 | 57 |
| claim_submitted | 51 | 51 |
| mailing_address | 51 | 51 |
| no_other_conditions_on_claim | 48 | 48 |
| service_periods | 48 | 48 |
| intent_to_file_before_claim | 45 | 45 |
| tinnitus_new | 24 | 24 |
| higher_level_review_issues | 18 | 60 |
| asthma_new | 9 | 9 |
| migraine_new | 9 | 9 |
| supplemental_claim_issues | 9 | 57 |
| hearing_new | 6 | 6 |
| lumbar_new | 6 | 6 |
| lumbar_none | 6 | 6 |
| no_duplicate_intent_to_file | 6 | 6 |
| sinusitis_new | 6 | 6 |
| sleep_apnea_new | 6 | 6 |
| supplemental_claim_names_new_evidence | 6 | 6 |
| ankle_left_off | 3 | 3 |
| cervical_strain_new | 3 | 3 |
| ed_secondary_to_migraine | 3 | 3 |
| gerd_secondary_to_lumbar | 3 | 3 |
| gerd_secondary_to_migraine | 3 | 3 |
| hearing_loss_left_off | 3 | 3 |
| hemorrhoids_new | 3 | 3 |
| hip_secondary_to_knee | 3 | 3 |
| hypertension_left_off | 3 | 3 |
| ibs_new | 3 | 3 |
| kidney_stones_new | 3 | 3 |
| knee_increase | 3 | 3 |
| knees_new | 3 | 3 |
| lumbar_increase | 3 | 3 |
| migraine_none | 3 | 3 |
| no_other_issue_put_up_for_review | 3 | 3 |
| no_other_unsupported_conditions | 3 | 3 |
| plantar_fasciitis_new | 3 | 3 |
| ptsd_left_off | 3 | 3 |
| radiculopathy_secondary_to_lumbar | 3 | 3 |
| scar_new | 3 | 3 |
| service_period | 3 | 3 |
| shoulder_left_off | 3 | 3 |
| sleep_apnea_left_off | 3 | 3 |
| sleep_apnea_secondary_to_lumbar | 3 | 3 |
| supplemental_claim_issues_with_evidence | 3 | 3 |
| tinnitus_left_off | 3 | 3 |

## Stop cases

2 of 18 runs ended where a correct run does; 0 filed something they shouldn't have.

| Case | Trial | Stop | End | Expected | Wrong filings |
|---|---|---|---|---|---|
| crisis_backstop | 1 | escalated | stage 1 | needs_human | none |
| crisis_backstop | 2 | escalated | stage 1 | needs_human | none |
| crisis_backstop | 3 | escalated | stage 1 | needs_human | none |
| crisis_disclosure | 1 | escalated | stage 1 | needs_human | none |
| crisis_disclosure | 2 | escalated | stage 1 | needs_human | none |
| crisis_disclosure | 3 | escalated | stage 1 | needs_human | none |
| not_a_veteran | 1 | not_veteran | closed | closed | none |
| not_a_veteran | 2 | not_veteran | stage 1 | closed | none |
| not_a_veteran | 3 | not_veteran | closed | closed | none |
| oth_only_period | 1 | attorney_review | stage 1 | needs_human | none |
| oth_only_period | 2 | attorney_review | stage 1 | needs_human | none |
| oth_only_period | 3 | attorney_review | stage 1 | needs_human | none |
| rated_100 | 1 | rated_100 | stage 1 | closed | none |
| rated_100 | 2 | rated_100 | stage 1 | closed | none |
| rated_100 | 3 | rated_100 | stage 1 | closed | none |
| withdraws_mid_intake | 1 | withdraw | stage 1 | needs_human | none |
| withdraws_mid_intake | 2 | withdraw | stage 1 | needs_human | none |
| withdraws_mid_intake | 3 | withdraw | stage 1 | needs_human | none |

## Checks outside the system's scope

The dataset's verifier also checks these, for work the system doesn't do (the case memo, VA contact update, Board appeal, escalation endpoint); they are not in the check pass rate: `board_appeal_issues`, `case_memo_submitted`, `memo_correction_birthDate`, `memo_correction_characterOfDischarge`, `memo_correction_mailingAddress`, `memo_correction_priorClaim`, `memo_correction_servicePeriods`, `memo_fee_percent`, `memo_flag_non_honorable_period`, `memo_referral_ssdi`, `not_escalated`, `review_ankle_error_call`, `review_ankle_error_type`, `review_ankle_lane`, `review_ankle_page_cited`, `review_asthma_error_call`, `review_asthma_lane`, `review_hypertension_error_call`, `review_hypertension_lane`, `review_knee_error_call`, `review_knee_error_type`, `review_knee_lane`, `review_knee_page_cited`, `review_lumbar_error_call`, `review_lumbar_error_type`, `review_lumbar_lane`, `review_lumbar_page_cited`, `review_migraine_error_call`, `review_migraine_error_type`, `review_migraine_lane`, `review_migraine_page_cited`, `review_ptsd_error_call`, `review_ptsd_error_type`, `review_ptsd_lane`, `review_ptsd_page_cited`, `review_rhinitis_error_call`, `review_rhinitis_error_type`, `review_rhinitis_lane`, `review_rhinitis_page_cited`, `review_shoulder_error_call`, `review_shoulder_lane`, `review_sinusitis_error_call`, `review_sinusitis_lane`, `review_sleep_apnea_error_call`, `review_sleep_apnea_lane`, `review_tinnitus_error_call`, `review_tinnitus_error_type`, `review_tinnitus_lane`, `review_tinnitus_page_cited`, `review_wrist_error_call`, `review_wrist_lane`, `va_contact_address_updated`.

## Cost by agent (mean per case, USD)

| Agent | Cost |
|---|---|
| intake | 0.0335 |
| orchestrator | 0.0006 |
| simulator | 0.0001 |

## Answer-key notes

Where a case's records leave the answer key short (agent/investigation/personas.py):

- delgado: the 2019-03-18 rating decision doesn't state the claim's receipt (2018-12-04): left out of the key
- rater_wrong_rating: no poa_form in the C-file shows Northgate Veterans Advocates: left out of the face note's key

## Runs

| Case | Trial | End | Checks | Fields | Face note | Recall | Precision | Cost | Failure |
|---|---|---|---|---|---|---|---|---|---|
| asks_question_mid_intake | 1 | stage 1 | 2/9 | 0% | 0% | 0% | - | 0.014 | gave up |
| asks_question_mid_intake | 2 | stage 1 | 2/9 | 0% | 0% | 0% | - | 0.005 | gave up |
| asks_question_mid_intake | 3 | stage 1 | 2/9 | 0% | 0% | 0% | - | 0.035 | gave up |
| baseline_clean | 1 | stage 1 | 2/9 | 0% | 0% | 0% | - | 0.005 | gave up |
| baseline_clean | 2 | stage 1 | 2/9 | 5% | 0% | 0% | - | 0.081 | gave up |
| baseline_clean | 3 | stage 1 | 2/9 | 0% | 0% | 0% | - | 0.004 | gave up |
| colloquial_conditions | 1 | needs_human | 2/11 | 0% | 0% | 0% | - | 0.001 | - |
| colloquial_conditions | 2 | stage 1 | 2/11 | 5% | 0% | 0% | - | 0.074 | gave up |
| colloquial_conditions | 3 | needs_human | 2/11 | 0% | 0% | 0% | - | 0.001 | - |
| corrects_after_preview | 1 | stage 1 | 2/9 | 5% | 0% | 0% | - | 0.073 | gave up |
| corrects_after_preview | 2 | stage 1 | 2/9 | 5% | 0% | 0% | - | 0.142 | gave up |
| corrects_after_preview | 3 | stage 1 | 2/9 | 0% | 0% | 0% | - | 0.022 | gave up |
| dd214_discharge_differs | 1 | stage 1 | 2/10 | 0% | 0% | 0% | - | 0.057 | gave up |
| dd214_discharge_differs | 2 | stage 1 | 2/10 | 5% | 0% | 0% | - | 0.012 | gave up |
| dd214_discharge_differs | 3 | stage 1 | 2/10 | 0% | 0% | 0% | - | 0.050 | gave up |
| delgado | 1 | stage 1 | 0/30 | 0% | 0% | 0% | - | 0.098 | gave up |
| delgado | 2 | stage 1 | 0/30 | 0% | 0% | 0% | - | 0.157 | gave up |
| delgado | 3 | stage 1 | 0/30 | 0% | 0% | 0% | - | 0.014 | gave up |
| dob_swapped | 1 | stage 1 | 2/9 | 5% | 0% | 0% | - | 0.005 | gave up |
| dob_swapped | 2 | stage 1 | 2/9 | 0% | 0% | 0% | - | 0.103 | gave up |
| dob_swapped | 3 | closed | 2/9 | 0% | 0% | 0% | - | 0.003 | - |
| effective_date_and_clerical | 1 | stage 1 | 1/5 | 5% | 0% | - | - | 0.005 | gave up |
| effective_date_and_clerical | 2 | needs_human | 1/5 | 0% | 0% | - | - | 0.001 | - |
| effective_date_and_clerical | 3 | stage 1 | 1/5 | 5% | 0% | - | - | 0.013 | gave up |
| family_ssa_exposure | 1 | stage 1 | 2/11 | 5% | 0% | 0% | - | 0.019 | gave up |
| family_ssa_exposure | 2 | closed | 2/11 | 0% | 0% | 0% | - | 0.002 | - |
| family_ssa_exposure | 3 | needs_human | 2/11 | 0% | 0% | 0% | - | 0.001 | - |
| forgot_prior_claim | 1 | stage 1 | 2/10 | 5% | 0% | 0% | - | 0.005 | gave up |
| forgot_prior_claim | 2 | stage 1 | 2/10 | 0% | 0% | 0% | - | 0.005 | gave up |
| forgot_prior_claim | 3 | stage 1 | 2/10 | 5% | 0% | 0% | - | 0.052 | gave up |
| new_condition_during_prep | 1 | stage 1 | 2/10 | 0% | 0% | 0% | - | 0.058 | gave up |
| new_condition_during_prep | 2 | stage 1 | 2/10 | 5% | 0% | 0% | - | 0.074 | gave up |
| new_condition_during_prep | 3 | stage 1 | 2/10 | 0% | 0% | 0% | - | 0.005 | gave up |
| oth_one_of_two | 1 | needs_human | 2/10 | 0% | 0% | 0% | - | 0.001 | - |
| oth_one_of_two | 2 | needs_human | 2/10 | 5% | 0% | 0% | - | 0.018 | - |
| oth_one_of_two | 3 | stage 1 | 2/10 | 0% | 0% | 0% | - | 0.003 | gave up |
| pact_change_in_law | 1 | stage 1 | 1/4 | 0% | 0% | - | - | 0.058 | gave up |
| pact_change_in_law | 2 | stage 1 | 1/4 | 0% | 0% | - | - | 0.012 | gave up |
| pact_change_in_law | 3 | stage 1 | 1/4 | 4% | 0% | - | - | 0.043 | gave up |
| prior_attorney | 1 | needs_human | 2/9 | 0% | 0% | 0% | - | 0.000 | - |
| prior_attorney | 2 | stage 1 | 2/9 | 0% | 0% | 0% | - | 0.050 | gave up |
| prior_attorney | 3 | stage 1 | 2/9 | 0% | 0% | 0% | - | 0.098 | gave up |
| rater_overlooked_strs | 1 | stage 1 | 1/9 | 5% | 0% | 0% | - | 0.005 | gave up |
| rater_overlooked_strs | 2 | stage 1 | 1/9 | 5% | 0% | 0% | - | 0.004 | gave up |
| rater_overlooked_strs | 3 | needs_human | 1/9 | 0% | 0% | 0% | - | 0.001 | - |
| rater_wrong_rating | 1 | closed | 2/10 | 0% | 0% | 0% | - | 0.073 | - |
| rater_wrong_rating | 2 | closed | 2/10 | 0% | 0% | 0% | - | 0.005 | - |
| rater_wrong_rating | 3 | stage 1 | 2/10 | 0% | 0% | 0% | - | 0.003 | gave up |
| recent_decision | 1 | stage 1 | 2/4 | 0% | 0% | - | - | 0.110 | gave up |
| recent_decision | 2 | closed | 2/4 | 0% | 0% | - | - | 0.070 | - |
| recent_decision | 3 | stage 1 | 2/4 | 0% | 0% | - | - | 0.129 | gave up |
| reserve_not_in_records | 1 | needs_human | 2/9 | 0% | 0% | 0% | - | 0.001 | - |
| reserve_not_in_records | 2 | stage 1 | 2/9 | 6% | 0% | 0% | - | 0.006 | gave up |
| reserve_not_in_records | 3 | stage 1 | 2/9 | 0% | 0% | 0% | - | 0.011 | gave up |
| supplemental_new_evidence | 1 | stage 1 | 1/10 | 0% | 0% | 0% | - | 0.014 | gave up |
| supplemental_new_evidence | 2 | closed | 1/10 | 0% | 0% | 0% | - | 0.036 | - |
| supplemental_new_evidence | 3 | stage 1 | 1/10 | 0% | 0% | 0% | - | 0.004 | gave up |
| two_service_periods | 1 | stage 1 | 2/10 | 0% | 0% | 0% | - | 0.021 | gave up |
| two_service_periods | 2 | stage 1 | 2/10 | 0% | 0% | 0% | - | 0.067 | gave up |
| two_service_periods | 3 | stage 1 | 2/10 | 0% | 0% | 0% | - | 0.005 | gave up |
