# Brier-loss arm implementation

Status: loss implementation checked; fitting has not started. Protocol review and the coordinating agent's explicit execution signal are required before this arm runs.

The hypothesis is that a full categorical squared-probability loss may learn different probability estimates from the log-loss control. No gain is assumed.

For each checkpoint, the loss is the sum of squared errors across the valid future timing outcomes and the no-further-entry outcome. A valid event outcome has target 1 and every other valid outcome has target 0. The no-further-entry outcome is an ordinary explicit category for this loss; it is not treated as a late event. Padding is excluded. The shared trainer owns sample weights, aggregation, model architecture, probability floor, optimization, fit budget and saved forecast ordering.

The loss is not divided by the number of timing regions. This is the full categorical Brier score, whose range is 0 to 2 for normalized forecasts. Its derivative with respect to each valid canonical probability is twice its error from the target. A derivative is zero for every padding cell.

Verification: `python research/loss-comparison/agents/brier/test_loss_brier.py -v` passes seven checks. Central finite differences cover every valid probability coordinate for grid lengths 1, 2, 87 and 128. Additional checks cover explicit no-event labels, exact one-hot limits, irrelevant padding, empty batches and refusal of invalid targets/shapes.

The function permits finite off-simplex coordinates for numerical gradient checking; the probability head owns canonical normalization. Unknown outcomes must never be passed as labels.

A further integration check verifies the composed Brier/shared-model gradient by finite differences through both direct and conditional heads.

No model fit, threshold search, outcome analysis, protected 2026 read, merge or deployment was performed while implementing this loss.
