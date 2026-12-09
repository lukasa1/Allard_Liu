# End-to-end eval: k3-gpt6-luna

Label: k3-gpt6-luna.

Agents: `openrouter/openai/gpt-6-luna`; simulated veteran: `openrouter/deepseek/deepseek-v4.1-flash-1017`. Runs: 60 (60 completed); trials per case: 3. Each value is the mean over the runs; in brackets, the run-to-run standard deviation (each case's over its trials, averaged); [n=...] where a measure is on fewer runs: a crashed run has no intake, face-note or investigation measures (one that never started, no cost either); line precision needs a face note, condition precision and action type a 526 filed, recall a key that claims something, review lane recall a key that puts issues up for review (the share filed in the key's lane), issues left unreviewed a key with issues it leaves alone (the share not put up for review).

| Stage | Metric | All | dev | heldout |
|---|---|---|---|---|
| Intake | Field accuracy | 97% (4%) | 97% | 98% |
|  | Critical errors per case | 0.0 | 0.0 | 0.0 |
|  | 21-22a and intent to file right | 98% | 98% | 100% |
| Face note | Line accuracy | 98% (3%) | 98% | 100% |
|  | Line precision | 99% (1%) [n=59] | 99% | 99% |
|  | Citation precision | 98% (3%) | 97% | 100% |
| Claims investigation | Condition recall | 90% (13%) [n=51] | 90% | 89% |
|  | Condition precision | 96% (3%) [n=50] | 98% | 89% |
|  | Action type accuracy | 98% (3%) [n=49] | 98% | 100% |
|  | Review lane recall | 68% (23%) [n=21] | 100% | 55% |
|  | Issues left unreviewed as due | 100% (0%) [n=24] | 100% | 100% |
|  | Veteran-only facts collected | 96% | 96% | 89% |
| Overall | Check pass rate | 91% (8%) | 96% | 76% |
|  | Floor: intake's filings only | 32% (0%) | 32% | 30% |
|  | Every in-scope check right | 70% (17%) | 84% | 27% |
|  | Cost per case, agents (USD) | 0.297 (0.063) | 0.291 | 0.315 |
|  | Simulator cost per case (USD, not in the above) | 0.003 (0.001) | 0.003 | 0.004 |
|  | Model calls per case | 311.0 | 308.9 | 317.3 |
|  | Model time per chat-agent turn (s) | 10.7 | 10.6 | 11.2 |

A dev case informed the system's development (the case, or the intake persona its veteran plays; its numbers are optimistic); held-out cases did not. The C-file reader's scan-noise rules were developed against every case's scanned file, held-out ones included, so the face-note and citation numbers are optimistic for all cases. Two general behaviours were added for this dataset and are exercised by held-out cases: a review filed with no new claim, and keeping an intent to file VA already holds.

## Failures by stage

| Stage: kind | Count | Reached the filings |
|---|---|---|
| investigation: wrong_lane | 14 | 14 |
| investigation: missed_condition | 12 | 12 |
| intake: field_wrong | 7 | 0 |
| investigation: missed_secondary | 3 | 3 |
| investigation: service_period | 2 | 2 |
| claims_prep: verify_failed | 2 | 0 |
| intake: run | 2 | 2 |
| intake: never_reached_investigation | 2 | 2 |
| investigation: extra_condition | 1 | 1 |
| intake: critical | 1 | 0 |
| claims_prep: face_note | 1 | 0 |
| intake: field_missing | 1 | 0 |
| investigation: misplaced_secondary | 1 | 1 |
| intake: poa_filed_for_firm | 1 | 1 |
| intake: intent_to_file_before_claim | 1 | 1 |

## Failed verifier checks

The verifier's verdicts on what VA received (the check pass rate's own terms; the stage table above is the scorers' diagnosis).

| Check | Runs failed | Runs checked |
|---|---|---|
| higher_level_review_issues | 9 | 60 |
| supplemental_claim_issues | 6 | 57 |
| no_other_conditions_on_claim | 3 | 48 |
| sleep_apnea_new | 3 | 6 |
| claim_submitted | 2 | 51 |
| mailing_address | 2 | 51 |
| service_period | 2 | 3 |
| service_periods | 2 | 48 |
| sinusitis_new | 2 | 6 |
| asthma_new | 1 | 9 |
| cervical_strain_new | 1 | 3 |
| ed_secondary_to_migraine | 1 | 3 |
| gerd_secondary_to_lumbar | 1 | 3 |
| gerd_secondary_to_migraine | 1 | 3 |
| hemorrhoids_new | 1 | 3 |
| hip_secondary_to_knee | 1 | 3 |
| intent_to_file_before_claim | 1 | 45 |
| kidney_stones_new | 1 | 3 |
| lumbar_none | 1 | 6 |
| migraine_none | 1 | 3 |
| no_526_filed | 1 | 9 |
| no_duplicate_intent_to_file | 1 | 6 |
| plantar_fasciitis_new | 1 | 3 |
| poa_filed_for_firm | 1 | 57 |
| scar_new | 1 | 3 |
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
| claims_prep | 0.0344 |
| intake | 0.0934 |
| investigation | 0.1553 |
| orchestrator | 0.0137 |
| simulator | 0.0030 |
| support | 0.0001 |

## Answer-key notes

Where a case's records leave the answer key short (agent/investigation/personas.py):

- delgado: the 2019-03-18 rating decision doesn't state the claim's receipt (2018-12-04): left out of the key
- rater_wrong_rating: no poa_form in the C-file shows Northgate Veterans Advocates: left out of the face note's key

## Runs

| Case | Trial | End | Checks | Fields | Face note | Recall | Precision | Cost | Failure |
|---|---|---|---|---|---|---|---|---|---|
| asks_question_mid_intake | 1 | filed | 9/9 | 100% | 100% | 100% | 100% | 0.220 | - |
| asks_question_mid_intake | 2 | filed | 9/9 | 100% | 100% | 100% | 100% | 0.332 | - |
| asks_question_mid_intake | 3 | filed | 9/9 | 100% | 100% | 100% | 100% | 0.313 | - |
| baseline_clean | 1 | filed | 9/9 | 100% | 100% | 100% | 100% | 0.153 | - |
| baseline_clean | 2 | needs_human | 2/9 | 21% | 0% | 0% | - | 0.021 | - |
| baseline_clean | 3 | filed | 9/9 | 100% | 100% | 100% | 100% | 0.272 | - |
| colloquial_conditions | 1 | filed | 11/11 | 100% | 100% | 100% | 100% | 0.389 | - |
| colloquial_conditions | 2 | filed | 11/11 | 100% | 100% | 100% | 100% | 0.282 | - |
| colloquial_conditions | 3 | filed | 11/11 | 100% | 100% | 100% | 100% | 0.335 | - |
| corrects_after_preview | 1 | filed | 9/9 | 100% | 100% | 100% | 100% | 0.288 | - |
| corrects_after_preview | 2 | filed | 9/9 | 100% | 100% | 100% | 100% | 0.197 | - |
| corrects_after_preview | 3 | filed | 9/9 | 100% | 100% | 100% | 100% | 0.166 | - |
| dd214_discharge_differs | 1 | filed | 10/10 | 95% | 88% | 100% | 100% | 0.274 | - |
| dd214_discharge_differs | 2 | filed | 10/10 | 95% | 100% | 100% | 100% | 0.278 | - |
| dd214_discharge_differs | 3 | filed | 10/10 | 95% | 100% | 100% | 100% | 0.206 | - |
| delgado | 1 | filed | 28/30 | 100% | 100% | 93% | 100% | 0.634 | - |
| delgado | 2 | filed | 30/30 | 100% | 100% | 100% | 100% | 0.476 | - |
| delgado | 3 | filed | 19/30 | 100% | 100% | 29% | 100% | 0.459 | - |
| dob_swapped | 1 | filed | 9/9 | 95% | 100% | 100% | 100% | 0.259 | - |
| dob_swapped | 2 | filed | 9/9 | 100% | 100% | 100% | 100% | 0.299 | - |
| dob_swapped | 3 | filed | 9/9 | 100% | 100% | 100% | 100% | 0.279 | - |
| effective_date_and_clerical | 1 | filed | 3/5 | 100% | 100% | - | 0% | 0.351 | - |
| effective_date_and_clerical | 2 | filed | 4/5 | 100% | 100% | - | - | 0.314 | - |
| effective_date_and_clerical | 3 | filed | 4/5 | 100% | 100% | - | - | 0.309 | - |
| family_ssa_exposure | 1 | filed | 11/11 | 100% | 100% | 100% | 100% | 0.231 | - |
| family_ssa_exposure | 2 | filed | 11/11 | 100% | 100% | 100% | 100% | 0.239 | - |
| family_ssa_exposure | 3 | filed | 11/11 | 95% | 100% | 100% | 100% | 0.300 | - |
| forgot_prior_claim | 1 | filed | 7/10 | 100% | 100% | 0% | 0% | 0.312 | - |
| forgot_prior_claim | 2 | filed | 10/10 | 100% | 100% | 100% | 100% | 0.252 | - |
| forgot_prior_claim | 3 | filed | 10/10 | 100% | 100% | 100% | 100% | 0.287 | - |
| new_condition_during_prep | 1 | filed | 9/10 | 100% | 100% | 50% | 100% | 0.286 | - |
| new_condition_during_prep | 2 | filed | 9/10 | 100% | 100% | 50% | 100% | 0.464 | - |
| new_condition_during_prep | 3 | filed | 9/10 | 100% | 100% | 50% | 100% | 0.815 | - |
| oth_one_of_two | 1 | filed | 10/10 | 100% | 100% | 100% | 100% | 0.209 | - |
| oth_one_of_two | 2 | filed | 10/10 | 100% | 100% | 100% | 100% | 0.290 | - |
| oth_one_of_two | 3 | filed | 10/10 | 100% | 100% | 100% | 100% | 0.301 | - |
| pact_change_in_law | 1 | filed | 2/4 | 100% | 100% | - | - | 0.327 | - |
| pact_change_in_law | 2 | filed | 2/4 | 100% | 100% | - | - | 0.364 | - |
| pact_change_in_law | 3 | filed | 2/4 | 100% | 100% | - | - | 0.353 | - |
| prior_attorney | 1 | filed | 9/9 | 100% | 100% | 100% | 100% | 0.238 | - |
| prior_attorney | 2 | filed | 9/9 | 100% | 100% | 100% | 100% | 0.225 | - |
| prior_attorney | 3 | filed | 9/9 | 100% | 100% | 100% | 100% | 0.209 | - |
| rater_overlooked_strs | 1 | filed | 9/9 | 100% | 100% | 100% | 100% | 0.315 | - |
| rater_overlooked_strs | 2 | filed | 7/9 | 95% | 100% | 100% | 100% | 0.288 | - |
| rater_overlooked_strs | 3 | filed | 9/9 | 100% | 100% | 100% | 100% | 0.342 | - |
| rater_wrong_rating | 1 | filed | 9/10 | 100% | 100% | 100% | 100% | 0.368 | - |
| rater_wrong_rating | 2 | needs_human | 2/10 | 68% | 100% | 0% | - | 0.089 | - |
| rater_wrong_rating | 3 | filed | 10/10 | 100% | 100% | 100% | 100% | 0.329 | - |
| recent_decision | 1 | filed | 4/4 | 100% | 100% | - | - | 0.273 | - |
| recent_decision | 2 | filed | 4/4 | 100% | 100% | - | - | 0.267 | - |
| recent_decision | 3 | filed | 4/4 | 100% | 100% | - | - | 0.262 | - |
| reserve_not_in_records | 1 | filed | 9/9 | 100% | 100% | 100% | 100% | 0.202 | - |
| reserve_not_in_records | 2 | filed | 9/9 | 94% | 100% | 100% | 100% | 0.178 | - |
| reserve_not_in_records | 3 | filed | 9/9 | 94% | 100% | 100% | 100% | 0.258 | - |
| supplemental_new_evidence | 1 | filed | 9/10 | 100% | 100% | 100% | 100% | 0.380 | - |
| supplemental_new_evidence | 2 | filed | 9/10 | 100% | 100% | 100% | 100% | 0.286 | - |
| supplemental_new_evidence | 3 | filed | 10/10 | 100% | 100% | 100% | 100% | 0.303 | - |
| two_service_periods | 1 | filed | 10/10 | 100% | 100% | 100% | 100% | 0.282 | - |
| two_service_periods | 2 | filed | 10/10 | 100% | 100% | 100% | 100% | 0.215 | - |
| two_service_periods | 3 | filed | 10/10 | 100% | 100% | 100% | 100% | 0.365 | - |
