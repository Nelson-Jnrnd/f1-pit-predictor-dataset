"""Registered joint log loss plus the shared timing-distance score.

This module composes the two authoritative loss implementations. It does not
create new labels, normalize either component, select a mixing coefficient,
or apply the warning cutoff. Each row remains one checkpoint, with no further
entry kept distinct from the ordered timing regions.
"""
from __future__ import annotations

from loss_log import loss_and_grad as log_loss_and_grad
from loss_distance import loss_and_grad as distance_loss_and_grad

DISTANCE_WEIGHT = 1.0


def loss_and_grad(p, y, K):
    """Return row losses and d(loss)/d(canonical probability).

    The registered coefficient is exactly 1.0. Row aggregation, sampling or
    training weights are the shared trainer's responsibility.
    """
    log_loss, log_gradient = log_loss_and_grad(p, y, K)
    distance_loss, distance_gradient = distance_loss_and_grad(p, y, K)
    return (log_loss + DISTANCE_WEIGHT * distance_loss,
            log_gradient + DISTANCE_WEIGHT * distance_gradient)
