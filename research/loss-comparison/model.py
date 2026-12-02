"""Shared NumPy probability model for registered loss-comparison experiments.

This module never opens data, selects an epoch, or fits by itself. Both output
heads retain every canonical event region and a distinct no-event outcome. The
ordinary output array has 128 event slots plus no-event at index 128; event
slots outside each row's K are padding and remain exactly zero.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import numpy as np

MAX_REGIONS = 128
NONE_INDEX = MAX_REGIONS
OUTPUT_DIM = MAX_REGIONS + 1
DEFAULT_FLOOR = 1e-6


def _head_name(head: str) -> str:
    value = str(head).lower()
    if value in ("pmf", "direct"):
        return "pmf"
    if value in ("conditional", "hazard"):
        return "conditional"
    raise ValueError(f"Unsupported head: {head}")


def _grid(k, n: int):
    original = np.asarray(k)
    if original.ndim != 1 or len(original) != n:
        raise ValueError("K must have one value per row")
    if not np.all(np.isfinite(original)) or not np.all(original == np.floor(original)):
        raise ValueError("K must contain finite integers")
    k = original.astype(np.int64)
    if np.any((k < 1) | (k > MAX_REGIONS)):
        raise ValueError("K outside the declared 1..128 region bound")
    valid = np.arange(MAX_REGIONS)[None, :] < k[:, None]
    return k, valid


def sigmoid(z):
    z = np.asarray(z, dtype=np.float64)
    # Branching avoids overflow without clipping the differentiable logits.
    result = np.empty_like(z)
    positive = z >= 0
    result[positive] = 1.0 / (1.0 + np.exp(-z[positive]))
    exp_z = np.exp(z[~positive])
    result[~positive] = exp_z / (1.0 + exp_z)
    return result


def base_logits(k, head="pmf", *, base_rate=0.03, base_q=0.95):
    """Fixed, outcome-independent offsets with an identical starting PMF.

    The network's additive logits are zero at initialization. The conditional
    head then has a constant finite-region rate and final no-event split. The
    direct head starts from exactly that same K-dependent distribution. These
    constants must be frozen by the experiment protocol, never fitted here.
    """
    head = _head_name(head)
    k = np.asarray(k)
    k, valid = _grid(k, len(k))
    if not (0.0 < base_rate < 1.0 and 0.0 < base_q < 1.0):
        raise ValueError("Initial probability constants must lie strictly inside (0,1)")
    offsets = np.zeros((len(k), OUTPUT_DIM), dtype=np.float64)
    if head == "conditional":
        offsets[:, :MAX_REGIONS] = np.log(base_rate) - np.log1p(-base_rate)
        offsets[:, NONE_INDEX] = np.log(base_q) - np.log1p(-base_q)
    else:
        j = np.arange(MAX_REGIONS)[None, :]
        offsets[:, :MAX_REGIONS] = np.log(base_rate) + j * np.log1p(-base_rate)
        idx = np.arange(len(k))
        offsets[idx, k - 1] = (k - 1) * np.log1p(-base_rate) + np.log1p(-base_q)
        offsets[:, NONE_INDEX] = (k - 1) * np.log1p(-base_rate) + np.log(base_q)
        offsets[:, :MAX_REGIONS][~valid] = 0.0
    return offsets


def logits_to_distribution(logits, k, head="pmf", *, floor=DEFAULT_FLOOR,
                           offsets=True, base_rate=0.03, base_q=0.95,
                           return_cache=False):
    """Convert additive logits into canonical, floored distributions.

    Set offsets=False only for derivative fixtures or a protocol that explicitly
    registers unshifted logits. No probability floor is assigned to padding.
    """
    logits = np.asarray(logits, dtype=np.float64)
    if logits.ndim != 2 or logits.shape[1] != OUTPUT_DIM:
        raise ValueError("Logits must have shape (rows,129)")
    if not np.all(np.isfinite(logits)):
        raise ValueError("Nonfinite logits")
    k, valid_events = _grid(k, len(logits))
    if not np.isfinite(floor) or floor < 0 or np.any((k + 1) * floor >= 1):
        raise ValueError("Invalid probability floor")
    head = _head_name(head)
    shifted = logits + base_logits(k, head, base_rate=base_rate, base_q=base_q) if offsets else logits
    valid = np.concatenate((valid_events, np.ones((len(k), 1), dtype=bool)), axis=1)
    raw = np.zeros_like(logits)
    cache = {"head": head, "k": k, "valid": valid}
    if head == "pmf":
        masked = np.where(valid, shifted, -np.inf)
        exp = np.exp(masked - np.max(masked, axis=1, keepdims=True))
        raw = exp / exp.sum(axis=1, keepdims=True)
    else:
        finite = np.arange(MAX_REGIONS)[None, :] < (k - 1)[:, None]
        hazards = np.where(finite, sigmoid(shifted[:, :MAX_REGIONS]), 0.0)
        survival = np.concatenate((np.ones((len(k), 1)),
                                   np.cumprod(1.0 - hazards, axis=1)[:, :-1]), axis=1)
        raw[:, :MAX_REGIONS] = survival * hazards
        idx = np.arange(len(k))
        remaining = survival[idx, k - 1]
        q = sigmoid(shifted[:, NONE_INDEX])
        raw[idx, k - 1] = remaining * (1.0 - q)
        raw[:, NONE_INDEX] = remaining * q
        cache.update(hazards=hazards, finite=finite, q=q, remaining=remaining)
    scale = 1.0 - (k + 1) * floor
    p = np.where(valid, raw * scale[:, None] + floor, 0.0)
    cache.update(raw=raw, scale=scale)
    return (p, cache) if return_cache else p


def distribution_backward(dloss_dp, cache):
    """Exact vector-Jacobian product from canonical masses to additive logits."""
    gradient = np.asarray(dloss_dp, dtype=np.float64)
    raw = cache["raw"]
    if gradient.shape != raw.shape or not np.all(np.isfinite(gradient)):
        raise ValueError("Invalid distribution gradient")
    g = np.where(cache["valid"], gradient * cache["scale"][:, None], 0.0)
    if cache["head"] == "pmf":
        return raw * (g - np.sum(g * raw, axis=1, keepdims=True))
    hazards = cache["hazards"]
    weighted = g[:, :MAX_REGIONS] * raw[:, :MAX_REGIONS]
    # tail[:,j] contains all event sensitivity strictly after j plus no-event.
    reverse = np.cumsum(weighted[:, ::-1], axis=1)[:, ::-1]
    tail = reverse - weighted + (g[:, NONE_INDEX] * raw[:, NONE_INDEX])[:, None]
    result = np.zeros_like(raw)
    result[:, :MAX_REGIONS] = np.where(
        cache["finite"],
        weighted * (1.0 - hazards) - hazards * tail,
        0.0,
    )
    idx = np.arange(len(raw))
    q = cache["q"]
    result[:, NONE_INDEX] = (cache["remaining"] * q * (1.0 - q)
                            * (g[:, NONE_INDEX] - g[idx, cache["k"] - 1]))
    return result


def initialize(seed, input_dim=24, hidden_dim=32):
    """Paired initialization: same random hidden map, zero output adjustment."""
    if input_dim < 1 or hidden_dim < 1:
        raise ValueError("Positive layer dimensions required")
    rng = np.random.default_rng(seed)
    bound = np.sqrt(6.0 / (input_dim + hidden_dim))
    return {"W1": rng.uniform(-bound, bound, size=(input_dim, hidden_dim)),
            "b1": np.zeros(hidden_dim),
            "W2": np.zeros((hidden_dim, OUTPUT_DIM)),
            "b2": np.zeros(OUTPUT_DIM)}


def forward(x, k, params, head="pmf", *, return_cache=False,
            floor=DEFAULT_FLOOR, base_rate=0.03, base_q=0.95):
    x = np.asarray(x, dtype=np.float64)
    if x.ndim != 2 or x.shape[1] != params["W1"].shape[0] or not np.all(np.isfinite(x)):
        raise ValueError("Invalid model inputs")
    hidden = np.tanh(x @ params["W1"] + params["b1"])
    logits = hidden @ params["W2"] + params["b2"]
    p, dist_cache = logits_to_distribution(logits, k, head, floor=floor,
                                         base_rate=base_rate, base_q=base_q,
                                         return_cache=True)
    cache = {"x": x, "hidden": hidden, "distribution": dist_cache}
    return (p, cache) if return_cache else p


def regularization_loss(params, l2=1e-4):
    """Coupled L2 penalty, excluding biases: l2/2 times squared weight norm."""
    if l2 < 0:
        raise ValueError("Negative regularization")
    return float(0.5 * l2 * (np.sum(params["W1"] ** 2) + np.sum(params["W2"] ** 2)))


def backward(dloss_dp, cache, params, *, l2=0.0):
    """Backpropagate an already-normalized batch loss; do not divide twice."""
    if l2 < 0:
        raise ValueError("Negative regularization")
    dz = distribution_backward(dloss_dp, cache["distribution"])
    dh = (dz @ params["W2"].T) * (1.0 - cache["hidden"] ** 2)
    return {"W1": cache["x"].T @ dh + l2 * params["W1"],
            "b1": dh.sum(axis=0),
            "W2": cache["hidden"].T @ dz + l2 * params["W2"],
            "b2": dz.sum(axis=0)}


def clip_gradients(grads, max_norm):
    if not np.isfinite(max_norm) or max_norm <= 0:
        raise ValueError("Positive finite gradient bound required")
    norm = float(np.sqrt(sum(np.sum(g * g) for g in grads.values())))
    factor = min(1.0, max_norm / (norm + 1e-30))
    return {name: g * factor for name, g in grads.items()}, norm


@dataclass
class Adam:
    learning_rate: float = 0.001
    beta1: float = 0.9
    beta2: float = 0.999
    epsilon: float = 1e-8
    step_count: int = 0
    m: dict = field(default_factory=dict)
    v: dict = field(default_factory=dict)

    def step(self, params, grads):
        if params.keys() != grads.keys() or any(not np.all(np.isfinite(g)) for g in grads.values()):
            raise ValueError("Invalid optimizer gradient")
        self.step_count += 1
        for name in params:
            if grads[name].shape != params[name].shape:
                raise ValueError("Parameter-gradient shape mismatch")
            if name not in self.m:
                self.m[name] = np.zeros_like(params[name])
                self.v[name] = np.zeros_like(params[name])
            self.m[name] *= self.beta1
            self.m[name] += (1 - self.beta1) * grads[name]
            self.v[name] *= self.beta2
            self.v[name] += (1 - self.beta2) * grads[name] ** 2
            mhat = self.m[name] / (1 - self.beta1 ** self.step_count)
            vhat = self.v[name] / (1 - self.beta2 ** self.step_count)
            params[name] -= self.learning_rate * mhat / (np.sqrt(vhat) + self.epsilon)
