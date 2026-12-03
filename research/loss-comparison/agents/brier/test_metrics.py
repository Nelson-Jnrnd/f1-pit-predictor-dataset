"""Synthetic registered-metric checks; never reads real outcome payloads."""
from pathlib import Path
import sys
import unittest
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
import metrics


def fixture(js, laps=None, y3=None, events=None, in_lap=None):
    n=len(js);laps=np.arange(n)+1 if laps is None else np.array(laps)
    j=np.array(js); k=np.full(n,5)
    features=dict(K=k,L=laps,N=np.full(n,60),key=np.array([['2019-R1-R','44',str(l)] for l in laps]))
    labels=dict(j=j,known=j!=-2,exact=j>=-1,y3=np.array(y3 if y3 is not None else [int(z<3) if z>=0 else 0 if z==-1 else -1 for z in js]),
        event_ref=np.array(events if events is not None else ['e' if z>=0 else '' for z in js]),
        in_lap=np.array(in_lap if in_lap is not None else [-1]*n),
        group=np.array(['e' if z>=0 else 'none' if z==-1 else 'unknown' for z in js]),a=np.maximum(j,0),b=np.maximum(j,0))
    p=np.zeros((n,129));p[:,:5]=.1;p[:,128]=.5
    return p,features,labels


class MetricsTests(unittest.TestCase):
    def test_exact_none_unknown_and_display_sum(self):
        p,f,l=fixture([0,-1,-2]);r=metrics.checkpoint_metrics(p,f,l)
        np.testing.assert_allclose(r['log_loss'][:2],-np.log([.1,.5]))
        np.testing.assert_allclose(r['full_brier'][:2],[1.1,.3])
        np.testing.assert_allclose(r['noevent_brier'][:2],[.25,.25])
        self.assertTrue(np.isnan(r['log_loss'][2]));self.assertTrue(np.isnan(r['noevent_brier'][2]))
        np.testing.assert_allclose(r['psoon'],.3)
        self.assertEqual(metrics.summarize(r)['known_timing'],2)

    def test_bounded_and_missing_not_guessed(self):
        p,f,l=fixture([-3,-2,-1]);l['a'][0]=1;l['b'][0]=3;l['y3'][0]=-1;p[2]=np.nan
        r=metrics.checkpoint_metrics(p,f,l)
        self.assertAlmostEqual(r['log_loss'][0],-np.log(.3))
        self.assertTrue(np.isnan(r['full_brier'][0]));self.assertTrue(np.isnan(r['distance'][0]))
        self.assertTrue(np.isnan(r['log_loss'][2]));self.assertFalse(r['forecast_available'][2])
        self.assertEqual(metrics.warning_metrics(r)['checkpoint']['missing_forecast_known'],1)

    def test_checkpoint_distinct_stop_and_episode_denominators(self):
        p,f,l=fixture([4,0,0,-2,-1,4,0],laps=[1,2,3,4,5,7,8],
            y3=[0,1,1,-1,0,0,1],events=['a','a','a','','','b','b'],in_lap=[9,9,9,-1,-1,11,11])
        # All flagged; missing lap 6 breaks two episodes. First episode mixed/useful.
        r=metrics.checkpoint_metrics(p,f,l);w=metrics.warning_metrics(r)
        self.assertEqual(w['checkpoint']['TP'],3);self.assertEqual(w['checkpoint']['FP'],3)
        self.assertEqual(w['checkpoint']['precision'],.5);self.assertEqual(w['checkpoint']['recall'],1.)
        self.assertEqual(w['distinct_stops']['detected'],2)
        self.assertEqual(w['distinct_stops']['repeated_correct_flags'],1)
        self.assertEqual(w['distinct_stops']['first_useful_lead_in_laps']['max'],7)
        self.assertEqual(w['episodes']['total'],2);self.assertEqual(w['episodes']['mixed'],2)
        self.assertEqual(w['episodes']['useful'],2)

    def test_false_unresolved_gap_and_unknown_lead(self):
        p,f,l=fixture([-1,-1,-2,0],laps=[1,2,4,6],events=['','','','z'])
        r=metrics.checkpoint_metrics(p,f,l);w=metrics.warning_metrics(r)
        self.assertEqual(w['episodes']['false'],1);self.assertEqual(w['episodes']['unresolved'],1)
        self.assertEqual(w['episodes']['useful'],1);self.assertEqual(w['episodes']['total'],3)
        self.assertEqual(w['episodes']['false_per_eligible_driver_race'],1.)
        self.assertEqual(w['distinct_stops']['first_useful_lead_in_laps']['unavailable'],1)

    def test_cutoff_exactly_inclusive_and_unflagged_break(self):
        p,f,l=fixture([0,0,0]);p[:,:5]=0;p[:,0]=[.23,.229,.24];p[:,128]=1-p[:,0]
        w=metrics.warning_metrics(metrics.checkpoint_metrics(p,f,l))
        self.assertEqual(w['checkpoint']['TP'],2);self.assertEqual(w['checkpoint']['FN'],1)
        self.assertEqual(w['episodes']['total'],2)

    def test_invalid_distribution_rejected(self):
        p,f,l=fixture([0]);p[0,5]=.01
        with self.assertRaises(ValueError):metrics.checkpoint_metrics(p,f,l)
        p[0,5]=0;p[0,0]=-.1;p[0,128]=.7
        with self.assertRaises(ValueError):metrics.checkpoint_metrics(p,f,l)

    def test_reliability_denominators(self):
        bins=metrics.probability_groups(np.linspace(0,1,23),np.r_[np.zeros(11),np.ones(11),-1])
        self.assertEqual(len(bins),10);self.assertEqual(sum(b['n'] for b in bins),22)

if __name__=='__main__':unittest.main()
