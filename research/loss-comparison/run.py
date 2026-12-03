"""Sealed shared training/inference runner. Validation outcomes are read separately."""
from __future__ import annotations
import argparse, datetime as dt, hashlib, json, os, platform, signal, sys, time
from pathlib import Path
import numpy as np
import scipy, sklearn
import data, model, loss_log, loss_brier, loss_distance, loss_blend
ARMS=('DIRECT_LOG','BRIER','DISTANCE','BLEND','CONDITIONAL_LOG','EVENT_WEIGHT_LOG')
SEEDS=(5702026,5702027,5702028)
ROOT=Path(__file__).resolve().parent
OUTPUT=ROOT.parents[2]/'loss-comparison-run'
LOSSES={'DIRECT_LOG':loss_log,'BRIER':loss_brier,'DISTANCE':loss_distance,'BLEND':loss_blend,'CONDITIONAL_LOG':loss_log,'EVENT_WEIGHT_LOG':loss_log}
SOURCE_NAMES=('data.py','model.py','loss_log.py','loss_brier.py','loss_distance.py','loss_blend.py','run.py','metrics.py','REGISTRATION.md','../../pipeline/comparison.py')

def source_hashes():return {n:data.sha(ROOT/n) for n in SOURCE_NAMES}
def now():return dt.datetime.now(dt.timezone.utc).isoformat()
def read_npz(p):
    with np.load(p,allow_pickle=False) as f:return {k:f[k].copy() for k in f.files}
def gate(output,cache=None):
    output=Path(output);f=data.read_json(output/'FREEZE.json')
    if f['source_hashes']!=source_hashes():raise ValueError('Source changed after freeze')
    rev=ROOT/'reviews/PREFIT_REVIEW.json'
    if data.sha(rev)!=f['prefit_review_sha256'] or data.read_json(rev).get('outcome')!='PASS':raise ValueError('Passing prefit review missing/changed')
    if cache is not None:
        data.require_complete_features(cache)
        for name,key in (("partition.json","partition_sha256"),("feature-build-complete.json","feature_build_sha256")):
            if data.sha(Path(cache)/name)!=f[key]:raise ValueError("Frozen feature population changed")
    return f

def freeze(output,cache):
    output=Path(output);output.mkdir(parents=True,exist_ok=True)
    rev=ROOT/'reviews/PREFIT_REVIEW.json';r=data.read_json(rev)
    if r.get('outcome')!='PASS' or r.get('source_hashes')!=source_hashes():raise ValueError('Current full source needs independent PASS')
    identity=data.read_json(Path(cache)/'partition.json');complete=data.require_complete_features(cache)
    if complete['partition_sha256']!=data.sha(Path(cache)/'partition.json'):raise ValueError('Incomplete features')
    body=dict(created_at=now(),source_hashes=source_hashes(),prefit_review_sha256=data.sha(rev),partition_sha256=data.sha(Path(cache)/'partition.json'),feature_build_sha256=data.sha(Path(cache)/'feature-build-complete.json'),arms=list(ARMS),seeds=list(SEEDS),years=list(data.YEARS),fits=108,dependencies=dict(python=platform.python_version(),numpy=np.__version__,scipy=scipy.__version__,sklearn=sklearn.__version__),head='24-32tanh-129',training=dict(epochs=30,batch=512,lr=.001,l2=.0001),max_K=identity['totals']['max_K'])
    if (output/'FREEZE.json').exists():
        prior=data.read_json(output/'FREEZE.json')
        if any(prior[k]!=v for k,v in body.items() if k!='created_at'):raise ValueError('Changed frozen experiment')
        return prior
    data.atomic_json(output/'FREEZE.json',body);return body

def fold_spec(cache,year):
    if year not in data.YEARS:raise ValueError('Unregistered year')
    partition=data.read_json(Path(cache)/'partition.json')['partition']
    val=[r for r in partition if r['season']==year];cutoff=min(r['date'] for r in val)
    train=[r for r in partition if r['date']<cutoff]
    if not train or any(r['date']>=cutoff for r in train):raise ValueError('Nonchronological fold')
    return dict(year=year,cutoff=cutoff,training=train,validation=val)

def prepare(output,cache,year):
    output=Path(output);cache=Path(cache);f=gate(output,cache);spec=fold_spec(cache,year);folder=output/str(year);folder.mkdir(exist_ok=True)
    meta=folder/'training-seal.json';path=folder/'training.npz'
    if meta.exists():
        m=data.read_json(meta)
        if m['spec']!=spec or data.sha(path)!=m['training_sha256'] or m['freeze_sha256']!=data.sha(output/'FREEZE.json'):raise ValueError('Prepared training changed')
        return m
    fs=[];ls=[];bindings=[]
    for race in spec['training']:
        x=data.load_features(cache,[race]);y=data.load_labels(cache,race,purpose='TRAIN',fold=year,cutoff=spec['cutoff'])
        use=y['exact']
        if np.any((y['j'][use]>=0)&(y['event_ref'][use]=='')):raise ValueError('Known training event lacks identity')
        fs.append({k:v[use] for k,v in x.items()});ls.append({k:v[use] for k,v in y.items()})
        bindings.append(dict(race=data.require_race(race),features_sha256=data.sha(cache/data.require_race(race)/'features.npz'),labels_sha256=data.sha(cache/data.require_race(race)/'labels.npz'),eligible=len(use),exact=int(use.sum()),unknown=int((y['j']==-2).sum()),bounded=int((y['j']==-3).sum())))
    x=np.concatenate([r['x'] for r in fs]).astype(np.float64);K=np.concatenate([r['K'] for r in fs]);j=np.concatenate([r['j'] for r in ls]);y=np.where(j==-1,128,j)
    groups=np.concatenate([r['group'] for r in ls]);key=np.concatenate([r['key'] for r in fs]);_,inv,counts=np.unique(groups,return_inverse=True,return_counts=True)
    weights=len(groups)/(len(counts)*counts[inv])
    mean=x.mean(axis=0);scale=x.std(axis=0);scale=np.where(scale==0,1.,scale)
    if np.any(~np.isfinite(x)) or not np.isclose(weights.mean(),1):raise ValueError('Invalid training representation/weights')
    data._save_npz(path,X=(x-mean)/scale,K=K,y=y,mean=mean,scale=scale,event_weights=weights,key=key,groups=groups)
    m=dict(spec=spec,freeze_sha256=data.sha(output/'FREEZE.json'),training_sha256=data.sha(path),rows=len(x),groups=len(counts),source_bindings=bindings,scaler='resolved-training-only',created_at=now())
    data.atomic_json(meta,m);return m

def _fit(output,cache,year,arm,seed):
    if arm not in ARMS or seed not in SEEDS:raise ValueError('Unregistered fit')
    output=Path(output);cache=Path(cache);gate(output,cache);folder=output/str(year)/arm/str(seed);folder.mkdir(parents=True,exist_ok=True)
    trainmeta=data.read_json(output/str(year)/'training-seal.json');training=output/str(year)/'training.npz'
    config=dict(arm=arm,seed=seed,year=year,training_seal_sha256=data.sha(output/str(year)/'training-seal.json'),freeze_sha256=data.sha(output/'FREEZE.json'))
    if (folder/'fit-seal.json').exists():
        old=data.read_json(folder/'fit-seal.json')
        if old['config']!=config or data.sha(folder/'model.npz')!=old['model_sha256']:raise ValueError('Completed fit changed')
        print(f'{year} {arm} {seed}: verified completed fit',flush=True);return
    if (folder/'failure.json').exists():
        if data.read_json(folder/'failure.json')['config']!=config:raise ValueError('Changed fit failure identity')
        print(f'{year} {arm} {seed}: registered failure retained',flush=True);return
    if data.sha(training)!=trainmeta['training_sha256']:raise ValueError('Training payload changed')
    data.append_ledger(cache,dict(operation='READ_PREPARED_TRAINING',purpose='TRAIN',fold=year,arm=arm,seed=seed,training_sha256=trainmeta['training_sha256'],training_seal_sha256=config['training_seal_sha256'],cutoff=trainmeta['spec']['cutoff']))
    z=read_npz(training);X,K,y=z['X'],z['K'],z['y'];w=z['event_weights'] if arm=='EVENT_WEIGHT_LOG' else np.ones(len(y));head='conditional' if arm=='CONDITIONAL_LOG' else 'pmf'
    params=model.initialize(seed);optimizer=model.Adam();rng=np.random.default_rng(seed);start_epoch=0;curves=[];previous_elapsed=0.
    if (folder/'checkpoint.json').exists():
        ck=data.read_json(folder/'checkpoint.json')
        if ck['config']!=config or data.sha(folder/'checkpoint.npz')!=ck['state_sha256']:raise ValueError('Checkpoint identity changed')
        state=read_npz(folder/'checkpoint.npz');params={k:state['p__'+k] for k in params};optimizer.m={k:state['m__'+k] for k in params};optimizer.v={k:state['v__'+k] for k in params};optimizer.step_count=ck['optimizer_steps'];rng.bit_generator.state=ck['rng'];start_epoch=ck['epochs'];curves=ck['curves'];previous_elapsed=ck['elapsed_seconds']
    started=time.monotonic();loss_fn=LOSSES[arm].loss_and_grad
    try:
        for epoch in range(start_epoch,30):
            order=rng.permutation(len(y));total=0.;lastgrad=0.;largest=0.
            for begin in range(0,len(order),512):
                if previous_elapsed+time.monotonic()-started>600:raise TimeoutError('Registered600-second fit watchdog')
                idx=order[begin:begin+512];p,ctx=model.forward(X[idx],K[idx],params,head,return_cache=True);loss,g=loss_fn(p,y[idx],K[idx])
                if loss.shape!=(len(idx),) or g.shape!=p.shape or not np.isfinite(loss).all() or not np.isfinite(g).all():raise ValueError('Invalid/nonfinite loss or gradient')
                total+=float(np.sum(w[idx]*loss));g*=w[idx,None]/len(idx)
                grads=model.backward(g,ctx,params,l2=1e-4);lastgrad=float(np.sqrt(sum(np.sum(v*v) for v in grads.values())));largest=max(largest,lastgrad);optimizer.step(params,grads)
                if any(not np.isfinite(v).all() for v in params.values()):raise ValueError('Nonfinite parameter')
            curves.append(dict(epoch=epoch+1,mean_data_loss=total/len(y),l2=model.regularization_loss(params),last_gradient_norm=lastgrad,max_gradient_norm=largest,elapsed_seconds=previous_elapsed+time.monotonic()-started))
            # Every completed epoch is an exact optimizer/RNG continuation point.
            state={**{'p__'+k:v for k,v in params.items()},**{'m__'+k:v for k,v in optimizer.m.items()},**{'v__'+k:v for k,v in optimizer.v.items()}}
            data._save_npz(folder/'checkpoint.npz',**state)
            data.atomic_json(folder/'checkpoint.json',dict(config=config,epochs=epoch+1,optimizer_steps=optimizer.step_count,rng=rng.bit_generator.state,curves=curves,elapsed_seconds=previous_elapsed+time.monotonic()-started,state_sha256=data.sha(folder/'checkpoint.npz')))
        if previous_elapsed+time.monotonic()-started>600:raise TimeoutError('Registered600-second fit watchdog')
        data._save_npz(folder/'model.npz',**params,mean=z['mean'],scale=z['scale'])
        data.atomic_json(folder/'fit-seal.json',dict(config=config,model_sha256=data.sha(folder/'model.npz'),head=head,rows=len(y),epochs=30,optimizer_steps=optimizer.step_count,curves=curves,elapsed_seconds=previous_elapsed+time.monotonic()-started,created_at=now(),weighting='event-group-mean1' if arm=='EVENT_WEIGHT_LOG' else 'checkpoint'))
        print(f'{year} {arm} {seed}: fit sealed, {len(y)} rows, {previous_elapsed+time.monotonic()-started:.1f}s',flush=True)
    except (ValueError,FloatingPointError,TimeoutError) as ex:
        data.atomic_json(folder/'failure.json',dict(config=config,reason=str(ex),failure_type=type(ex).__name__,epochs_completed=len(curves),curves=curves,created_at=now()))
        print(f'{year} {arm} {seed}: FAILED {ex}',flush=True)

def predict_race(output,cache,year,arm,seed,race):
    output=Path(output);cache=Path(cache);gate(output,cache);folder=output/str(year)/arm/str(seed);rid=data.require_race(race);dest=folder/'forecasts'/f'{rid}.npz';meta=dest.with_suffix('.json');dest.parent.mkdir(exist_ok=True)
    features=data.read_json(cache/rid/'features-seal.json');binding=dict(race_id=data.race_id(race),arm=arm,seed=seed,features_sha256=features['features_sha256'],freeze_sha256=data.sha(output/'FREEZE.json'))
    if (folder/'fit-seal.json').exists():
        fit_check=data.read_json(folder/'fit-seal.json')
        if data.sha(folder/'model.npz')!=fit_check['model_sha256']:raise ValueError('Fitted model changed')
        binding['model_sha256']=fit_check['model_sha256']
        binding['fit_seal_sha256']=data.sha(folder/'fit-seal.json')
    elif (folder/'failure.json').exists():binding['fit_failure_sha256']=data.sha(folder/'failure.json')
    failed=dest.parent/f'{rid}-failure.json'
    if failed.exists():
        if meta.exists():raise ValueError('Conflicting completed forecast and failure')
        old=data.read_json(failed)
        if old.get('binding')!=binding:raise ValueError('Changed inference failure identity')
        return dict(arm=arm,seed=seed,failure_path=str(failed.resolve()),sha256=data.sha(failed),status='FAILED',reason=old['reason'])
    if meta.exists():
        old=data.read_json(meta)
        if old['binding']!=binding or data.sha(dest)!=old['sha256']:raise ValueError('Completed forecast changed')
        return dict(arm=arm,seed=seed,forecast_path=str(dest.resolve()),sha256=old['sha256'])
    if (folder/'failure.json').exists():
        path=folder/'forecasts'/f'{rid}-failure.json'
        if not path.exists():data.atomic_json(path,dict(binding=binding,fit_failure_sha256=data.sha(folder/'failure.json'),reason=data.read_json(folder/'failure.json')['reason']))
        return dict(arm=arm,seed=seed,failure_path=str(path.resolve()),sha256=data.sha(path),status='FAILED',reason=data.read_json(path)['reason'])
    fit=data.read_json(folder/'fit-seal.json')
    if data.sha(folder/'model.npz')!=fit['model_sha256']:raise ValueError('Fitted model changed')
    z=read_npz(folder/'model.npz');params={k:z[k] for k in ('W1','b1','W2','b2')};x=data.load_features(cache,[race]);X=(x['x'].astype(float)-z['mean'])/z['scale'];started=time.monotonic();parts=[]
    for begin in range(0,len(X),2048):
        if time.monotonic()-started>120:raise TimeoutError('Registered120-second inference watchdog')
        parts.append(model.forward(X[begin:begin+2048],x['K'][begin:begin+2048],params,fit['head']))
    if time.monotonic()-started>120:raise TimeoutError('Registered120-second inference watchdog')
    p=np.concatenate(parts) if parts else np.empty((0,129))
    if not np.allclose(p.sum(axis=1),1,atol=1e-12,rtol=0) or not np.isfinite(p).all():raise FloatingPointError('Invalid forecast distribution')
    data._save_npz(dest,p=p,K=x['K'],L=x['L'],N=x['N'],key=x['key'],observation_ref=x['observation_ref'],features_sha256=np.asarray(features['features_sha256']),model_sha256=np.asarray(fit['model_sha256']))
    data.atomic_json(meta,dict(binding=binding,model_sha256=fit['model_sha256'],sha256=data.sha(dest),rows=len(p),created_at=now()))
    return dict(arm=arm,seed=seed,forecast_path=str(dest.resolve()),sha256=data.sha(dest))

def run_arm(output,cache,year,arm):
    gate(output,cache);spec=fold_spec(cache,year)
    for seed in SEEDS:
        _fit(output,cache,year,arm,seed)
        for race in spec['validation']:
            try:predict_race(output,cache,year,arm,seed,race)
            except (FloatingPointError,TimeoutError) as ex:
                rid=data.require_race(race);folder=Path(output)/str(year)/arm/str(seed)/'forecasts';folder.mkdir(exist_ok=True)
                path=folder/f'{rid}-failure.json'
                binding=dict(race_id=data.race_id(race),arm=arm,seed=seed,features_sha256=data.read_json(Path(cache)/rid/'features-seal.json')['features_sha256'],freeze_sha256=data.sha(Path(output)/'FREEZE.json'))
                fitpath=folder.parent/'fit-seal.json'
                if fitpath.exists():binding.update(model_sha256=data.read_json(fitpath)['model_sha256'],fit_seal_sha256=data.sha(fitpath))
                if not path.exists():data.atomic_json(path,dict(binding=binding,reason=str(ex),failure_type=type(ex).__name__,created_at=now()))
                print(f'{year} {arm} {seed} {rid}: inference FAILED {ex}',flush=True)
    data.atomic_json(Path(output)/str(year)/arm/'complete.json',dict(year=year,arm=arm,completed_at=now(),seeds=list(SEEDS)))

def seal_race(output,cache,year,race):
    output=Path(output);cache=Path(cache);gate(output,cache);rid=data.require_race(race);entries=[]
    for arm in ARMS:
        for seed in SEEDS:
            folder=output/str(year)/arm/str(seed);path=folder/'forecasts'/f'{rid}.npz';failed=folder/'forecasts'/f'{rid}-failure.json';meta=path.with_suffix('.json')
            if meta.exists() and failed.exists():raise ValueError('Conflicting forecast and failure seals')
            binding=dict(race_id=data.race_id(race),arm=arm,seed=seed,features_sha256=data.read_json(cache/rid/'features-seal.json')['features_sha256'],freeze_sha256=data.sha(output/'FREEZE.json'))
            fitpath=folder/'fit-seal.json'
            if fitpath.exists():
                fit=data.read_json(fitpath)
                if data.sha(folder/'model.npz')!=fit['model_sha256']:raise ValueError('Changed fit before race seal')
                binding.update(model_sha256=fit['model_sha256'],fit_seal_sha256=data.sha(fitpath))
            elif (folder/'failure.json').exists():binding['fit_failure_sha256']=data.sha(folder/'failure.json')
            if meta.exists():
                m=data.read_json(meta)
                if m['binding']!=binding or data.sha(path)!=m['sha256']:raise ValueError('Changed completed forecast before race seal')
                entries.append(dict(arm=arm,seed=seed,forecast_path=str(path.resolve()),sha256=m['sha256']))
            elif failed.exists():
                m=data.read_json(failed)
                if m.get('binding')!=binding:raise ValueError('Changed failure before race seal')
                entries.append(dict(arm=arm,seed=seed,failure_path=str(failed.resolve()),sha256=data.sha(failed),status='FAILED',reason=m['reason']))
            else:raise ValueError(f'Missing completed forecast/failure {year}/{arm}/{seed}/{rid}')
    path=output/str(year)/'race-seals'/f'{rid}.json';body=dict(race_id=data.race_id(race),features_sha256=data.read_json(cache/rid/'features-seal.json')['features_sha256'],entries=entries)
    if path.exists() and data.read_json(path)!=body:raise ValueError('Changed all-arm seal')
    if not path.exists():data.atomic_json(path,body)
    return path

def main():
    ap=argparse.ArgumentParser();ap.add_argument('command',choices=['freeze','prepare','arm','score']);ap.add_argument('--output',type=Path,default=OUTPUT);ap.add_argument('--cache',type=Path,default=data.DEFAULT_CACHE);ap.add_argument('--year',type=int);ap.add_argument('--arm',choices=ARMS)
    a=ap.parse_args()
    if a.command=='freeze':print(json.dumps(freeze(a.output,a.cache)));return
    if a.command=='prepare':print(json.dumps(prepare(a.output,a.cache,a.year)));return
    if a.command=='arm':run_arm(a.output,a.cache,a.year,a.arm);return
    if a.command=='score':
        import metrics
        metrics.score_fold(a.output,a.cache,a.year)
if __name__=='__main__':main()
