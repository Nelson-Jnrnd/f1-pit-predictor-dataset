# Registered training-duration diagnostic

Date: 4 December 2026. User authorization: "Yes try this" after the coordinator proposed longer training with validation checkpoints, followed by capacity investigation if needed. This first bounded stage tests duration only. Issue #72. No fit until independent protocol/source PASS, committed source/review and immutable freeze.

## Question and scope

Did the fixed 30-epoch budget stop the six experimental neural conditions before useful learning finished? Keep the next qualifying tyre-service entry distribution, explicit none, original checkpoints and open final region. Predict observed behavior, not optimal strategy. This diagnoses training duration under the existing optimizer and size; it cannot establish capacity adequacy or each loss's best attainable performance.

Reuse the completed PR #71 experiment, fitted source commit70db7bc87a74f4bc33e7cf9fde17f85ef9632f3b. Never modify its source, models, forecasts, scalers, optimizer/RNG checkpoints, source freeze or score records. H1_PERCENT remains an unchanged external saved research reference, not a new adoption. Replay Explorer remains untouched. No protected2026 outcomes, threshold tuning, architecture search, loss-mixture search, model promotion, final refit, merge or deployment.

## Fixed conditions and new budget

Six conditions: DIRECT_LOG, BRIER, DISTANCE, BLEND, CONDITIONAL_LOG, EVENT_WEIGHT_LOG. Seeds5702026/5702027/5702028. Keep the original24inputs, 32tanh hidden units, output heads, floor/masking, loss functions, training weights/scalers, batch512, Adam(.001,.9,.999,1e-8), L2(.0001/2) on W1/W2 only, same shuffle stream and last partial batch. All details are owned by research/loss-comparison/REGISTRATION.md and the frozen fitted source; do not redefine them.

Years2024 and2025 only. Exactly36 maximum continuation trajectories: six conditions x three seeds x two training cutoffs. A trajectory starts from the exact saved epoch30 params, Adam first/second moments and step count, RNG state and original resolved-training matrix/scaler. It performs up to210 additional epochs, exporting snapshots at60/120/240. There are108 possible new snapshot exports, not108 independent fresh training runs. Original epoch30 models and forecasts are referenced and hash-verified; they are not refitted or relabelled. Epoch10 snapshots were not retained; this diagnostic does not replay completed fitting to manufacture them.

No early stopping or setting changes. All predetermined candidates are generated regardless of intermediate scores. Cooperative cumulative new continuation watchdog1200seconds; per-race inference120seconds, with checks between computation chunks and before success sealing. A numeric/timeout failure consumes that trajectory, is retained, and declares missing later snapshots; no altered-setting retry or replacement seed. Process interruption may resume exact new optimizer/RNG state at a completed epoch, with cumulative elapsed time. Integrity failures abort rather than becoming numeric failures. Original30 source corruption aborts; do not reconstruct or silently replace its reference.

## Chronological selection and diagnostic checking

Inner diagnostic: use the original2024 training matrix (all admitted races before first2024validation date) and all admitted2024validation races. Evaluate30/60/120/240 on identical known-outcome keys, preserving all unknown and unavailable attempt accounting.

Select one duration per condition using the mean of three separately evaluated seeds' full-distribution log loss on2024. No mean-probability ensemble. A duration is eligible only if all three seeds have complete predictions on the full common known cohort. Include30 as a valid choice. Ties within absolute1e-12 of the minimum choose the shortest duration. Incomplete later durations cannot win. If no candidate has complete three-seed scores, abort selection for that condition; source-valid30 should ordinarily prevent this. No threshold, own-loss metric, individual seed or2025score influences selection.

Seal private choices.json with source/score hashes and chosen duration per condition. Commit a public CHOICE_COMMITMENT.json containing only the choice artifact hash and six duration values, without private artifact identifiers or case data, before the new2025scoring reader opens its outcomes. This is a local/durable commitment plus task-branch publication; do not expose private retrieval URLs.

Outer diagnostic: use the original2025 training matrix (all admitted earlier races, including2024), continue every condition/seed to all predetermined durations, and generate all2025forecasts. Primary later-race comparison is each condition's2024-selected duration versus its matched original30 run on2025. Full2025duration curves are descriptive diagnostics only; do not choose a new duration on them. A failed selected outer candidate makes that comparison incomplete; no2025-based fallback or cohort reduction.

Both2024and2025are already-exposed development seasons from the prior study. This nested decision rule respects chronology in this execution but does not make either an untouched test. No final-confirmation or universal-loss-superiority claim.

## Seals and outcome access

Freeze reviewed new source, exact original source/review/freeze hashes, original year training-seals and matrices, all36 original model/fit/checkpoint tensors and optimizer/RNG JSON hashes, feature/label source population, dependency versions and registration before fitting. Runtime gates verify relevant identities. Use new output directories and an append-only actual-read ledger; old experiment files remain immutable.

For each year, save and seal every planned arm/seed/duration/race forecast or declared failure before the diagnostic validation reader opens any of that year's cached targets. That is72condition/seed/duration entries per race, with original30entries bound to their previous complete forecast records. Verify keys, feature/model identities, distribution sums/floor/masks, payload hashes and failure records. Unknown outcomes stay unknown. Do not reuse a failed forecast as a success or silently reinfer it after outcome access.2025reader additionally verifies the committed2024choice hash.

Run2024continuations/inference, score2024, choose and commit, then start2025continuations/inference and score2025. This avoids reading2024targets as later training before its new inner forecasts are sealed. Existing prepared training targets are legitimate strictly-earlier training reads and ledgered separately, never inference inputs. There is no new race admission or acquisition.

## Metrics and interpretation

At30/60/120/240 record full fixed-parameter training scores on the complete original resolved training matrix, separately from the online minibatch averages in per-epoch logs. Retain training own data loss, regularization and total objective, natural full NLL, categorical Brier, hierarchical distance, no-stop and stop-soon scores. EVENT_WEIGHT_LOG additionally reports its weighted training objective distinctly; do not confuse it with ordinary natural-population NLL. Own losses have different units and must not be compared across arms as one common score.

Validation uses the shared unchanged full NLL primary, with Brier/distance/no-event/stop-soon quality, frequency groups, AP and frozen23% warning diagnostics as in the previous registered metrics. Stop-soon sums firstmin(3,K)regions, usually three driver laps with an open-last-region exception. Distinct-stop denominators, checkpoint precision/recall and retrospective useful/false/unresolved/mixed episodes remain separate. Do not count unknowns as false or no event. All new scalar summaries average three separately scored runs.

Save per-seed/per-race values, complete distributions, attempt/known/unknown counts and learning curves. For selected-duration versus30 paired full-NLL differences on2025 average seeds within checkpoint, then apply the original race-cluster uncertainty method with fixed9999Webb draws/seed5302026 and leave-one-race-out sensitivity. Six exploratory comparisons, unadjusted and omitting selection uncertainty. Report seasonal limitation (one selection and one check season), seed ranges and missing candidates. H1 is descriptive single-saved-seed external reference, not an isolated loss comparison.

Use matching metrics for diagnosis: fixed-parameter natural training NLL versus natural validation NLL, or the same own-loss score on both. Falling matched training and validation error supports useful extra training within the tested range; falling matched training with worsening validation supports overfitting or worsening generalization. A falling own/weighted training objective with worsening natural validation NLL can instead reflect objective mismatch and alone does not establish overfitting. Flat poor curves do not prove insufficient capacity; missing information, objective/optimization and distribution changes remain possible. Reaching the240cap while still improving does not prove convergence. No capacity verdict without a capacity comparison. Do not retrospectively invalidate the complete prior fixed-budget findings; qualify their scope.

## Review and delivery

Before fitting: one full independent protocol/source review and at most one bounded re-review; tests for exact optimizer/RNG continuation, original immutability, snapshot/failure seals, causal target ordering,2024-only selection/ties and2025choice gate. Commit PASS and exact source before freeze. After execution: separate independent results/source/curve/figure review. Save models/forecasts/reports privately with retrieval receipts; public source/review records omit private Library/Page IDs and URLs. Present readable training/validation curves and a concise plain-language assessment. No merge or deployment.
