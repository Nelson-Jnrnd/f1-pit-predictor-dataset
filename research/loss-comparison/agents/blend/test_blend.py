"""Numerical and composition checks for the fixed blended training objective."""
from __future__ import annotations

import pathlib
import sys
import unittest

import numpy as np

MODULE_ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(MODULE_ROOT))

import loss_blend
import loss_distance
import loss_log
import model


def interior_rows():
    lengths = np.array([1, 1, 2, 2, 7, 7, 87, 128], dtype=np.int64)
    labels = np.array([0, 128, 0, 128, 4, 128, 86, 127], dtype=np.int64)
    rng = np.random.default_rng(5702026)
    p = np.zeros((len(lengths), 129), dtype=np.float64)
    for i, k in enumerate(lengths):
        values = rng.uniform(0.5, 1.5, k + 1)
        values /= values.sum()
        p[i, :k] = values[:-1]
        p[i, 128] = values[-1]
    return p, labels, lengths


class BlendLossTests(unittest.TestCase):
    def test_fixed_weight_and_additivity(self):
        p, y, k = interior_rows()
        self.assertEqual(loss_blend.DISTANCE_WEIGHT, 1.0)
        actual, gradient = loss_blend.loss_and_grad(p, y, k)
        log, grad_log = loss_log.loss_and_grad(p, y, k)
        distance, grad_distance = loss_distance.loss_and_grad(p, y, k)
        np.testing.assert_array_equal(actual, log + distance)
        np.testing.assert_array_equal(gradient, grad_log + grad_distance)

    def test_simplex_directional_gradient(self):
        # Move mass between each event coordinate and no-entry. This checks
        # the derivative the normalized probability head actually uses.
        p, y, lengths = interior_rows()
        _, gradient = loss_blend.loss_and_grad(p, y, lengths)
        epsilon = 1e-7
        for row, k in enumerate(lengths):
            for event in range(k):
                plus, minus = p.copy(), p.copy()
                plus[row, event] += epsilon
                plus[row, 128] -= epsilon
                minus[row, event] -= epsilon
                minus[row, 128] += epsilon
                lp = loss_blend.loss_and_grad(plus, y, lengths)[0][row]
                lm = loss_blend.loss_and_grad(minus, y, lengths)[0][row]
                numerical = (lp - lm) / (2 * epsilon)
                expected = gradient[row, event] - gradient[row, 128]
                self.assertAlmostEqual(numerical, expected, delta=3e-6)

    def test_padding_has_no_effect_or_gradient(self):
        p, y, lengths = interior_rows()
        reference, gradient = loss_blend.loss_and_grad(p, y, lengths)
        # Padding stays zero in production. Here nonzero padding reveals any
        # accidental contribution to the event/no-event scoring components.
        altered = p.copy()
        for row, k in enumerate(lengths):
            altered[row, k:128] = 0.321
            np.testing.assert_array_equal(gradient[row, k:128], 0.0)
        actual, altered_gradient = loss_blend.loss_and_grad(altered, y, lengths)
        np.testing.assert_array_equal(actual, reference)
        np.testing.assert_array_equal(altered_gradient, gradient)

    def test_no_entry_and_one_region_are_finite(self):
        p, y, lengths = interior_rows()
        loss, gradient = loss_blend.loss_and_grad(p, y, lengths)
        self.assertTrue(np.isfinite(loss).all())
        self.assertTrue(np.isfinite(gradient).all())
        # On a one-region grid, there is no timing distance to resolve.
        one_region = np.flatnonzero(lengths == 1)
        log, _ = loss_log.loss_and_grad(p, y, lengths)
        q = p[one_region, 128]
        expected_distance = (q - (y[one_region] == 128)) ** 2
        np.testing.assert_allclose(loss[one_region] - log[one_region],
                                   expected_distance, rtol=0, atol=1e-14)

    def test_probability_head_chain_rule(self):
        p, y, lengths = interior_rows()
        logits = np.random.default_rng(42).normal(0.0, 0.3, p.shape)
        epsilon = 1e-6
        for head in ("pmf", "conditional"):
            probabilities, cache = model.logits_to_distribution(
                logits, lengths, head, return_cache=True)
            _, dprob = loss_blend.loss_and_grad(probabilities, y, lengths)
            analytic = model.distribution_backward(dprob, cache)
            # Includes the final-open-region and no-entry output sensitivities.
            for row, column in [(0, 0), (0, 128), (1, 128), (2, 0),
                                (3, 128), (4, 4), (6, 86), (7, 127)]:
                plus, minus = logits.copy(), logits.copy()
                plus[row, column] += epsilon
                minus[row, column] -= epsilon
                pp = model.logits_to_distribution(plus, lengths, head)
                pm = model.logits_to_distribution(minus, lengths, head)
                lp = loss_blend.loss_and_grad(pp, y, lengths)[0][row]
                lm = loss_blend.loss_and_grad(pm, y, lengths)[0][row]
                numerical = (lp - lm) / (2 * epsilon)
                self.assertAlmostEqual(numerical, analytic[row, column],
                                       delta=2e-6)

    def test_rows_are_independent(self):
        p, y, lengths = interior_rows()
        batch_loss, batch_grad = loss_blend.loss_and_grad(p, y, lengths)
        for i in range(len(p)):
            loss, grad = loss_blend.loss_and_grad(p[i:i+1], y[i:i+1], lengths[i:i+1])
            np.testing.assert_allclose(loss[0], batch_loss[i], rtol=0, atol=1e-14)
            np.testing.assert_allclose(grad[0], batch_grad[i], rtol=0, atol=1e-13)


if __name__ == '__main__':
    unittest.main()
