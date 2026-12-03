# Conditional versus direct timing probabilities

CONDITIONAL_LOG tests whether learning a sequence of conditional stop chances is more effective than learning every final timing probability directly. It uses the same complete-distribution log loss as DIRECT_LOG. This is a representation hypothesis, not a different target, reward or warning threshold.

Both heads start with the same timing/no-event distribution and use the shared feature encoding, hidden layer, seeds, minibatch ordering and fixed training budget. The conditional head learns finite-region rates and a context-dependent split of the final remaining probability between the open last event region and no further event. This final split is learned, unlike the historical forest's fixed training-population split. Padding remains zero and the same probability floor applies after conversion.

For finite region j, the event mass is its conditional rate multiplied by the chance of reaching j without an earlier event. The final remaining chance is split between the open event region and none. The training loss then evaluates the actual final event region or none in this complete distribution. Thus this condition does not train separate equally weighted binary labels for every future lap.

A better result would support this parameterization under the registered fixed learner and training budget. A worse or inconclusive result would not establish that all conditional models are inferior. Gradient scales, finite training budget and learning dynamics differ. Comparing either new head with H1_PERCENT also changes the learner and the final no-event treatment, so the historical comparison cannot isolate this hypothesis.

Use the ordinary common resolved validation cohort for evaluation. Assess overall timing/no-event log loss first; check other probability scores, seasons and seed ranges. Frozen 23% warning diagnostics are downstream consequences, not the training objective and not independent proof of timing quality. The shared runner owns all fit settings and execution ordering; no independent tuning or refit is authorized.
