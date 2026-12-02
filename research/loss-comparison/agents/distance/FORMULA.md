# Timing-distance training condition

Status: formula and gradient prepared for protocol review. No fitted model or result.

For one checkpoint, let `q` be the probability of no further entry, and let
`r_j = p_j / (1-q)` be the timing distribution conditional on another entry.
There are `K` event regions. The final one is open-ended.

The row loss is:

`(q - I_none)^2 + I_event * mean_{k=0..K-2}(sum_{j<=k}r_j - I[y<=k])^2`.

The first term judges whether another entry occurs. The second judges how close
the timing probabilities are to the observed entry. Neither assigns an invented
late lap to no further entry. The conditional term has no finite boundary when
`K=1`, so it is zero in that case. Each component is between zero and one for
normalized forecasts.

This is a hierarchical proper probability score. In expectation the first term
is minimized at the true no-event probability. Conditional on event occurrence,
the second term is minimized at the true conditional timing distribution. Its
weight in the expectation is the true event frequency, which does not depend on
the quoted prediction. Thus deliberately overstating the event probability does
not downweight the timing penalty. This differs from multiplying that penalty by
the model's own event probability, which is not the registered construction.

The mean uses `K-1` observation-owned finite boundaries. It cannot measure how
many laps beyond the final open boundary a stop lies. It does not soften labels,
expand a warning window, or treat a prediction after an actual stop as a belated
hit for the preceding event.

## Gradient

Write `d=1-q`, `m=K-1` and
`e_k=sum_{j<=k}p_j/d-I[y<=k]`. On event rows with `K>1`:

- For event coordinate `p_j`, `dL/dp_j = 2/(m*d) * sum_{k=j..K-2}e_k`.
- The final event coordinate has no direct derivative in the timing term.
- For the no-event coordinate,
  `dL/dq = 2*(q-I_none) + 2/(m*d)*sum_k e_k*CDF_k`.

The timing terms vanish on no-event rows and when `K=1`. The returned derivative
regards probability coordinates as independent; the shared model then applies its
normalization/floor Jacobian. Padding coordinates never enter a sum and receive
zero gradient. No probability renormalization or denominator clipping occurs in
the loss. The shared canonical floor guarantees `1-q >= K*epsilon` on ordinary
model outputs. Perfect no-event forecasts are also well-defined because their
conditional timing term is unused.

## Checks

`python research/loss-comparison/agents/distance/test_loss_distance.py -v`

Eleven checks cover hand calculation, no-event treatment, one-region grids,
perfect outcomes, padding invariance, raw-coordinate finite differences,
zero-sum simplex finite differences, adjacent versus distant point forecasts,
a finite expected-score propriety fixture, empty batches and invalid labels.
Grids include `K=1,2,3,17,87,128`. No training is used by these checks.

The initial hand-calculation assertion was adjusted to allow numerical zero at
absolute tolerance `1e-14`; its observed difference was `1.39e-16`. All analytic
finite-difference checks passed without changing the formula.
