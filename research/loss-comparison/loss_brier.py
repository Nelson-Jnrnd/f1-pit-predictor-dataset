"""Full-distribution categorical Brier loss for the registered comparison.

Each row is one checkpoint. Columns 0..K-1 are mutually exclusive next-entry
regions and column 128 is no further entry. Padding columns K..127 do not
contribute to the loss or its derivative. Aggregation and training weights
belong to the shared trainer, not this module.
"""
from __future__ import annotations

import numpy as np

NONE_INDEX = 128
N_COLUMNS = NONE_INDEX + 1


def loss_and_grad(p, y, K):
    """Return row losses and derivatives with respect to canonical probabilities.

    Loss_i = sum over valid outcomes c of (p_ic - 1[y_i == c])**2.

    There is no division by the number of outcomes and no warning threshold.
    The shared probability head owns normalization and its probability floor.
    This function intentionally permits finite off-simplex values so its
    unconstrained probability derivative can be checked by finite differences.
    """
    probabilities = np.asarray(p, dtype=np.float64)
    labels = np.asarray(y)
    lengths = np.asarray(K)
    if probabilities.ndim != 2 or probabilities.shape[1] != N_COLUMNS:
        raise ValueError("p must have shape (n, 129)")
    n = probabilities.shape[0]
    if labels.shape != (n,) or lengths.shape != (n,):
        raise ValueError("y and K must have shape (n,)")
    if not np.issubdtype(labels.dtype, np.integer):
        raise ValueError("y must contain integer outcome indices")
    if not np.issubdtype(lengths.dtype, np.integer):
        raise ValueError("K must contain integer grid lengths")
    if np.any((lengths < 1) | (lengths > NONE_INDEX)):
        raise ValueError("K must be between 1 and 128")
    if np.any(~((labels >= 0) & ((labels < lengths) | (labels == NONE_INDEX)))):
        raise ValueError("Every label must name a valid region or no further entry")

    mask = np.arange(N_COLUMNS)[None, :] < lengths[:, None]
    mask[:, NONE_INDEX] = True
    if not np.all(np.isfinite(probabilities[mask])):
        raise ValueError("Valid outcome probabilities must be finite")
    residual = np.where(mask, probabilities, 0.0)
    residual[np.arange(n), labels] -= 1.0
    losses = np.einsum("ij,ij->i", residual, residual)
    gradient = 2.0 * residual
    return losses, gradient
