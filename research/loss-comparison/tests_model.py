"""Meaningful mathematical fixtures for the shared probability engine."""
import unittest
import numpy as np

import model


class ProbabilityEngineTests(unittest.TestCase):
    def setUp(self):
        self.rng = np.random.default_rng(4302)
        self.k = np.array([1, 2, 5, 87, 128])
        self.logits = self.rng.normal(0, 0.2, (len(self.k), model.OUTPUT_DIM))

    def test_normalization_mask_floor_and_initial_pairing(self):
        zero = np.zeros_like(self.logits)
        paired = []
        for head in ("pmf", "conditional"):
            p = model.logits_to_distribution(self.logits, self.k, head)
            np.testing.assert_allclose(p.sum(axis=1), 1.0, atol=2e-15, rtol=0)
            for row, k in enumerate(self.k):
                self.assertTrue(np.all(p[row, :k] >= model.DEFAULT_FLOOR))
                self.assertGreaterEqual(p[row, model.NONE_INDEX], model.DEFAULT_FLOOR)
                self.assertTrue(np.all(p[row, k:model.NONE_INDEX] == 0))
            paired.append(model.logits_to_distribution(zero, self.k, head))
        np.testing.assert_allclose(paired[0], paired[1], atol=5e-16, rtol=0)

    def test_distribution_gradients_with_floor_and_padding(self):
        g = self.rng.normal(size=self.logits.shape)
        eps = 1e-5
        for head in ("pmf", "conditional"):
            _, cache = model.logits_to_distribution(self.logits, self.k, head,
                                                    return_cache=True)
            analytical = model.distribution_backward(g, cache)
            for row, k in enumerate(self.k):
                columns = sorted({0, 1, max(0, int(k) - 2), int(k) - 1, 127, 128})
                for col in columns:
                    with self.subTest(head=head, row=row, col=col):
                        plus = self.logits.copy()
                        minus = self.logits.copy()
                        plus[row, col] += eps
                        minus[row, col] -= eps
                        a = np.sum(model.logits_to_distribution(plus, self.k, head) * g)
                        b = np.sum(model.logits_to_distribution(minus, self.k, head) * g)
                        self.assertAlmostEqual(analytical[row, col], (a - b) / (2 * eps),
                                               delta=3e-9)

    def test_full_parameter_gradient(self):
        x = self.rng.normal(size=(5, 3))
        params = model.initialize(22, input_dim=3, hidden_dim=4)
        params["W2"][:] = self.rng.normal(0, 0.04, params["W2"].shape)
        labels = np.array([128, 1, 2, 67, 120])
        l2 = 0.0001
        eps = 1e-5
        for head in ("pmf", "conditional"):
            p, cache = model.forward(x, self.k, params, head, return_cache=True)
            g = np.zeros_like(p)
            g[np.arange(5), labels] = -1.0 / p[np.arange(5), labels] / 5
            analytical = model.backward(g, cache, params, l2=l2)

            def objective():
                q = model.forward(x, self.k, params, head)
                return -np.log(q[np.arange(5), labels]).mean() + model.regularization_loss(params, l2)

            for name in params:
                entries = list(np.ndindex(params[name].shape))
                selected = entries if len(entries) <= 12 else [entries[i] for i in np.linspace(0, len(entries)-1, 12, dtype=int)]
                for idx in selected:
                    with self.subTest(head=head, name=name, index=idx):
                        value = params[name][idx]
                        params[name][idx] = value + eps
                        a = objective()
                        params[name][idx] = value - eps
                        b = objective()
                        params[name][idx] = value
                        self.assertAlmostEqual(analytical[name][idx], (a - b) / (2 * eps),
                                               delta=2e-8)

    def test_padding_cannot_change_a_forecast(self):
        for head in ("pmf", "conditional"):
            a = model.logits_to_distribution(self.logits, self.k, head)
            changed = self.logits.copy()
            for row, k in enumerate(self.k):
                # Conditional final region has no dedicated rate logit either.
                start = int(k) if head == "pmf" else int(k) - 1
                changed[row, start:model.NONE_INDEX] += 100.0
            b = model.logits_to_distribution(changed, self.k, head)
            np.testing.assert_array_equal(a, b)

    def test_extreme_logits_remain_finite_and_normalized(self):
        extreme = self.rng.choice([-1000.0, 1000.0], self.logits.shape)
        for head in ("pmf", "conditional"):
            p, cache = model.logits_to_distribution(extreme, self.k, head, return_cache=True)
            self.assertTrue(np.all(np.isfinite(p)))
            np.testing.assert_allclose(p.sum(axis=1), 1.0, atol=2e-15, rtol=0)
            self.assertTrue(np.all(np.isfinite(model.distribution_backward(np.ones_like(p), cache))))

    def test_invalid_grid_and_gradient_fail_closed(self):
        for k in ([0, 2, 5, 87, 128], [1, 2, 5, 87, 129], [1, 1.5, 5, 87, 128]):
            with self.assertRaises(ValueError):
                model.logits_to_distribution(self.logits, k)
        with self.assertRaises(ValueError):
            model.logits_to_distribution(self.logits, self.k, floor=0.1)
        _, cache = model.logits_to_distribution(self.logits, self.k, return_cache=True)
        with self.assertRaises(ValueError):
            model.distribution_backward(np.full_like(self.logits, np.nan), cache)

    def test_adam_first_step_and_zero_output_initialization(self):
        p = model.initialize(98, input_dim=3, hidden_dim=4)
        self.assertTrue(np.all(p["W2"] == 0))
        self.assertTrue(np.all(p["b2"] == 0))
        before = {n: v.copy() for n, v in p.items()}
        g = {n: np.ones_like(v) * 2 for n, v in p.items()}
        adam = model.Adam()
        adam.step(p, g)
        for n in p:
            np.testing.assert_allclose(p[n], before[n] - .001 * 2 / (2 + 1e-8),
                                       atol=1e-14, rtol=0)


if __name__ == "__main__":
    unittest.main()
