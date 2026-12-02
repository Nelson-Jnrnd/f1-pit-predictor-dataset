"""Separate no-event probability error from conditional timing-distance error.

One row is one known checkpoint outcome. The loss is

    (q - 1[y is no-event])**2
    + 1[y is event] * mean_k (F_event(k) - 1[y <= k])**2,

where q=p[:,128], F_event is the event-conditional CDF, and k ranges over
0..K-2. The last event region is open-ended, so it creates no extra finite
boundary or invented number of laps. K=1 has no conditional timing term.

The first term is a one-term Bernoulli Brier score. The conditional term is a
normalized ranked probability score. Together they are a proper score on the
joint event/no-event and event-timing distribution: the event probability is
judged on every row; event timing is judged only when an event occurs. This is
not categorical Brier and does not treat no event as a very late lap.

For normalized forecasts each component is in [0,1]. Normalizing by K-1 fixes
an observation-specific scale; it does not use a predicted value or outcome.
The global weighting/regularization belongs to the shared training runner.
"""
from __future__ import annotations

import numpy as np

NONE_INDEX = 128


def loss_and_grad(p, y, K):
    """Return per-row loss and its gradient with respect to canonical masses.

    Parameters
    ----------
    p : array, shape (n,129)
        Canonical probabilities: event masses in columns 0..K-1 and no-event
        mass in column128. Padding columns K..127 are ignored and receive zero
        gradient. The shared model owns normalization and the probability floor.
    y : integer array, shape (n,)
        Actual event-region index, or128 for a known no-further-event outcome.
        Unknown outcomes must not be passed to this function.
    K : integer array, shape (n,)
        Number of event timing regions, including the final open-ended region.

    The returned gradient treats p coordinates as independent. In particular,
    changing q changes the conditional CDF denominator (1-q). The shared model
    then propagates this gradient through its normalized head. We deliberately
    do not renormalize or assert an exact row sum here: that would hide the
    independent-coordinate derivative needed by the head and numerical checks.
    A canonical floor epsilon guarantees 1-q >= K*epsilon on event rows; the
    function does not clip the denominator or alter probabilities.
    """
    p = np.asarray(p, dtype=np.float64)
    y_in = np.asarray(y)
    k_in = np.asarray(K)
    if p.ndim != 2 or p.shape[1] != NONE_INDEX + 1:
        raise ValueError("p must have shape (n,129)")
    n = p.shape[0]
    if y_in.shape != (n,) or k_in.shape != (n,):
        raise ValueError("y and K must have one value per probability row")
    if not np.all(np.isfinite(y_in)) or not np.all(y_in == np.floor(y_in)):
        raise ValueError("y must contain known integer outcomes")
    if not np.all(np.isfinite(k_in)) or not np.all(k_in == np.floor(k_in)):
        raise ValueError("K must contain integer region counts")
    y = y_in.astype(np.int64)
    K = k_in.astype(np.int64)
    if np.any(K < 1) or np.any(K > NONE_INDEX):
        raise ValueError("K must be between1 and128")
    is_event = y != NONE_INDEX
    if np.any(is_event & ((y < 0) | (y >= K))):
        raise ValueError("event outcome must lie within its own timing grid")

    idx = np.arange(NONE_INDEX)[None, :]
    active = idx < K[:, None]
    active_values = p[:, :NONE_INDEX][active]
    q = p[:, NONE_INDEX]
    if (not np.all(np.isfinite(active_values))
            or np.any(active_values < 0)
            or not np.all(np.isfinite(q))
            or np.any(q < 0) or np.any(q > 1)):
        raise ValueError("active probabilities must be finite and nonnegative")
    if np.any(is_event & (q >= 1)):
        raise ValueError("an event row requires positive total event probability")

    # No-event rows do not need a conditional timing distribution. Using1 there
    # also defines the perfect no-event forecast q=1 without a0/0 intermediate.
    den = np.where(is_event, 1.0 - q, 1.0)
    finite = idx < (K - 1)[:, None]
    term_mask = finite & is_event[:, None]
    # Mask before cumulative sums: nonzero or nonfinite padding is never input.
    event_masses = np.where(active, p[:, :NONE_INDEX], 0.0)
    cdf = np.cumsum(event_masses, axis=1) / den[:, None]
    truth_cdf = (y[:, None] <= idx).astype(np.float64)
    error = np.where(term_mask, cdf - truth_cdf, 0.0)
    count = np.maximum(K - 1, 1).astype(np.float64)

    none_truth = (~is_event).astype(np.float64)
    loss = (q - none_truth) ** 2 + np.sum(error ** 2, axis=1) / count
    grad = np.zeros_like(p)
    tail_error = np.cumsum(error[:, ::-1], axis=1)[:, ::-1]
    grad[:, :NONE_INDEX] = 2.0 * tail_error / (count * den)[:, None]
    grad[:, :NONE_INDEX] = np.where(active, grad[:, :NONE_INDEX], 0.0)
    grad[:, NONE_INDEX] = (
        2.0 * (q - none_truth)
        + 2.0 * np.sum(error * cdf, axis=1) / (count * den)
    )
    return loss, grad
