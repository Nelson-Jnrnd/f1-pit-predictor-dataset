"""Constructed-data runner checks; never opens race archives or fits race data.

The temporary synthetic fits exercise continuation, failure and seal behavior.
They are not registered experiment slots or empirical model comparisons.
"""
from __future__ import annotations
import contextlib
import copy
import importlib.util
import io
import json
from pathlib import Path
import tempfile
import types
import unittest
from unittest.mock import patch
import numpy as np
import run


TRAIN1={'season':2018,'round':1,'date':'2018-01-01','session':'R'}
TRAIN2={'season':2018,'round':2,'date':'2018-02-01','session':'R'}
VAL={'season':2019,'round':1,'date':'2019-01-01','session':'R'}
YEAR=2019
ARM='DIRECT_LOG'
SEED=5702026


def json_file(path, body):
    run.data.atomic_json(path,body)


def feature_arrays(x, race=VAL):
    x=np.asarray(x,dtype=float);n=len(x)
    return dict(x=x,K=np.full(n,3,dtype=np.int16),L=np.arange(n,dtype=np.int16),
        N=np.full(n,10,dtype=np.int16),
        key=np.asarray([[run.data.race_id(race),'1',str(i)] for i in range(n)],dtype='U32'),
        observation_ref=np.asarray(['observation-'+str(i) for i in range(n)],dtype='U64'),
        episode_ref=np.asarray(['episode-'+str(i) for i in range(n)],dtype='U64'),
        initialization_ref=np.asarray(['initialization']*n,dtype='U64'))


def fit_fixture(base):
    output=Path(base)/'output';cache=Path(base)/'cache'
    output.mkdir(parents=True);cache.mkdir(parents=True)
    json_file(output/'FREEZE.json',{'constructed_fixture':True})
    folder=output/str(YEAR);folder.mkdir()
    rng=np.random.default_rng(141)
    X=rng.normal(size=(5,24))
    run.data._save_npz(folder/'training.npz',X=X,K=np.array([1,2,3,4,3]),
        y=np.array([128,1,0,128,2]),event_weights=np.array([.5,.5,1,1.5,1.5]),
        mean=np.zeros(24),scale=np.ones(24),key=np.asarray(['a','b','c','d','e']),
        groups=np.asarray(['a','a','b','c','d']))
    json_file(folder/'training-seal.json',{'training_sha256':run.data.sha(folder/'training.npz'),
        'spec':{'cutoff':VAL['date']}})
    return output,cache


def prediction_fixture(base):
    output,cache=fit_fixture(base)
    folder=output/str(YEAR)/ARM/str(SEED);folder.mkdir(parents=True)
    params=run.model.initialize(SEED)
    run.data._save_npz(folder/'model.npz',**params,mean=np.zeros(24),scale=np.ones(24))
    json_file(folder/'fit-seal.json',{'model_sha256':run.data.sha(folder/'model.npz'),
        'head':'pmf','config':{'arm':ARM,'seed':SEED,'year':YEAR}})
    race_folder=cache/run.data.require_race(VAL);race_folder.mkdir()
    x=feature_arrays(np.zeros((2,24)))
    run.data._save_npz(race_folder/'features.npz',**x)
    json_file(race_folder/'features-seal.json',{'features_sha256':run.data.sha(race_folder/'features.npz')})
    return output,cache,folder,x


class RunnerConstructedTests(unittest.TestCase):
    def test_prepare_scaler_and_weights_use_resolved_training_only(self):
        with tempfile.TemporaryDirectory() as td:
            output=Path(td)/'output';cache=Path(td)/'cache';output.mkdir();cache.mkdir()
            json_file(output/'FREEZE.json',{'fixture':True})
            spec={'year':YEAR,'cutoff':VAL['date'],'training':[TRAIN1,TRAIN2],'validation':[VAL]}
            xs={}
            labels={}
            for r,xvals,js,exact,events,groups in [
                (TRAIN1,[1.,3.,1000.],[0,0,-2],[True,True,False],['event-a','event-a',''],['event-a','event-a','unknown']),
                (TRAIN2,[5.],[-1],[True],[''],['none-b'])]:
                x=np.zeros((len(xvals),24));x[:,0]=xvals;x[:,1]=3.
                rid=run.data.require_race(r);folder=cache/rid;folder.mkdir()
                xs[rid]=feature_arrays(x,r)
                labels[rid]={'j':np.asarray(js),'exact':np.asarray(exact),
                    'event_ref':np.asarray(events),'group':np.asarray(groups)}
                run.data._save_npz(folder/'features.npz',**xs[rid])
                run.data._save_npz(folder/'labels.npz',**labels[rid])
            requested=[]
            def load_features(c,races):
                self.assertEqual(c,cache);self.assertEqual(len(races),1)
                requested.append(races[0])
                self.assertNotEqual(races[0],VAL)
                return xs[run.data.require_race(races[0])]
            def load_labels(c,race,**kwargs):
                self.assertEqual(kwargs,{'purpose':'TRAIN','fold':YEAR,'cutoff':VAL['date']})
                return labels[run.data.require_race(race)]
            with patch.object(run,'gate',return_value={}),patch.object(run,'fold_spec',return_value=spec),\
                 patch.object(run.data,'load_features',side_effect=load_features),\
                 patch.object(run.data,'load_labels',side_effect=load_labels):
                meta=run.prepare(output,cache,YEAR)
            self.assertEqual(requested,[TRAIN1,TRAIN2]);self.assertEqual(meta['rows'],3)
            z=run.read_npz(output/str(YEAR)/'training.npz')
            self.assertAlmostEqual(z['mean'][0],3.)
            self.assertAlmostEqual(z['scale'][0],np.std([1.,3.,5.]))
            self.assertEqual(z['mean'][1],3.);self.assertEqual(z['scale'][1],1.)
            np.testing.assert_allclose(z['event_weights'],[.75,.75,1.5])
            np.testing.assert_array_equal(z['y'],[0,0,128])
            with patch.object(run,'gate',return_value={}),patch.object(run,'fold_spec',return_value=spec),\
                 patch.object(run.data,'load_features',side_effect=AssertionError('No second preparation read')):
                self.assertEqual(run.prepare(output,cache,YEAR),meta)
            with (output/str(YEAR)/'training.npz').open('ab') as f:f.write(b'tamper')
            with patch.object(run,'gate',return_value={}),patch.object(run,'fold_spec',return_value=spec):
                with self.assertRaisesRegex(ValueError,'Prepared training changed'):run.prepare(output,cache,YEAR)

    def test_exact_optimizer_rng_resume_matches_uninterrupted_fit(self):
        with tempfile.TemporaryDirectory() as td:
            a,ca=fit_fixture(Path(td)/'a');b,cb=fit_fixture(Path(td)/'b')
            real_write=run.data.atomic_json
            def interrupt_after_epoch(path,value):
                real_write(path,value)
                if Path(path).name=='checkpoint.json' and value['epochs']==3:
                    raise KeyboardInterrupt('Constructed process interruption after sealed epoch')
            with patch.object(run,'gate',return_value={}),contextlib.redirect_stdout(io.StringIO()):
                run._fit(a,ca,YEAR,ARM,SEED)
                with patch.object(run.data,'atomic_json',side_effect=interrupt_after_epoch):
                    with self.assertRaises(KeyboardInterrupt):run._fit(b,cb,YEAR,ARM,SEED)
                self.assertFalse((b/str(YEAR)/ARM/str(SEED)/'failure.json').exists())
                run._fit(b,cb,YEAR,ARM,SEED)
            for filename in ['model.npz','checkpoint.npz']:
                xa=run.read_npz(a/str(YEAR)/ARM/str(SEED)/filename)
                xb=run.read_npz(b/str(YEAR)/ARM/str(SEED)/filename)
                self.assertEqual(xa.keys(),xb.keys())
                for name in xa:np.testing.assert_array_equal(xa[name],xb[name],err_msg=name)
            seal=run.data.read_json(b/str(YEAR)/ARM/str(SEED)/'fit-seal.json')
            self.assertEqual(seal['epochs'],30);self.assertEqual(seal['optimizer_steps'],30)

    def test_completed_fit_is_verified_without_extra_fit(self):
        with tempfile.TemporaryDirectory() as td:
            output,cache=fit_fixture(td)
            with patch.object(run,'gate',return_value={}),contextlib.redirect_stdout(io.StringIO()):
                run._fit(output,cache,YEAR,ARM,SEED)
                with patch.object(run.model,'initialize',side_effect=AssertionError('No extra fit')):
                    run._fit(output,cache,YEAR,ARM,SEED)
                with (output/str(YEAR)/ARM/str(SEED)/'model.npz').open('ab') as f:f.write(b'tamper')
                with self.assertRaisesRegex(ValueError,'Completed fit changed'):run._fit(output,cache,YEAR,ARM,SEED)

    def test_training_ledger_precedes_payload_read(self):
        with tempfile.TemporaryDirectory() as td:
            output,cache=fit_fixture(td);reader=run.read_npz;seen=[]
            def checked_read(path):
                if Path(path).name=='training.npz':
                    entries=[json.loads(v) for v in (cache/'actual-reads.jsonl').read_text().splitlines()]
                    self.assertEqual(entries[-1]['operation'],'READ_PREPARED_TRAINING')
                    self.assertEqual(entries[-1]['arm'],ARM);seen.append(True)
                return reader(path)
            with patch.object(run,'gate',return_value={}),patch.object(run,'read_npz',side_effect=checked_read),\
                 contextlib.redirect_stdout(io.StringIO()):run._fit(output,cache,YEAR,ARM,SEED)
            self.assertEqual(seen,[True])

    def test_nonfinite_loss_consumes_failure_without_fit_seal_or_retry(self):
        with tempfile.TemporaryDirectory() as td:
            output,cache=fit_fixture(td)
            bad=types.SimpleNamespace(loss_and_grad=lambda p,y,k:(np.full(len(p),np.nan),np.zeros_like(p)))
            with patch.object(run,'gate',return_value={}),patch.dict(run.LOSSES,{ARM:bad}),\
                 contextlib.redirect_stdout(io.StringIO()):run._fit(output,cache,YEAR,ARM,SEED)
            folder=output/str(YEAR)/ARM/str(SEED)
            self.assertTrue((folder/'failure.json').exists());self.assertFalse((folder/'fit-seal.json').exists())
            with patch.object(run,'gate',return_value={}),patch.object(run.model,'initialize',side_effect=AssertionError('Failed slot cannot retry')),\
                 contextlib.redirect_stdout(io.StringIO()):run._fit(output,cache,YEAR,ARM,SEED)

    def test_malformed_gradient_consumes_failure(self):
        with tempfile.TemporaryDirectory() as td:
            output,cache=fit_fixture(td)
            bad=types.SimpleNamespace(loss_and_grad=lambda p,y,k:(np.zeros(len(p)),np.zeros((len(p),1))))
            with patch.object(run,'gate',return_value={}),patch.dict(run.LOSSES,{ARM:bad}),\
                 contextlib.redirect_stdout(io.StringIO()):run._fit(output,cache,YEAR,ARM,SEED)
            failure=run.data.read_json(output/str(YEAR)/ARM/str(SEED)/'failure.json')
            self.assertIn('Invalid/nonfinite',failure['reason'])

    def test_timeout_is_a_consumed_failure_not_a_shortened_fit(self):
        with tempfile.TemporaryDirectory() as td:
            output,cache=fit_fixture(td)
            with patch.object(run,'gate',return_value={}),patch.object(run.time,'monotonic',side_effect=[0.,601.]),\
                 contextlib.redirect_stdout(io.StringIO()):run._fit(output,cache,YEAR,ARM,SEED)
            folder=output/str(YEAR)/ARM/str(SEED);f=run.data.read_json(folder/'failure.json')
            self.assertEqual(f['failure_type'],'TimeoutError');self.assertEqual(f['epochs_completed'],0)
            self.assertFalse((folder/'fit-seal.json').exists())

    def test_changed_checkpoint_refuses_continuation(self):
        with tempfile.TemporaryDirectory() as td:
            output,cache=fit_fixture(td);real_write=run.data.atomic_json
            def interrupt(path,value):
                real_write(path,value)
                if Path(path).name=='checkpoint.json':raise KeyboardInterrupt()
            with patch.object(run,'gate',return_value={}),patch.object(run.data,'atomic_json',side_effect=interrupt):
                with self.assertRaises(KeyboardInterrupt):run._fit(output,cache,YEAR,ARM,SEED)
            with (output/str(YEAR)/ARM/str(SEED)/'checkpoint.npz').open('ab') as f:f.write(b'tamper')
            with patch.object(run,'gate',return_value={}):
                with self.assertRaisesRegex(ValueError,'Checkpoint identity changed'):run._fit(output,cache,YEAR,ARM,SEED)

    def test_completed_forecast_resume_checks_model_and_does_not_reinfer(self):
        with tempfile.TemporaryDirectory() as td:
            output,cache,folder,x=prediction_fixture(td)
            with patch.object(run,'gate',return_value={}),patch.object(run.data,'load_features',return_value=x):
                before=run.predict_race(output,cache,YEAR,ARM,SEED,VAL)
                with patch.object(run.model,'forward',side_effect=AssertionError('No repeat inference')):
                    self.assertEqual(run.predict_race(output,cache,YEAR,ARM,SEED,VAL),before)
                with (folder/'model.npz').open('ab') as f:f.write(b'tamper')
                with self.assertRaisesRegex(ValueError,'Fitted model changed'):
                    run.predict_race(output,cache,YEAR,ARM,SEED,VAL)

    def test_completed_forecast_is_bound_to_fit_metadata(self):
        with tempfile.TemporaryDirectory() as td:
            output,cache,folder,x=prediction_fixture(td)
            with patch.object(run,'gate',return_value={}),patch.object(run.data,'load_features',return_value=x):
                run.predict_race(output,cache,YEAR,ARM,SEED,VAL)
                fit=run.data.read_json(folder/'fit-seal.json');fit['head']='conditional'
                json_file(folder/'fit-seal.json',fit)
                with self.assertRaisesRegex(ValueError,'Completed forecast changed'):
                    run.predict_race(output,cache,YEAR,ARM,SEED,VAL)

    def test_labels_require_all_18_forecasts_and_ledger_precedes_cached_read(self):
        with tempfile.TemporaryDirectory() as td:
            cache=Path(td)/'cache';cache.mkdir();folder=cache/run.data.require_race(VAL);folder.mkdir()
            json_file(cache/'partition.json',{'partition':[VAL]})
            x=feature_arrays(np.zeros((2,24)))
            run.data._save_npz(folder/'features.npz',**x)
            feature_hash=run.data.sha(folder/'features.npz')
            json_file(folder/'features-seal.json',{'features_sha256':feature_hash})
            run.data._save_npz(folder/'labels.npz',j=np.array([1,-1]),known=np.array([True,True]))
            json_file(folder/'labels-seal.json',{'features_sha256':feature_hash,'labels_sha256':run.data.sha(folder/'labels.npz')})
            entries=[]
            for arm in run.ARMS:
                for seed in run.SEEDS:
                    dest=Path(td)/f'{arm}-{seed}.npz';run.data._save_npz(dest,p=np.array([[.2,.3,.1]+[0.]*125+[.4]]))
                    entries.append({'arm':arm,'seed':seed,'forecast_path':str(dest),'sha256':run.data.sha(dest)})
            seal=Path(td)/'race-seal.json'
            body={'race_id':run.data.race_id(VAL),'features_sha256':feature_hash,'entries':entries}
            kwargs=dict(purpose='VALIDATE',fold=YEAR,cutoff=VAL['date'],forecast_seal=seal,arms=run.ARMS,seeds=run.SEEDS)
            with patch.object(run.data,'require_complete_features',return_value={}):
                body['entries']=entries[:-1];json_file(seal,body)
                with self.assertRaisesRegex(ValueError,'All18|All 18'):run.data.load_labels(cache,VAL,**kwargs)
                self.assertFalse((cache/'actual-reads.jsonl').exists())
                body['entries']=entries;json_file(seal,body)
                reader=run.data.np.load;seen=[]
                def checked_read(path,*args,**kw):
                    if Path(path).name=='labels.npz':
                        ledger=[json.loads(v) for v in (cache/'actual-reads.jsonl').read_text().splitlines()]
                        self.assertEqual(ledger[-1]['purpose'],'VALIDATE')
                        self.assertEqual(len(ledger[-1]['forecast_seal']['entries']),18);seen.append(True)
                    return reader(path,*args,**kw)
                with patch.object(run.data.np,'load',side_effect=checked_read):
                    labels=run.data.load_labels(cache,VAL,**kwargs)
                np.testing.assert_array_equal(labels['j'],[1,-1]);self.assertEqual(seen,[True])
                with Path(entries[0]['forecast_path']).open('ab') as f:f.write(b'tamper')
                count=len((cache/'actual-reads.jsonl').read_text().splitlines())
                with self.assertRaisesRegex(ValueError,'Forecast seal payload mismatch'):run.data.load_labels(cache,VAL,**kwargs)
                self.assertEqual(len((cache/'actual-reads.jsonl').read_text().splitlines()),count)

    def test_retained_fit_failure_identity_is_checked(self):
        with tempfile.TemporaryDirectory() as td:
            output,cache=fit_fixture(td)
            bad=types.SimpleNamespace(loss_and_grad=lambda p,y,k:(np.full(len(p),np.nan),np.zeros_like(p)))
            with patch.object(run,'gate',return_value={}),patch.dict(run.LOSSES,{ARM:bad}),contextlib.redirect_stdout(io.StringIO()):
                run._fit(output,cache,YEAR,ARM,SEED)
            path=output/str(YEAR)/ARM/str(SEED)/'failure.json'
            f=run.data.read_json(path);f['config']['seed']=-1;json_file(path,f)
            with patch.object(run,'gate',return_value={}):
                with self.assertRaisesRegex(ValueError,'Changed fit failure identity'):run._fit(output,cache,YEAR,ARM,SEED)

    def test_retained_inference_failure_is_bound_and_never_retried(self):
        with tempfile.TemporaryDirectory() as td:
            output,cache,folder,x=prediction_fixture(td)
            with patch.object(run,'gate',return_value={}),patch.object(run,'fold_spec',return_value={'validation':[VAL]}),\
                 patch.object(run,'SEEDS',(SEED,)),patch.object(run,'_fit'),\
                 patch.object(run.data,'load_features',return_value=x),\
                 patch.object(run.model,'forward',side_effect=FloatingPointError('constructed nonfinite inference')),\
                 contextlib.redirect_stdout(io.StringIO()):
                run.run_arm(output,cache,YEAR,ARM)
            path=folder/'forecasts'/f'{run.data.require_race(VAL)}-failure.json'
            self.assertTrue(path.exists())
            with patch.object(run,'gate',return_value={}),patch.object(run.model,'forward',side_effect=AssertionError('No inference retry')):
                a=run.predict_race(output,cache,YEAR,ARM,SEED,VAL)
                self.assertEqual(a['status'],'FAILED')
                failure=run.data.read_json(path);failure['binding']['seed']=-1;json_file(path,failure)
                with self.assertRaisesRegex(ValueError,'Changed inference failure identity'):
                    run.predict_race(output,cache,YEAR,ARM,SEED,VAL)

    def test_race_seal_requires_metadata_and_rejects_conflicts(self):
        with tempfile.TemporaryDirectory() as td:
            output,cache,folder,x=prediction_fixture(td)
            rid=run.data.require_race(VAL);dest=folder/'forecasts'/f'{rid}.npz';dest.parent.mkdir()
            run.data._save_npz(dest,p=np.ones((1,129))/129)
            with patch.object(run,'gate',return_value={}),patch.object(run,'ARMS',(ARM,)),patch.object(run,'SEEDS',(SEED,)):
                with self.assertRaisesRegex(ValueError,'Missing completed forecast/failure'):
                    run.seal_race(output,cache,YEAR,VAL)
                with patch.object(run.data,'load_features',return_value=x):
                    run.predict_race(output,cache,YEAR,ARM,SEED,VAL)
                seal=run.seal_race(output,cache,YEAR,VAL)
                self.assertEqual(len(run.data.read_json(seal)['entries']),1)
                json_file(dest.parent/f'{rid}-failure.json',{'reason':'constructed conflict'})
                with self.assertRaisesRegex(ValueError,'Conflicting forecast and failure seals'):
                    run.seal_race(output,cache,YEAR,VAL)

    def test_gate_checks_frozen_population(self):
        with tempfile.TemporaryDirectory() as td:
            output=Path(td)/'output';cache=Path(td)/'cache';output.mkdir();cache.mkdir()
            json_file(cache/'partition.json',{'fixture':'population'})
            json_file(cache/'feature-build-complete.json',{'fixture':'features'})
            rev=Path(td)/'reviews'/'PREFIT_REVIEW.json';rev.parent.mkdir();json_file(rev,{'outcome':'PASS'})
            json_file(output/'FREEZE.json',dict(source_hashes={'fixture':'source'},prefit_review_sha256=run.data.sha(rev),
                partition_sha256=run.data.sha(cache/'partition.json'),feature_build_sha256=run.data.sha(cache/'feature-build-complete.json')))
            with patch.object(run,'ROOT',Path(td)),patch.object(run,'source_hashes',return_value={'fixture':'source'}),\
                 patch.object(run.data,'require_complete_features',return_value={}):
                run.gate(output,cache)
                json_file(cache/'partition.json',{'fixture':'changed population'})
                with self.assertRaisesRegex(ValueError,'Frozen feature population changed'):run.gate(output,cache)

    def test_protected_race_metadata_is_rejected(self):
        with self.assertRaises(ValueError):run.data.require_race({'season':2026,'round':1,'date':'2026-01-01'})


if __name__=='__main__':unittest.main()
