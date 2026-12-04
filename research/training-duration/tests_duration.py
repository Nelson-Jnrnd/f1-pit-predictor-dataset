"""Constructed tests only: no race fitting or validation outcome access."""
import copy,json,subprocess,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import numpy as np
import duration as d

class DurationTests(unittest.TestCase):
    def setUp(self):
        self.t=tempfile.TemporaryDirectory();self.addCleanup(self.t.cleanup);self.root=Path(self.t.name)
    def fixture(self):
        rng=np.random.default_rng(123);X=rng.normal(size=(17,24));K=np.array([1,2,3,4,8,128,2,3,4,5,6,7,8,9,10,11,12]);y=np.array([128,0,2,1,128,120,1,2,3,4,5,6,7,8,9,10,128]);return X,K,y
    def test_exact_adam_rng_resume_all_conditions(self):
        X,K,y=self.fixture();w=np.linspace(.2,1.8,len(y))
        for arm in d.ARMS:
            head='conditional' if arm=='CONDITIONAL_LOG' else 'pmf';loss=d.run.LOSSES[arm].loss_and_grad
            p=d.model.initialize(51);o=d.model.Adam();rng=np.random.default_rng(51)
            for _ in range(2):d.step_epoch(X,K,y,w,p,o,rng,head,loss)
            saved=d.state_arrays(p,o);meta=dict(optimizer_steps=o.step_count,rng=copy.deepcopy(rng.bit_generator.state))
            q,oq,rq=d.restore(saved,meta)
            for _ in range(3):
                a=d.step_epoch(X,K,y,w,p,o,rng,head,loss);b=d.step_epoch(X,K,y,w,q,oq,rq,head,loss)
                self.assertEqual(a,b)
            for k in d.PARAMS:
                np.testing.assert_array_equal(p[k],q[k]);np.testing.assert_array_equal(o.m[k],oq.m[k]);np.testing.assert_array_equal(o.v[k],oq.v[k])
            self.assertEqual(o.step_count,oq.step_count);self.assertEqual(rng.bit_generator.state,rq.bit_generator.state)
    def test_last_partial_minibatch_retained(self):
        X=np.zeros((513,24));K=np.full(513,2);y=np.full(513,128);p=d.model.initialize(1);o=d.model.Adam();r=np.random.default_rng(1)
        d.step_epoch(X,K,y,np.ones(513),p,o,r,'pmf',d.loss_log.loss_and_grad);self.assertEqual(o.step_count,2)
    def test_state_pointer_survives_interruption_before_pointer(self):
        p=d.model.initialize(7);o=d.model.Adam();rng=np.random.default_rng(7)
        for k in p:o.m[k]=np.zeros_like(p[k]);o.v[k]=np.zeros_like(p[k])
        original=d.save_state(self.root,p,o,rng,dict(epochs=60,curves=[],config={}))
        atomic=d.data.atomic_json
        def interrupt(path,body):
            if Path(path)==self.root/'checkpoint.json':raise RuntimeError('constructed power loss')
            atomic(path,body)
        with patch.object(d.data,'atomic_json',side_effect=interrupt):
            with self.assertRaises(RuntimeError):d.save_state(self.root,p,o,rng,dict(epochs=61,curves=[],config={}))
        self.assertEqual(d.data.read_json(self.root/'checkpoint.json'),original)
        self.assertEqual(d.data.sha(self.root/original['state_file']),original['state_sha256'])
        resumed=d.save_state(self.root,p,o,rng,dict(epochs=61,curves=[],config={}))
        self.assertEqual(d.data.read_json(self.root/'checkpoint.json'),resumed)
        self.assertTrue((self.root/'states/epoch-060.npz').exists())
    def test_interruption_after_pointer_and_milestone_retention(self):
        p=d.model.initialize(7);o=d.model.Adam();rng=np.random.default_rng(7)
        for k in p:o.m[k]=np.zeros_like(p[k]);o.v[k]=np.zeros_like(p[k])
        for e in (59,60,61,62,63):d.save_state(self.root,p,o,rng,dict(epochs=e,curves=[],config={}))
        ck=d.data.read_json(self.root/'checkpoint.json');q,oq,rq=d.restore(d.run.read_npz(self.root/ck['state_file']),ck)
        self.assertEqual(ck['epochs'],63);self.assertTrue((self.root/'states/epoch-060.npz').exists());self.assertTrue((self.root/'states/epoch-062.npz').exists());self.assertFalse((self.root/'states/epoch-061.npz').exists())
        for k in p:np.testing.assert_array_equal(q[k],p[k])
    def models(self):
        return {f'{a}/{s}/{e}':dict(forecasts=10,eligible=10,scored=8,exact_score_cohort=8,mean_log_loss=2.) for a in d.ARMS for s in d.SEEDS for e in d.DURATIONS}
    def test_selection_uses_three_seed_mean_and_shortest_tolerance(self):
        m=self.models()
        for a in d.ARMS:
            for s in d.SEEDS:m[f'{a}/{s}/120']['mean_log_loss']=2.-5e-13
            m[f'{a}/{d.SEEDS[0]}/60']['mean_log_loss']=.1
            m[f'{a}/{d.SEEDS[1]}/60']['mean_log_loss']=3.
            m[f'{a}/{d.SEEDS[2]}/60']['mean_log_loss']=3.
        self.assertEqual(set(d.choose_durations(m)['choices'].values()),{30})
        for a in d.ARMS:
            for s in d.SEEDS:m[f'{a}/{s}/240']['mean_log_loss']=1.8
        self.assertEqual(set(d.choose_durations(m)['choices'].values()),{240})
    def test_incomplete_duration_excluded_and_no_candidate_aborts(self):
        m=self.models();m[f'DIRECT_LOG/{d.SEEDS[0]}/60']['scored']=7
        m[f'DIRECT_LOG/{d.SEEDS[0]}/60']['mean_log_loss']=0.
        self.assertEqual(d.choose_durations(m)['choices']['DIRECT_LOG'],30)
        for e in d.DURATIONS:m[f'DIRECT_LOG/{d.SEEDS[0]}/{e}']['scored']=7
        with self.assertRaises(ValueError):d.choose_durations(m)
    def seal_fixture(self):
        race=dict(season=2024,round=1,date='2024-03-02',path='2024-01',session='R');rid=d.data.require_race(race)
        p=self.root/'payload';p.write_text('constructed prediction or failure');h=d.data.sha(p)
        mp=self.root/'model';mp.write_text('model');mh=d.data.sha(mp)
        entries=[dict(arm=a,seed=s,epoch=e,race_id=d.data.race_id(race),features_sha256='FEATURE',forecast_path=str(p),sha256=h,model_path=str(mp),model_sha256=mh,fit_seal_path=str(mp),fit_seal_sha256=mh) for a in d.ARMS for s in d.SEEDS for e in d.DURATIONS]
        return race,rid,dict(year=2024,races={rid:entries})
    def test_all72_seal_and_tamper_guards(self):
        race,rid,body=self.seal_fixture();d.validate_year_seal(body,2024,[race],{rid:'FEATURE'})
        bad=copy.deepcopy(body);bad['races'][rid].pop()
        with self.assertRaises(ValueError):d.validate_year_seal(bad,2024,[race],{rid:'FEATURE'})
        bad=copy.deepcopy(body);bad['races'][rid][-1]=bad['races'][rid][0]
        with self.assertRaises(ValueError):d.validate_year_seal(bad,2024,[race],{rid:'FEATURE'})
        with self.assertRaises(ValueError):d.validate_year_seal(body,2024,[race],{rid:'WRONG'})
        Path(body['races'][rid][0]['model_path']).write_text('tampered')
        with self.assertRaises(ValueError):d.validate_year_seal(body,2024,[race],{rid:'FEATURE'})
    def test_failure_payload_checked_and_conflict_rejected(self):
        race,rid,body=self.seal_fixture();r=body['races'][rid][0];r['failure_path']=r.pop('forecast_path');d.validate_year_seal(body,2024,[race],{rid:'FEATURE'})
        r['forecast_path']=r['failure_path']
        with self.assertRaises(ValueError):d.validate_year_seal(body,2024,[race],{rid:'FEATURE'})
    def test_incomplete_year_denies_label_reader(self):
        race,rid,body=self.seal_fixture();body['races'][rid].pop();body['freeze_sha256']='FREEZE';seal=self.root/'seal.json';d.data.atomic_json(seal,body)
        original=d.data.read_json
        def read(path):
            if str(path).endswith('features-seal.json'):return {'features_sha256':'FEATURE'}
            return original(path)
        with patch.object(d,'gate'),patch.object(d.data,'sha',return_value='FREEZE'),patch.object(d.run,'fold_spec',return_value={'validation':[race]}),patch.object(d.data,'read_json',side_effect=read),patch.object(d.run,'read_npz',side_effect=AssertionError('labels must stay closed')) as reader:
            with self.assertRaises(ValueError):d.cached_labels(self.root,self.root,2024,race,seal)
            reader.assert_not_called()
    def test_2025_requires_published_choice_before_any_label_access(self):
        race=dict(season=2025,round=1,date='2025-03-16',path='2025-01',session='R')
        with patch.object(d,'gate'),patch.object(d,'verify_publication',side_effect=ValueError('not committed')),patch.object(d,'validate_cached_read_seal') as check,patch.object(d.run,'read_npz') as read:
            with self.assertRaises(ValueError):d.cached_labels(self.root,self.root,2025,race,self.root/'seal')
            check.assert_not_called();read.assert_not_called()
    def test_publication_git_proof_and_later_report_commit(self):
        repo=self.root/'repo';repo.mkdir();code=repo/'research/training-duration';code.mkdir(parents=True)
        out=self.root/'out';out.mkdir();choices={a:30 for a in d.ARMS};d.data.atomic_json(out/'choices.json',{'choices':choices})
        body=dict(choices_sha256=d.data.sha(out/'choices.json'),choices=choices)
        d.data.atomic_json(out/'CHOICE_COMMITMENT.json',body);d.data.atomic_json(code/'CHOICE_COMMITMENT.json',body)
        def git(*args):return subprocess.run(['git','-C',str(repo),*args],capture_output=True,text=True,check=True).stdout.strip()
        git('init','-q');git('add','research/training-duration/CHOICE_COMMITMENT.json');git('-c','user.name=Constructed test','-c','user.email=fixture@example.invalid','commit','-qm','constructed choice')
        commit=git('rev-parse','HEAD');branch='research/training-duration-2026-12-04';git('update-ref','refs/remotes/origin/'+branch,commit)
        proof=dict(choices_sha256=body['choices_sha256'],commitment_sha256=d.data.sha(out/'CHOICE_COMMITMENT.json'),commit_sha=commit,branch=branch,path='research/training-duration/CHOICE_COMMITMENT.json',branch_head_sha=commit)
        d.data.atomic_json(out/'PUBLICATION_PROOF.json',proof)
        with patch.object(d,'ROOT',code),patch.object(d,'verify_selection',return_value={'choices':choices}):
            d.verify_publication(out)
            (repo/'report.md').write_text('Later report only');git('add','report.md');git('-c','user.name=Constructed test','-c','user.email=fixture@example.invalid','commit','-qm','constructed later report');head=git('rev-parse','HEAD');git('update-ref','refs/remotes/origin/'+branch,head)
            d.verify_publication(out)
            proof['commit_sha']='0'*40;d.data.atomic_json(out/'PUBLICATION_PROOF.json',proof)
            with self.assertRaises(subprocess.CalledProcessError):d.verify_publication(out)
    def test_2025_training_blocked_before_choices(self):
        with patch.object(d,'gate'),patch.object(d,'verify_publication',side_effect=ValueError('unpublished')),patch.object(d,'_continue') as fit:
            with self.assertRaises(ValueError):d.train_year(self.root,self.root,self.root,2025)
            fit.assert_not_called()
    def test_internal_continue_blocks_outer_training_before_publication(self):
        with patch.object(d,'gate',return_value={}),patch.object(d,'verify_publication',side_effect=ValueError('unpublished')),patch.object(d.run,'read_npz') as read:
            with self.assertRaises(ValueError):d._continue(self.root,self.root,self.root,2025,'DIRECT_LOG',d.SEEDS[0])
            read.assert_not_called()
    def test_orphan_forecast_rejected_before_inference(self):
        output=self.root/'output';cache=self.root/'cache';race=dict(season=2024,round=1,date='2024-03-02',path='2024-01',session='R')
        rid=d.data.require_race(race);folder=output/'2024/DIRECT_LOG'/str(d.SEEDS[0])/'60';folder.mkdir(parents=True)
        d.data.atomic_json(output/'FREEZE.json',{});h=d.data.sha(output/'FREEZE.json');(folder/'model.npz').write_text('constructed model')
        d.data.atomic_json(folder/'fit-seal.json',dict(model_sha256=d.data.sha(folder/'model.npz'),config={'freeze_sha256':h}))
        d.data.atomic_json(cache/rid/'features-seal.json',{'features_sha256':'FEATURE'});(folder/'forecasts').mkdir();(folder/'forecasts'/f'{rid}.npz').write_text('orphan forecast')
        with patch.object(d,'gate',return_value={}),patch.object(d.run,'read_npz') as read:
            with self.assertRaisesRegex(ValueError,'Orphan'):d.forecast_entry(output,cache,self.root,2024,'DIRECT_LOG',d.SEEDS[0],60,race)
            read.assert_not_called()
    def test_watchdog_after_full_training_score_prevents_snapshot_seal(self):
        dest=self.root/'60';p=d.model.initialize(1);z=dict(mean=np.zeros(24),scale=np.ones(24))
        def expired():raise TimeoutError('constructed budget expired during full scores')
        with patch.object(d,'train_scores',return_value={}) as score:
            with self.assertRaises(TimeoutError):d.export_snapshot(dest,z,p,'pmf','DIRECT_LOG',{},60,2,lambda:1201.,expired)
            score.assert_called_once()
        self.assertFalse((dest/'model.npz').exists());self.assertFalse((dest/'fit-seal.json').exists())
    def test_changed_original_dependency_runtime_rejected(self):
        with patch.object(d.run,'gate',return_value={'dependencies':{'changed':True}}):
            with self.assertRaisesRegex(ValueError,'runtime differs'):d.old_bindings(self.root,self.root)
    def test_corrupt_key_padding_floor_block_before_targets(self):
        race,rid,body=self.seal_fixture();cache=self.root/'cache';output=self.root/'output'
        d.data.atomic_json(output/'FREEZE.json',{});body['freeze_sha256']=d.data.sha(output/'FREEZE.json')
        d.data.atomic_json(cache/rid/'features-seal.json',{'features_sha256':'FEATURE'})
        x=dict(key=np.array([['2024-R1-R','1','10']]),observation_ref=np.array(['OBS']),K=np.array([2]),L=np.array([10]),N=np.array([12]))
        p=np.zeros((1,129));p[0,0]=.3;p[0,1]=.2;p[0,128]=.5
        original=d.run.read_npz;target_reads=[]
        def reader(path):
            if Path(path).name=='labels.npz':target_reads.append(path);raise AssertionError('Targets must remain closed')
            return original(path)
        for corrupt in ('key','padding','floor'):
            fp=self.root/(corrupt+'.npz');values={k:v.copy() for k,v in x.items()};pp=p.copy()
            if corrupt=='key':values['key'][0,1]='2'
            elif corrupt=='padding':pp[0,2]=.1;pp[0,128]-=.1
            else:pp[0,128]+=.3;pp[0,0]=0.
            d.data._save_npz(fp,**values,p=pp,features_sha256=np.asarray('FEATURE'),model_sha256=np.asarray(body['races'][rid][0]['model_sha256']))
            for entry in body['races'][rid]:entry['forecast_path']=str(fp);entry['sha256']=d.data.sha(fp)
            seal=output/(corrupt+'-seal.json');d.data.atomic_json(seal,body)
            with patch.object(d,'gate'),patch.object(d.run,'fold_spec',return_value={'validation':[race]}),patch.object(d.data,'load_features',return_value=x),patch.object(d.run,'read_npz',side_effect=reader):
                with self.assertRaises(ValueError):d.cached_labels(output,cache,2024,race,seal)
        self.assertEqual(target_reads,[])
    def test_fixed_training_scores_do_not_change_parameters(self):
        X,K,y=self.fixture();p=d.model.initialize(1);saved={k:v.copy() for k,v in p.items()};z=dict(X=X,K=K,y=y,event_weights=np.ones(len(y)))
        scores=d.train_scores(z,p,'pmf','DIRECT_LOG')
        for k in p:np.testing.assert_array_equal(p[k],saved[k])
        self.assertAlmostEqual(scores['training_objective'],scores['full_log_loss']);self.assertEqual(scores['rows'],17)
        self.assertAlmostEqual(scores['total_training_objective'],scores['training_objective']+scores['l2'])
    def test_immutable_outputs_not_overwritten(self):
        p=self.root/'saved.json';d.immutable(p,{'value':1});h=d.data.sha(p)
        with self.assertRaises(ValueError):d.immutable(p,{'value':2})
        self.assertEqual(h,d.data.sha(p))

if __name__=='__main__':unittest.main()
