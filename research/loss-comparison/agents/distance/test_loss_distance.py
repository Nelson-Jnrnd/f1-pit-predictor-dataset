"""Numerical checks of the registered timing-distance score; no fitting."""
from __future__ import annotations
import importlib.util
from pathlib import Path
import unittest
import numpy as np

PATH = Path(__file__).resolve().parents[2] / "loss_distance.py"
spec = importlib.util.spec_from_file_location("loss_distance", PATH)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
loss_and_grad = module.loss_and_grad


def row(masses, none):
    p = np.zeros(129)
    p[:len(masses)] = masses
    p[128] = none
    return p


class TimingDistanceTests(unittest.TestCase):
    def test_hand_calculated(self):
        # q=.2, eventconditional masses(.25,.5,.25), actualmiddle region.
        p = row([.2,.4,.2],.2)[None,:]
        loss, grad = loss_and_grad(p,[1],[3])
        self.assertAlmostEqual(loss[0],.04 + (.25**2 + (-.25)**2)/2)
        np.testing.assert_allclose(grad[0,[0,1,2,128]], [0,-.3125,0,.24375],atol=1e-14)

    def test_none_only_uses_none_probability(self):
        p = np.array([row([.2,.4,.2],.2),row([.1,.5,.2],.2)])
        loss, grad = loss_and_grad(p,[128,128],[3,3])
        np.testing.assert_allclose(loss,[.64,.64])
        np.testing.assert_allclose(grad[:,:128],0)
        np.testing.assert_allclose(grad[:,128],-1.6)

    def test_one_region_no_artificial_timing_distance(self):
        p=np.array([row([.7],.3),row([.7],.3)])
        loss,grad=loss_and_grad(p,[0,128],[1,1])
        np.testing.assert_allclose(loss,[.09,.49])
        np.testing.assert_allclose(grad[:,:128],0)
        np.testing.assert_allclose(grad[:,128],[.6,-1.4])

    def test_perfect_known_outcomes(self):
        p=np.array([row([0,1,0],0),row([0],1)])
        loss,grad=loss_and_grad(p,[1,128],[3,1])
        np.testing.assert_allclose(loss,0)
        np.testing.assert_allclose(grad,0)

    def test_padding_is_not_used(self):
        p=np.array([row([.7],.3),row([.2,.4,.2],.2)])
        baseline=loss_and_grad(p,[0,1],[1,3])
        p[0,1:128]=np.nan
        p[1,3:128]=np.inf
        got=loss_and_grad(p,[0,1],[1,3])
        np.testing.assert_allclose(got[0],baseline[0])
        np.testing.assert_allclose(got[1],baseline[1])

    def test_raw_coordinate_derivatives(self):
        rng=np.random.default_rng(913)
        for k in [1,2,3,17,87,128]:
            masses=rng.dirichlet(np.ones(k+1)*2)
            p=row(masses[:-1],masses[-1])[None,:]
            for y in [0,k-1,128]:
                _,g=loss_and_grad(p,[y],[k])
                for j in sorted(set([0,k//2,k-1,128])):
                    h=1e-7
                    hi=p.copy();lo=p.copy();hi[0,j]+=h;lo[0,j]-=h
                    estimate=(loss_and_grad(hi,[y],[k])[0][0]
                              -loss_and_grad(lo,[y],[k])[0][0])/(2*h)
                    self.assertAlmostEqual(g[0,j],estimate,delta=2e-7)

    def test_simplex_directional_derivatives(self):
        rng=np.random.default_rng(151)
        for k in [1,2,5,87,128]:
            masses=rng.dirichlet(np.ones(k+1)*3)
            p=row(masses[:-1],masses[-1])[None,:]
            for y in [k//2,128]:
                _,g=loss_and_grad(p,[y],[k])
                # Random zero-sum displacement across active masses.
                d=rng.normal(size=k+1);d-=d.mean()
                direction=row(d[:-1],d[-1])[None,:]
                h=1e-7
                numerical=(loss_and_grad(p+h*direction,[y],[k])[0][0]
                           -loss_and_grad(p-h*direction,[y],[k])[0][0])/(2*h)
                self.assertAlmostEqual(float(np.sum(g*direction)),numerical,delta=3e-7)

    def test_near_miss_costs_less_in_point_limit(self):
        # q and eventtruth fixed, moving point mass fromadjacent todistant region.
        near=row([0,0,0,1,0,0,0],0)[None,:]
        far=row([0,0,0,0,0,0,1],0)[None,:]
        self.assertLess(loss_and_grad(near,[2],[7])[0][0],
                        loss_and_grad(far,[2],[7])[0][0])

    def test_expected_score_minimized_at_truth_fixture(self):
        truth=np.array([.2,.3,.1,.4])
        K=np.repeat(3,4);y=np.array([0,1,2,128])
        perfect=np.repeat(row(truth[:-1],truth[-1])[None,:],4,axis=0)
        correct=float(loss_and_grad(perfect,y,K)[0]@truth)
        for guess in [[.1,.4,.1,.4],[.2,.2,.2,.4],[.2,.3,.2,.3],[.4,.1,.1,.4]]:
            predictions=np.repeat(row(guess[:-1],guess[-1])[None,:],4,axis=0)
            self.assertGreater(float(loss_and_grad(predictions,y,K)[0]@truth),correct)

    def test_empty_batch(self):
        loss,grad=loss_and_grad(np.zeros((0,129)),[],[])
        self.assertEqual(loss.shape,(0,));self.assertEqual(grad.shape,(0,129))

    def test_unknown_and_out_of_grid_labels_rejected(self):
        p=np.array([row([.5,.2],.3)])
        for y in [-1,2,127,np.nan,.5]:
            with self.assertRaises(ValueError):loss_and_grad(p,[y],[2])


if __name__ == "__main__":unittest.main()
