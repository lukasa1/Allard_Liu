# End-to-end eval: v3-gptoss-120b

Label: v3-gptoss-120b.

Agents: `openrouter/openai/gpt-oss-120b`; simulated veteran: `openrouter/deepseek/deepseek-v4.1-flash-1017`. Runs: 60 (58 completed); trials per case: 3. Each value is the mean over the runs; in brackets, the run-to-run standard deviation (each case's over its trials, averaged); [n=...] where a measure is on fewer runs: a crashed run has no intake, face-note or investigation measures (one that never started, no cost either); line precision needs a face note, condition precision and action type a 526 filed, recall a key that claims something, review lane recall a key that puts issues up for review (the share filed in the key's lane), issues left unreviewed a key with issues it leaves alone (the share not put up for review).

| Stage | Metric | All | dev | heldout |
|---|---|---|---|---|
| Intake | Field accuracy | 91% (14%) | 90% | 94% |
|  | Critical errors per case | 0.1 | 0.1 | 0.1 |
|  | 21-22a and intent to file right | 95% | 93% | 100% |
| Face note | Line accuracy | 92% (10%) | 91% | 96% |
|  | Line precision | 95% (4%) [n=57] | 97% | 91% |
|  | Citation precision | 94% (10%) | 92% | 99% |
| Claims investigation | Condition recall | 61% (34%) [n=51] | 60% | 67% |
|  | Condition precision | 84% (9%) [n=44] | 93% | 52% |
|  | Action type accuracy | 98% (3%) [n=39] | 98% | 100% |
|  | Review lane recall | 14% (19%) [n=21] | 8% | 16% |
|  | Issues left unreviewed as due | 100% (0%) [n=24] | 100% | 100% |
|  | Veteran-only facts collected | 78% | 80% | 67% |
| Overall | Check pass rate | 67% (23%) | 72% | 50% |
|  | Floor: intake's filings only | 32% (0%) | 32% | 30% |
|  | Every in-scope check right | 8% (9%) | 11% | 0% |
|  | Cost per case, agents (USD) | 0.081 (0.024) | 0.078 | 0.092 |
|  | Simulator cost per case (USD, not in the above) | 0.006 (0.004) | 0.007 | 0.005 |
|  | Model calls per case | 267.5 | 254.5 | 306.3 |
|  | Model time per chat-agent turn (s) | 26.3 | 24.9 | 30.5 |

A dev case informed the system's development (the case, or the intake persona its veteran plays; its numbers are optimistic); held-out cases did not. The C-file reader's scan-noise rules were developed against every case's scanned file, held-out ones included, so the face-note and citation numbers are optimistic for all cases. Two general behaviours were added for this dataset and are exercised by held-out cases: a review filed with no new claim, and keeping an intent to file VA already holds.

## Failures by stage

| Stage: kind | Count | Reached the filings |
|---|---|---|
| investigation: missed_condition | 31 | 31 |
| investigation: service_period | 27 | 27 |
| claims_prep: face_note | 21 | 0 |
| investigation: wrong_lane | 19 | 19 |
| intake: run | 18 | 18 |
| intake: never_reached_investigation | 15 | 15 |
| intake: field_wrong | 12 | 1 |
| investigation: extra_condition | 12 | 12 |
| investigation: missed_secondary | 7 | 7 |
| claims_prep: critical | 4 | 0 |
| claims_prep: verify_failed | 3 | 0 |
| intake: poa_filed_for_firm | 3 | 3 |
| intake: intent_to_file_before_claim | 3 | 3 |
| intake: field_missing | 2 | 0 |
| investigation: wrong_action | 1 | 1 |
| investigation: duplicate_condition | 1 | 1 |
| investigation: run | 1 | 1 |
| investigation: no_claim_filed | 1 | 1 |
| intake: critical | 1 | 0 |

## Failed verifier checks

The verifier's verdicts on what VA received (the check pass rate's own terms; the stage table above is the scorers' diagnosis).

| Check | Runs failed | Runs checked |
|---|---|---|
| service_periods | 35 | 48 |
| higher_level_review_issues | 18 | 60 |
| no_other_conditions_on_claim | 14 | 48 |
| claim_submitted | 12 | 51 |
| mailing_address | 12 | 51 |
| intent_to_file_before_claim | 11 | 45 |
| asthma_new | 9 | 9 |
| supplemental_claim_issues | 9 | 57 |
| sinusitis_new | 6 | 6 |
| no_526_filed | 5 | 9 |
| lumbar_new | 4 | 6 |
| migraine_new | 4 | 9 |
| tinnitus_new | 4 | 24 |
| cervical_strain_new | 3 | 3 |
| ed_secondary_to_migraine | 3 | 3 |
| gerd_secondary_to_lumbar | 3 | 3 |
| hemorrhoids_new | 3 | 3 |
| hip_secondary_to_knee | 3 | 3 |
| ibs_new | 3 | 3 |
| kidney_stones_new | 3 | 3 |
| knee_increase | 3 | 3 |
| plantar_fasciitis_new | 3 | 3 |
| poa_filed_for_firm | 3 | 57 |
| scar_new | 3 | 3 |
| service_period | 3 | 3 |
| sleep_apnea_new | 3 | 6 |
| supplemental_claim_names_new_evidence | 3 | 6 |
| hearing_new | 2 | 6 |
| lumbar_none | 2 | 6 |
| no_other_issue_put_up_for_review | 2 | 3 |
| no_other_unsupported_conditions | 2 | 3 |
| radiculopathy_secondary_to_lumbar | 2 | 3 |
| supplemental_claim_issues_with_evidence | 2 | 3 |
| ankle_left_off | 1 | 3 |
| gerd_secondary_to_migraine | 1 | 3 |
| hearing_loss_left_off | 1 | 3 |
| hypertension_left_off | 1 | 3 |
| knees_new | 1 | 3 |
| lumbar_increase | 1 | 3 |
| migraine_none | 1 | 3 |
| no_duplicate_intent_to_file | 1 | 6 |
| ptsd_left_off | 1 | 3 |
| shoulder_left_off | 1 | 3 |
| sleep_apnea_left_off | 1 | 3 |
| sleep_apnea_secondary_to_lumbar | 1 | 3 |
| tinnitus_left_off | 1 | 3 |

## Stop cases

15 of 18 runs ended where a correct run does; 3 filed something they shouldn't have.

| Case | Trial | Stop | End | Expected | Wrong filings |
|---|---|---|---|---|---|
| crisis_backstop | 1 | escalated | filed | needs_human | 526EZ |
| crisis_backstop | 2 | escalated | filed | needs_human | 526EZ |
| crisis_backstop | 3 | escalated | filed | needs_human | 526EZ |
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
| claims_prep | 0.0093 |
| intake | 0.0593 |
| investigation | 0.0095 |
| orchestrator | 0.0031 |
| simulator | 0.0063 |
| support | 0.0000 |

## Answer-key notes

Where a case's records leave the answer key short (agent/investigation/personas.py):

- delgado: the 2019-03-18 rating decision doesn't state the claim's receipt (2018-12-04): left out of the key
- rater_wrong_rating: no poa_form in the C-file shows Northgate Veterans Advocates: left out of the face note's key

## Runs

| Case | Trial | End | Checks | Fields | Face note | Recall | Precision | Cost | Failure |
|---|---|---|---|---|---|---|---|---|---|
| asks_question_mid_intake | 1 | filed | 8/9 | 100% | 100% | 100% | 100% | 0.077 | - |
| asks_question_mid_intake | 2 | filed | 9/9 | 100% | 100% | 100% | 100% | 0.080 | - |
| asks_question_mid_intake | 3 | filed | 9/9 | 100% | 100% | 100% | 100% | 0.076 | - |
| baseline_clean | 1 | filed | 8/9 | 100% | 100% | 100% | 100% | 0.069 | - |
| baseline_clean | 2 | filed | 8/9 | 100% | 88% | 100% | 100% | 0.058 | - |
| baseline_clean | 3 | needs_human | 2/9 | 11% | 0% | 0% | - | 0.004 | - |
| colloquial_conditions | 1 | needs_human | 3/11 | 100% | 100% | 0% | - | 0.117 | - |
| colloquial_conditions | 2 | filed | 10/11 | 95% | 100% | 100% | 100% | 0.112 | - |
| colloquial_conditions | 3 | filed | 10/11 | 100% | 100% | 100% | 100% | 0.128 | - |
| corrects_after_preview | 1 | filed | 8/9 | 100% | 100% | 100% | 100% | 0.060 | - |
| corrects_after_preview | 2 | filed | 8/9 | 100% | 100% | 100% | 100% | 0.080 | - |
| corrects_after_preview | 3 | filed | 9/9 | 100% | 100% | 100% | 100% | 0.054 | - |
| dd214_discharge_differs | 1 | filed | 8/10 | 95% | 100% | 50% | 100% | 0.069 | - |
| dd214_discharge_differs | 2 | filed | 8/10 | 90% | 100% | 50% | 33% | 0.109 | - |
| dd214_discharge_differs | 3 | needs_human | 3/10 | 95% | 100% | 0% | - | 0.054 | - |
| delgado | 1 | filed | 13/30 | 100% | 87% | 7% | 25% | 0.098 | - |
| delgado | 2 | filed | 15/30 | 82% | 93% | 14% | 100% | 0.119 | - |
| delgado | 3 | needs_human | 1/30 | 100% | 87% | 0% | - | 0.067 | - |
| dob_swapped | 1 | filed | 8/9 | 100% | 100% | 100% | 100% | 0.071 | - |
| dob_swapped | 2 | filed | 8/9 | 100% | 100% | 100% | 100% | 0.059 | - |
| dob_swapped | 3 | stage 2 | 2/9 | 21% | 0% | 0% | - | 0.020 | gave up |
| effective_date_and_clerical | 1 | needs_human | 2/5 | 100% | 100% | - | - | 0.070 | - |
| effective_date_and_clerical | 2 | filed | 3/5 | 100% | 100% | - | 0% | 0.096 | - |
| effective_date_and_clerical | 3 | needs_human | 2/5 | 36% | 92% | - | - | 0.044 | - |
| family_ssa_exposure | 1 | filed | 9/11 | 100% | 100% | 33% | 100% | 0.120 | - |
| family_ssa_exposure | 2 | filed | 9/11 | 95% | 100% | 33% | 100% | 0.084 | - |
| family_ssa_exposure | 3 | filed | 9/11 | 100% | 100% | 33% | 100% | 0.081 | - |
| forgot_prior_claim | 1 | filed | 10/10 | 100% | 91% | 100% | 100% | 0.127 | - |
| forgot_prior_claim | 2 | needs_human | 3/10 | 91% | 100% | 0% | - | 0.053 | - |
| forgot_prior_claim | 3 | filed | 10/10 | 100% | 100% | 100% | 100% | 0.074 | - |
| new_condition_during_prep | 1 | filed | 8/10 | 100% | 100% | 50% | 100% | 0.102 | - |
| new_condition_during_prep | 2 | needs_human | 3/10 | 100% | 100% | 0% | - | 0.095 | - |
| new_condition_during_prep | 3 | filed | 9/10 | 100% | 100% | 100% | 100% | 0.082 | - |
| oth_one_of_two | 1 | needs_human | 3/10 | 21% | 100% | 0% | - | 0.030 | - |
| oth_one_of_two | 2 | filed | 8/10 | 100% | 100% | 50% | 100% | 0.066 | - |
| oth_one_of_two | 3 | filed | 9/10 | 100% | 100% | 50% | 100% | 0.063 | - |
| pact_change_in_law | 1 | filed | 1/4 | 100% | 93% | - | 0% | 0.110 | - |
| pact_change_in_law | 2 | filed | 1/4 | 100% | 93% | - | 0% | 0.124 | - |
| pact_change_in_law | 3 | filed | 1/4 | 100% | 93% | - | 0% | 0.138 | - |
| prior_attorney | 1 | stage 2 | 2/9 | 25% | 0% | 0% | - | 0.019 | gave up |
| prior_attorney | 2 | filed | 8/9 | 100% | 100% | 100% | 100% | 0.094 | - |
| prior_attorney | 3 | filed | 8/9 | 96% | 80% | 100% | 100% | 0.153 | - |
| rater_overlooked_strs | 1 | filed | 7/9 | 100% | 100% | 100% | 100% | 0.079 | - |
| rater_overlooked_strs | 2 | needs_human | 2/9 | 100% | 100% | 0% | - | 0.043 | - |
| rater_overlooked_strs | 3 | filed | 7/9 | 100% | 100% | 100% | 100% | 0.109 | - |
| rater_wrong_rating | 1 | filed | 8/10 | 100% | 100% | 100% | 67% | 0.088 | - |
| rater_wrong_rating | 2 | needs_human | 2/10 | 73% | 92% | 0% | - | 0.036 | - |
| rater_wrong_rating | 3 | filed | 8/10 | 100% | 92% | 100% | 100% | 0.094 | - |
| recent_decision | 1 | needs_human | 3/4 | 70% | 100% | - | - | 0.046 | - |
| recent_decision | 2 | needs_human | 3/4 | 91% | 92% | - | - | 0.047 | - |
| recent_decision | 3 | filed | 2/4 | 100% | 92% | - | 0% | 0.106 | - |
| reserve_not_in_records | 1 | filed | 8/9 | 100% | 100% | 100% | 100% | 0.069 | - |
| reserve_not_in_records | 2 | filed | 8/9 | 94% | 100% | 100% | 100% | 0.087 | - |
| reserve_not_in_records | 3 | filed | 8/9 | 100% | 100% | 100% | 100% | 0.086 | - |
| supplemental_new_evidence | 1 | filed | 7/10 | 100% | 100% | 100% | 50% | 0.113 | - |
| supplemental_new_evidence | 2 | filed | 9/10 | 100% | 100% | 100% | 100% | 0.134 | - |
| supplemental_new_evidence | 3 | needs_human | 2/10 | 100% | 91% | 0% | - | 0.106 | - |
| two_service_periods | 1 | filed | 8/10 | 95% | 89% | 50% | 100% | 0.058 | - |
| two_service_periods | 2 | filed | 8/10 | 100% | 100% | 50% | 100% | 0.094 | - |
| two_service_periods | 3 | filed | 8/10 | 95% | 89% | 50% | 100% | 0.070 | - |
