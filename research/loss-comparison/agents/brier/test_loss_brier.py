"""Numerical and semantic checks; no model fits or race outcomes are read."""
import importlib.util
from pathlib import Path
import unittest
import sys

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("loss_brier", ROOT / "loss_brier.py")
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
loss_and_grad = module.loss_and_grad


class BrierLossTests(unittest.TestCase):
    def test_closed_form_and_terminal_outcome(self):
        p = np.zeros((2, 129))
        p[:, :2] = [[0.2, 0.3], [0.2, 0.3]]
        p[:, 128] = 0.5
        loss, grad = loss_and_grad(p, np.array([1, 128]), np.array([2, 2]))
        np.testing.assert_allclose(loss, [0.04 + 0.49 + 0.25, 0.04 + 0.09 + 0.25])
        np.testing.assert_allclose(grad[:, [0, 1, 128]], [[0.4, -1.4, 1.0], [0.4, 0.6, -1.0]])

    def test_probability_space_finite_differences(self):
        rng = np.random.default_rng(5702026)
        K = np.array([1, 2, 87, 128])
        y = np.array([128, 0, 86, 127])
        p = np.zeros((len(K), 129))
        for i, k in enumerate(K):
            valid = np.r_[np.arange(k), 128]
            values = rng.random(k + 1) + 0.2
            p[i, valid] = values / values.sum()
        _, gradient = loss_and_grad(p, y, K)
        epsilon = 1e-6
        for i, k in enumerate(K):
            for j in list(range(k)) + [128]:
                plus, minus = p.copy(), p.copy()
                plus[i, j] += epsilon
                minus[i, j] -= epsilon
                numerical = (loss_and_grad(plus, y, K)[0][i] - loss_and_grad(minus, y, K)[0][i]) / (2 * epsilon)
                self.assertAlmostEqual(gradient[i, j], numerical, places=8)

    def test_padding_is_irrelevant_even_if_nonfinite(self):
        p = np.zeros((1, 129))
        p[0, [0, 1, 128]] = [0.2, 0.3, 0.5]
        loss, gradient = loss_and_grad(p, np.array([1]), np.array([2]))
        changed = p.copy()
        changed[0, 2:128] = np.nan
        new_loss, new_gradient = loss_and_grad(changed, np.array([1]), np.array([2]))
        np.testing.assert_array_equal(new_loss, loss)
        np.testing.assert_array_equal(new_gradient, gradient)
        np.testing.assert_array_equal(new_gradient[0, 2:128], 0.0)

    def test_one_hot_prediction_zero_and_opposite_two(self):
        p = np.zeros((2, 129))
        p[0, 0] = 1.0
        p[1, 0] = 1.0
        loss, gradient = loss_and_grad(p, np.array([0, 128]), np.array([1, 1]))
        np.testing.assert_array_equal(loss, [0.0, 2.0])
        np.testing.assert_array_equal(gradient[0], 0.0)

    def test_shared_model_chain_rule(self):
        sys.path.insert(0, str(ROOT))
        import model
        rng = np.random.default_rng(8)
        x = rng.normal(size=(3, 24))
        K = np.array([1, 2, 87])
        y = np.array([0, 128, 86])
        for head in ["pmf", "conditional"]:
            params = model.initialize(5702026)
            params["W2"] = rng.normal(scale=0.02, size=params["W2"].shape)
            p, cache = model.forward(x, K, params, head, return_cache=True)
            _, probability_gradient = loss_and_grad(p, y, K)
            analytical = model.backward(probability_gradient / len(x), cache, params)
            for name, indices in {
                "W1": [(0, 0), (5, 11), (23, 31)],
                "b1": [(0,), (31,)],
                "W2": [(0, 0), (31, 86), (10, 128)],
                "b2": [(0,), (86,), (128,)],
            }.items():
                for index in indices:
                    original = params[name][index]
                    epsilon = 1e-5
                    params[name][index] = original + epsilon
                    upper = loss_and_grad(model.forward(x, K, params, head), y, K)[0].mean()
                    params[name][index] = original - epsilon
                    lower = loss_and_grad(model.forward(x, K, params, head), y, K)[0].mean()
                    params[name][index] = original
                    numerical = (upper - lower) / (2 * epsilon)
                    self.assertAlmostEqual(float(analytical[name][index]), numerical, places=8)

    def test_empty_batch(self):
        loss, gradient = loss_and_grad(np.zeros((0, 129)), np.array([], dtype=int), np.array([], dtype=int))
        self.assertEqual(loss.shape, (0,))
        self.assertEqual(gradient.shape, (0, 129))

    def test_invalid_targets_and_shapes_fail(self):
        p = np.zeros((1, 129))
        for y, k in [(np.array([2]), np.array([2])), (np.array([-1]), np.array([2])), (np.array([0]), np.array([0])), (np.array([0.5]), np.array([2]))]:
            with self.assertRaises(ValueError):
                loss_and_grad(p, y, k)
        with self.assertRaises(ValueError):
            loss_and_grad(p[:, :128], np.array([0]), np.array([2]))


if __name__ == "__main__":
    unittest.main()
