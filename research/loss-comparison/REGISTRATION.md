# Registered learning-objective comparison

Date: 2 December 2026. Authorization: user approved the expanded loss comparison and agent-per-hypothesis methodology in the current conversation. New bounded experiment budget; no prior completed candidate is rerun or relabelled. Status: awaiting independent protocol/source review. Fitting is prohibited until that review passes and the protocol/source hashes are frozen.

## Scope and hypotheses

Keep next qualifying tyre-service pit-entry meaning, canonical checkpoints, full future driver-lap grid, open last timing region and explicit no-further-entry probability. Predict observed behavior, not optimal strategy. H1_PERCENT remains unchanged as the saved external research reference; the viewer remains unchanged. All new procedures are exploratory candidates.

Six fitted conditions, each on six chronological outer folds and three fixed seeds: exactly 108 registered fits. No crossed hyperparameter grid, retry with altered settings, final all-data refit, threshold search, protected 2026 reads, model promotion, merge or deployment. A constructed-data engine/gradient benchmark is not a race-data model fit.

| Condition | Head | Loss | Training weights | Owner |
| --- | --- | --- | --- | --- |
| DIRECT_LOG | Direct normalized timing/none | Joint log loss | Equal checkpoint | Parent coordinator |
| BRIER | Direct | Full categorical Brier | Equal checkpoint | loss_brier agent |
| DISTANCE | Direct | Separate event-probability Brier plus event-conditional ranked timing score | Equal checkpoint | loss_distance agent |
| BLEND | Direct | Joint log loss + 1.0 * DISTANCE | Equal checkpoint | loss_blend agent |
| CONDITIONAL_LOG | Conditional timing/end | Joint log loss after complete-distribution conversion | Equal checkpoint | parameterization agent |
| EVENT_WEIGHT_LOG | Direct | Joint log loss | Equal total weight per known next-event or no-event group | event_weights agent |

The DIRECT_LOG control is shared, not refitted separately by each agent. Comparison of DIRECT_LOG with CONDITIONAL_LOG isolates the practical head parameterization within the same model family/capacity. Comparison against the historical forest also changes learner and terminal-probability treatment, so cannot isolate a formulation effect. DISTANCE and BLEND differ from DIRECT_LOG only in loss; EVENT_WEIGHT_LOG differs only in weights.

## Sources and population

Use all 133 admitted pre-2026 canonical races from F1_Expanded_Canonical_Dataset_53.zip, with byte-bound F1_Race_Context_Feature_Evidence_57.zip projections. Their SHA-256 identities are in the existing F1_Stint_Yellow_65_Evidence_Index.json. H1_PERCENT fitted models/forecasts remain in F1_Hypothesis_H1_Evidence_59.zip; closed evaluation metadata in F1_Hypothesis_Final_Evidence_59.zip supports accounting checks. No new race acquisition or admission. There are no admitted 2022 races.

Outer validation seasons: 2019, 2020, 2021, 2023, 2024, 2025. For each, train on all admitted races strictly before the first validation race date; predict every eligible checkpoint in all admitted races of that validation season. Every validation race is strictly later than training. The expected unchanged accounting is 130,836 attempts, 122,816 eligible forecasts and 93,650 resolved timing outcomes across 115 validation races. A mismatch must be explained from source keys, not hidden by dropping cases. Train on resolved original exact-region/no-event outcomes only; unknown/ambiguous labels are not negatives. No interval-label support is added silently.

Features: the same 24 H1_PERCENT encoded values at candidate offset h=0, including race fraction, inverse scheduled length, normalized tyre age/compound and admitted pace/traffic/missing indicators. The future-offset component is zero at this base view; head indices provide candidate offsets. Do not add reported phase, stint, yellow proxy, driver/race identifiers, future observations or outcomes as inputs. The new neural head representation differs from H1's candidate-time scalar scorer; this is shared by all new arms and must remain explicit.

Fixed 128 timing slots cover K<=128, plus none at index128. Abort before fit if any admitted grid exceeds this. Only time slots0..K-1 and none are valid; padding has probability and gradient zero. The final valid time slot is open-ended, not a measured fictitious late lap. Missing required input/eligibility produces the original failed-attempt accounting, not a guessed forecast.

## Common model and initialization

NumPy float64 model: 24 standardized inputs, one hidden layer of32 tanh units,129 output residuals. Standardization mean and population standard deviation learned from resolved training checkpoints only; constant columns use scale1. Missing sentinels/indicators remain the frozen H1 encoding. Reuse the same fitted scaler per fold for every arm/seed. Validation never fits transformations.

All seeds use paired initialization and minibatch order across arms. W1 uses seeded Glorot-uniform, b1=0, W2=0,b2=0. Both heads start with exactly the same distribution: finite conditional rate .03 and end fraction q=.95. Direct-head base log masses are log(.03)+j*log(.97) for j<K-1, log(.05)+(K-1)*log(.97) for the open final event slot and log(.95)+(K-1)*log(.97) for none. Conditional-head base logits are logit(.03) for finite rates and logit(.95) for end fraction. These fixed offsets use no outcomes and remain additive to learned residual logits. A conditional head learns its context-dependent final remainder split; it does not reuse the forest's constant end fraction.

Direct head softmax normalizes valid event/none logits. Conditional head converts rates sequentially to masses and divides final survival between final event and none. Apply canonical floor1e-6 on each K+1 valid outcome by p=raw*(1-(K+1)*1e-6)+1e-6. No clipping or renormalization of invented padding. Inference takes only X,K and frozen params/scaler.

## Losses

For each known checkpoint, y is the actual region or none; q=p_none and e=1 for an event,0 for none. r_j=p_j/(1-q) is conditional timing mass. All losses are per checkpoint before training weights.

- LOG: -log(p_y).
- BRIER: sum over all K+1 valid outcomes of (p_i-1[i=y])². Includes none. No division by the number of classes.
- DISTANCE: (q-1[y=none])² + e * mean over k=0..K-2 of (sum_{j<=k}r_j -1[y<=k])². K=1 has zero conditional timing component. This is a proper hierarchical probability score, not none treated as a very late stop. The conditional timing term judges region order; it cannot measure unknown distance beyond the open final region.
- BLEND: LOG + 1.0*DISTANCE. Fixed coefficient; no normalization or weight search.

EVENT_WEIGHT_LOG training groups use actual next-event identity for observed events, or (race,driver,terminal-no-event) for known none outcomes. A group's checkpoints share total weight1; normalize all training weights to mean1. Only training labels define weights. Use the ordinary natural validation cohort for every condition. Reweighting is a hypothesis that may harm natural-population probability quality; it is not a neutral sampling correction.

## Training budget and failure handling

Seeds5702026,5702027,5702028. Adam: learning rate .001, beta1 .9, beta2 .999, epsilon1e-8. L2 penalty (1e-4/2)*sum(W1²+W2²), biases excluded. Thirty fixed epochs, batch512, last partial batch retained. Weighted data loss in a minibatch is sum(w_i*loss_i)/batch_count (weights globally mean1), plus L2. No early stopping, model selection from validation, gradient clipping or optimizer changes. Save loss/gradient/convergence diagnostics each epoch; no claim that this fixed budget identifies each loss's best attainable model. Different gradient scales may affect optimization and are part of the fixed-budget qualification.

Each arm/fold/seed has a deterministic identity, immutable fit seal and saved params/scaler before validation inference. A timed-out/interrupted fit may continue its exact optimizer/RNG state if a checkpoint exists; never restart completed fits. A numeric failure is recorded with diagnostics and consumes its slot. No replacement settings or extra seed. Cooperative per-fit watchdog600seconds and per-race inference watchdog120seconds, checked between computation chunks and before success sealing. These checks do not preempt a hung numerical-library call. Timeout is failure, not permission to shorten only one arm. Completed hashes must be verified on continuation.

## Ordering and ledgers

Build and seal feature-only caches for all races before opening labels through this new experiment. Separate X/attempts from outcomes. Actual label access is recorded before loading, distinguishing existing cache and raw source. Training reads require race date<fold cutoff. Existing historical reference result reads are separately labelled and do not masquerade as new prospective validation.

For each validation race, save and seal forecasts from every one of the18 arm/seed combinations (or declared failure records) before the new validation-label reader admits that race's outcome payload. Shared readers verify the seal and feature binding. Later folds may legitimately load earlier validation races as training, with a new ledger entry. Outcomes and event ids never enter inference. All seasons are already exposed historical development; sealing establishes this execution's ordering, not historical freshness.

## Evaluation

Every arm uses identical attempt keys and known-outcome keys. Save complete distributions and no-event mass before scoring. Retain unknown outcomes and prediction failures visibly. No mean-probability ensemble policy: score each seed separately, then average metrics/loss differences across seeds.

Primary comparison: checkpoint-pooled full-distribution log loss on the exact common resolved cohort. Secondary: full categorical Brier, hierarchical DISTANCE, stop-soon Brier, no-event Brier and ten equal-count probability-frequency groups. Report per-season/per-race values and driver-race/event-balanced diagnostic summaries. Do not declare an improvement merely because a model's own training loss wins.

For paired log-loss differences, average the three seeds' checkpoint losses first, then use race-cluster CR2+t intervals, fixed9999Webb draws seed5302026 and leave-one-race-out sensitivity via the existing uncertainty formulation. These are exploratory, conditional on fixed settings/seeds and unadjusted for the five non-DIRECT_LOG conditions versus DIRECT_LOG, omitting selection uncertainty. Historical H1 is a descriptive frozen single-seed reference; it is not three paired forest reruns. Any inferential comparison to it would be an additional exploratory comparison. Always disclose seed ranges and opposite-sign seasonal results. Missing/failed arms cannot silently improve the common cohort; mark comparisons incomplete.

Warning diagnostics: frozen23% cutoff, psoon=sum first min(3,K) regions. Short grids retain the open-last-region exception. Per checkpoint TP/FP/FN/TN, precision/recall, distinct stops with known in-window evidence, repeated correct flags and first useful lead in driver in-laps (saved event_in_lap - checkpoint_completed_lap). Unavailable exact entry laps remain unknown; an open final region is not converted to an invented lap. Also compute average precision as a ranking diagnostic. No operating threshold is searched or adopted; fixed-cutoff differences do not establish equal false-warning burden.

A diagnostic warning episode is a maximal run of flagged consecutive recorded completed-lap checkpoints for the same driver-race. Missing forecasts or nonconsecutive laps break it; an observed entry alone does not forcibly end a run. Episode is useful if at least one member has known positive window outcome; false if all members have known negative outcomes; unresolved if none is known positive and at least one is unknown. A mixed episode contains both a known-positive and a known-negative checkpoint. Report mixed episodes and lengths, false episodes per eligible driver-race and distinct stops separately. This is retrospective accounting, not a deployed alert policy. Unknowns never become negatives.

No automatic winner/promotion. Synthesize timing, probability reliability and warning trade-offs; report unchanged/worse/inconclusive outcomes alongside gains. A later matched-false-burden policy experiment remains separate; this round does not tune thresholds.

## Gates and delivery

Before fit: independent protocol/source review PASS, gradient checks including both heads, floor/masking/K1/none, train-only scalers/weights and causal-read seal fixtures. Commit registration and source identity; record exact hashes and dependency versions before fitting. One full review and at most one bounded re-review per artifact.

After execution: independent result review checks model/forecast hashes, cohorts, ordering, source identities, losses, probability sums, warning counts and the report's interpretations. Preserve code/registration/review in a task branch and draftPR; detailed fitted models, forecasts, ledgers and reports saved privately with retrieval receipts. Present an ELI5 visual report. No merge or deployment.
