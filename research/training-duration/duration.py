"""Exact-state duration continuation; no threshold search or original-artifact writes."""
from __future__ import annotations
import argparse
from collections import defaultdict
import json,subprocess,sys,time
from pathlib import Path
import numpy as np
ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT.parent/'loss-comparison'))
import data,model,run,metrics,loss_log
ARMS=run.ARMS
SEEDS=run.SEEDS
YEARS=(2024,2025)
DURATIONS=(30,60,120,240)
OLD=ROOT.parents[2]/'loss-comparison-run'
OUTPUT=ROOT.parents[2]/'training-duration-run'
SOURCE_NAMES=('duration.py','tests_duration.py','REGISTRATION.md')
PARAMS=('W1','b1','W2','b2')

def sources():return {n:data.sha(ROOT/n) for n in SOURCE_NAMES}
def dependencies():return dict(python=run.platform.python_version(),numpy=np.__version__,scipy=run.scipy.__version__,sklearn=run.sklearn.__version__)
def immutable(path,body):
    path=Path(path)
    if path.exists():
        if data.read_json(path)!=body:raise ValueError('Completed artifact changed: '+str(path))
    else:data.atomic_json(path,body)
    return body

def _identity(year,arm,seed):
    if year not in YEARS or arm not in ARMS or seed not in SEEDS:raise ValueError('Unregistered continuation')
    return f'{year}/{arm}/{seed}'

def restore(state,meta):
    params={k:state['p__'+k].copy() for k in PARAMS}
    opt=model.Adam();opt.m={k:state['m__'+k].copy() for k in PARAMS};opt.v={k:state['v__'+k].copy() for k in PARAMS};opt.step_count=int(meta['optimizer_steps'])
    rng=np.random.default_rng();rng.bit_generator.state=meta['rng']
    if any(not np.isfinite(x).all() for x in list(params.values())+list(opt.m.values())+list(opt.v.values())):raise ValueError('Nonfinite continuation state')
    return params,opt,rng

def state_arrays(params,opt):
    return {**{'p__'+k:v for k,v in params.items()},**{'m__'+k:v for k,v in opt.m.items()},**{'v__'+k:v for k,v in opt.v.items()}}

def save_state(folder,params,opt,rng,record):
    """Versioned tensors first, atomic pointer last; preserve previous and milestones."""
    folder=Path(folder);epoch=record['epochs'];states=folder/'states';states.mkdir(exist_ok=True)
    relative=f'states/epoch-{epoch:03d}.npz';dest=folder/relative
    data._save_npz(dest,**state_arrays(params,opt))
    body=dict(record,state_file=relative,state_sha256=data.sha(dest),optimizer_steps=opt.step_count,rng=rng.bit_generator.state)
    data.atomic_json(dest.with_suffix('.json'),body)
    data.atomic_json(folder/'checkpoint.json',body)
    # Cleanup only after the durable pointer, retaining the current/previous pair.
    for p in states.glob('epoch-*.npz'):
        e=int(p.stem.split('-')[1])
        if e<epoch-1 and e not in DURATIONS:
            p.unlink();p.with_suffix('.json').unlink(missing_ok=True)
    return body


def step_epoch(X,K,y,w,params,opt,rng,head,loss_fn,check=lambda:None):
    order=rng.permutation(len(y));total=0.;largest=0.;last=0.
    for begin in range(0,len(order),512):
        check();idx=order[begin:begin+512]
        p,ctx=model.forward(X[idx],K[idx],params,head,return_cache=True);loss,g=loss_fn(p,y[idx],K[idx])
        if loss.shape!=(len(idx),) or g.shape!=p.shape or not np.isfinite(loss).all() or not np.isfinite(g).all():raise FloatingPointError('Invalid loss/gradient')
        total+=float(np.sum(w[idx]*loss));g*=w[idx,None]/len(idx)
        grads=model.backward(g,ctx,params,l2=1e-4);last=float(np.sqrt(sum(np.sum(v*v) for v in grads.values())));largest=max(largest,last);opt.step(params,grads)
        if any(not np.isfinite(v).all() for v in params.values()):raise FloatingPointError('Nonfinite parameters')
    return dict(mean_data_loss=total/len(y),l2=model.regularization_loss(params),last_gradient_norm=last,max_gradient_norm=largest)

def old_bindings(old,cache):
    old=Path(old);old_freeze=run.gate(old,cache);out={}
    if old_freeze['dependencies']!=dependencies():raise ValueError('Continuation runtime differs from original dependency versions')
    for year in YEARS:
        base=old/str(year);tm=data.read_json(base/'training-seal.json')
        # Freeze reads scaler tensors only; no prepared outcome tensors are opened.
        with np.load(base/'training.npz',allow_pickle=False) as saved:training={k:saved[k].copy() for k in ('mean','scale')}
        if data.sha(base/'training.npz')!=tm['training_sha256'] or tm['spec']!=run.fold_spec(cache,year):raise ValueError('Original training identity mismatch')
        out[f'{year}/training.npz']=data.sha(base/'training.npz');out[f'{year}/training-seal.json']=data.sha(base/'training-seal.json')
        for arm in ARMS:
            for seed in SEEDS:
                identity=_identity(year,arm,seed);folder=old/identity
                ck=data.read_json(folder/'checkpoint.json');fit=data.read_json(folder/'fit-seal.json')
                expected=dict(arm=arm,seed=seed,year=year,training_seal_sha256=data.sha(base/'training-seal.json'),freeze_sha256=data.sha(old/'FREEZE.json'))
                if ck['epochs']!=30 or fit['epochs']!=30 or ck['config']!=expected or fit['config']!=expected:raise ValueError('Original checkpoint is not the registered epoch30 fit')
                if data.sha(folder/'checkpoint.npz')!=ck['state_sha256'] or data.sha(folder/'model.npz')!=fit['model_sha256']:raise ValueError('Original state/model hash mismatch')
                st=run.read_npz(folder/'checkpoint.npz');m=run.read_npz(folder/'model.npz');params,opt,rng=restore(st,ck)
                if any(not np.array_equal(params[k],m[k]) for k in PARAMS) or any(not np.array_equal(m[k],training[k]) for k in ('mean','scale')) or opt.step_count!=30*((tm['rows']+511)//512):raise ValueError('Original checkpoint/model/scaler/Adam mismatch')
                for name in ('checkpoint.json','checkpoint.npz','fit-seal.json','model.npz'):out[identity+'/'+name]=data.sha(folder/name)
                for race in tm['spec']['validation']:
                    rid=data.require_race(race);fp=folder/'forecasts'/f'{rid}.npz';meta=fp.with_suffix('.json');fm=data.read_json(meta)
                    if data.sha(fp)!=fm['sha256'] or fm['binding']['model_sha256']!=fit['model_sha256'] or fm['binding']['features_sha256']!=data.read_json(Path(cache)/rid/'features-seal.json')['features_sha256']:raise ValueError('Original forecast binding mismatch')
                    for file in (fp,meta):out[str(file.relative_to(old))]=data.sha(file)
    return out

def freeze(output=OUTPUT,cache=data.DEFAULT_CACHE,old=OLD):
    output=Path(output);output.mkdir(parents=True,exist_ok=True)
    review=ROOT/'reviews/PREFIT_REVIEW.json';r=data.read_json(review)
    if r.get('outcome')!='PASS' or r.get('source_hashes')!=sources():raise ValueError('Duration source requires independent current PASS')
    body=dict(source_hashes=sources(),review_sha256=data.sha(review),old_output=str(Path(old).resolve()),old_freeze_sha256=data.sha(Path(old)/'FREEZE.json'),old_bindings=old_bindings(old,cache),feature_partition_sha256=data.sha(Path(cache)/'partition.json'),feature_complete_sha256=data.sha(Path(cache)/'feature-build-complete.json'),years=list(YEARS),arms=list(ARMS),seeds=list(SEEDS),durations=list(DURATIONS),budget_seconds=1200,dependencies=dependencies(),label_seals={data.require_race(r):data.sha(Path(cache)/data.require_race(r)/'labels-seal.json') for y in YEARS for r in run.fold_spec(cache,y)['validation']})
    return immutable(output/'FREEZE.json',body)

def gate(output=OUTPUT,cache=data.DEFAULT_CACHE,old=OLD):
    output=Path(output);old=Path(old);f=data.read_json(output/'FREEZE.json');review=ROOT/'reviews/PREFIT_REVIEW.json'
    if f['source_hashes']!=sources() or data.sha(review)!=f['review_sha256'] or data.read_json(review).get('outcome')!='PASS':raise ValueError('Changed/unapproved duration source')
    if str(old.resolve())!=f['old_output'] or data.sha(old/'FREEZE.json')!=f['old_freeze_sha256']:raise ValueError('Original experiment freeze changed')
    run.gate(old,cache)
    if f['dependencies']!=dependencies():raise ValueError('Duration runtime dependencies changed')
    if data.sha(Path(cache)/'partition.json')!=f['feature_partition_sha256'] or data.sha(Path(cache)/'feature-build-complete.json')!=f['feature_complete_sha256']:raise ValueError('Feature cache identity changed')
    return f

def verify_old(f,old,relative):
    path=Path(old)/relative
    if relative not in f['old_bindings'] or data.sha(path)!=f['old_bindings'][relative]:raise ValueError('Frozen original payload changed: '+relative)
    return path

def train_scores(z,params,head,arm,check=lambda:None):
    total=defaultdict(float);n=len(z['y']);loss_fn=run.LOSSES[arm].loss_and_grad
    for begin in range(0,n,2048):
        check();sl=slice(begin,begin+2048);p=model.forward(z['X'][sl],z['K'][sl],params,head);y=z['y'][sl];K=z['K'][sl]
        w=z['event_weights'][sl] if arm=='EVENT_WEIGHT_LOG' else np.ones(len(y))
        total['full_log_loss']+=float(loss_log.loss_and_grad(p,y,K)[0].sum())
        total['full_brier']+=float(run.loss_brier.loss_and_grad(p,y,K)[0].sum())
        total['distance']+=float(run.loss_distance.loss_and_grad(p,y,K)[0].sum())
        total['training_objective']+=float(np.sum(w*loss_fn(p,y,K)[0]))
        total['noevent_brier']+=float(np.sum((p[:,128]-(y==128))**2))
        soon=np.where(np.arange(128)[None,:]<np.minimum(3,K)[:,None],p[:,:128],0).sum(axis=1)
        total['stop_soon_brier']+=float(np.sum((soon-((y!=128)&(y<np.minimum(3,K))))**2))
    scores={k:v/n for k,v in total.items()};reg=model.regularization_loss(params)
    return dict(rows=n,**scores,l2=reg,total_training_objective=scores['training_objective']+reg)

def export_snapshot(dest,z,params,head,arm,config,epoch,optimizer_steps,elapsed,check):
    dest=Path(dest);dest.mkdir(exist_ok=True);p=dest/'model.npz';seal=dest/'fit-seal.json'
    if seal.exists():
        saved=data.read_json(seal)
        if saved['config']!=config or data.sha(p)!=saved['model_sha256']:raise ValueError('Completed duration checkpoint changed')
        return
    scores=train_scores(z,params,head,arm,check);check()
    data._save_npz(p,**params,mean=z['mean'],scale=z['scale']);check()
    immutable(seal,dict(config=config,epoch=epoch,model_sha256=data.sha(p),optimizer_steps=optimizer_steps,head=head,train_scores=scores,elapsed_seconds=elapsed()))


def _continue(output,cache,old,year,arm,seed):
    output,old=Path(output),Path(old);f=gate(output,cache,old);identity=_identity(year,arm,seed)
    if year==2025:verify_publication(output)
    folder=output/identity;folder.mkdir(parents=True,exist_ok=True)
    names=[f'{year}/training.npz',f'{year}/training-seal.json']+[identity+'/'+n for n in ('checkpoint.json','checkpoint.npz','model.npz','fit-seal.json')]
    for name in names:verify_old(f,old,name)
    config=dict(identity=identity,freeze_sha256=data.sha(output/'FREEZE.json'),old_bindings={n:f['old_bindings'][n] for n in names})
    if (folder/'complete.json').exists():
        done=data.read_json(folder/'complete.json')
        if done['config']!=config or any(data.sha(folder/p)!=h for p,h in done['files'].items()):raise ValueError('Completed continuation changed')
        return
    if (folder/'failure.json').exists():
        if data.read_json(folder/'failure.json')['config']!=config:raise ValueError('Changed continuation failure')
        return
    data.append_ledger(output,dict(operation='READ_PREPARED_TRAINING',purpose='DURATION_TRAIN',year=year,arm=arm,seed=seed,training_sha256=f['old_bindings'][f'{year}/training.npz']))
    z=run.read_npz(old/str(year)/'training.npz');ck=data.read_json(old/identity/'checkpoint.json');state=run.read_npz(old/identity/'checkpoint.npz');params,opt,rng=restore(state,ck)
    head='conditional' if arm=='CONDITIONAL_LOG' else 'pmf';start_epoch=30;curves=[];previous=0.
    if (folder/'checkpoint.json').exists():
        resume=data.read_json(folder/'checkpoint.json')
        if resume['config']!=config or data.sha(folder/resume['state_file'])!=resume['state_sha256']:raise ValueError('Changed continuation checkpoint')
        params,opt,rng=restore(run.read_npz(folder/resume['state_file']),resume);start_epoch=resume['epochs'];curves=resume['curves'];previous=resume['elapsed_seconds']
    w=z['event_weights'] if arm=='EVENT_WEIGHT_LOG' else np.ones(len(z['y']));started=time.monotonic()
    def check():
        if previous+time.monotonic()-started>1200:raise TimeoutError('Registered1200-second continuation watchdog')
    def snapshot(epoch):
        export_snapshot(folder/str(epoch),z,params,head,arm,config,epoch,opt.step_count,lambda:previous+time.monotonic()-started,check)
    try:
        # Resume may have reached a milestone before its model seal was written.
        if start_epoch in DURATIONS[1:]:snapshot(start_epoch)
        # A post-training evaluation of the saved epoch30 model is not a refit.
        if not (folder/'train-30.json').exists():
            base=run.read_npz(old/identity/'model.npz');immutable(folder/'train-30.json',dict(config=config,epoch=30,scores=train_scores(z,{k:base[k] for k in PARAMS},head,arm,check)))
        for epoch in range(start_epoch,240):
            row=step_epoch(z['X'],z['K'],z['y'],w,params,opt,rng,head,run.LOSSES[arm].loss_and_grad,check)
            row.update(epoch=epoch+1,elapsed_seconds=previous+time.monotonic()-started);curves.append(row)
            save_state(folder,params,opt,rng,dict(config=config,epochs=epoch+1,curves=curves,elapsed_seconds=previous+time.monotonic()-started))
            if epoch+1 in DURATIONS[1:]:
                snapshot(epoch+1)
        check();files={str(p.relative_to(folder)):data.sha(p) for epoch in DURATIONS[1:] for p in (folder/str(epoch)/'model.npz',folder/str(epoch)/'fit-seal.json')}
        files.update({name:data.sha(folder/name) for name in ('train-30.json','checkpoint.json')});files.update({str(p.relative_to(folder)):data.sha(p) for p in (folder/'states').iterdir()});immutable(folder/'complete.json',dict(config=config,files=files,epochs=240))
    except (FloatingPointError,TimeoutError) as ex:
        immutable(folder/'failure.json',dict(config=config,reason=str(ex),failure_type=type(ex).__name__,epochs_completed=30+len(curves),curves=curves))
    print(identity+(' continuation FAILED' if (folder/'failure.json').exists() else ' continuation completed'),flush=True)

def forecast_entry(output,cache,old,year,arm,seed,epoch,race):
    output,old=Path(output),Path(old);f=gate(output,cache,old);identity=_identity(year,arm,seed)
    if year==2025:verify_publication(output)
    rid=data.require_race(race);feature=data.read_json(Path(cache)/rid/'features-seal.json')['features_sha256']
    common=dict(arm=arm,seed=seed,epoch=epoch,race_id=data.race_id(race),features_sha256=feature)
    if epoch not in DURATIONS:raise ValueError('Unregistered duration')
    if epoch==30:
        fp=verify_old(f,old,identity+'/forecasts/'+rid+'.npz');verify_old(f,old,identity+'/forecasts/'+rid+'.json')
        fitpath=verify_old(f,old,identity+'/fit-seal.json');mp=verify_old(f,old,identity+'/model.npz')
        return dict(common,forecast_path=str(fp.resolve()),sha256=data.sha(fp),model_path=str(mp.resolve()),model_sha256=data.sha(mp),fit_seal_path=str(fitpath.resolve()),fit_seal_sha256=data.sha(fitpath),original_reference=True)
    folder=output/identity/str(epoch);dest=folder/'forecasts'/f'{rid}.npz';meta=dest.with_suffix('.json');failure=dest.with_name(rid+'-failure.json');dest.parent.mkdir(parents=True,exist_ok=True)
    seal=folder/'fit-seal.json'
    binding=dict(common,freeze_sha256=data.sha(output/'FREEZE.json'))
    if seal.exists():
        fit=data.read_json(seal)
        if data.sha(folder/'model.npz')!=fit['model_sha256'] or fit['config']['freeze_sha256']!=binding['freeze_sha256']:raise ValueError('Duration model changed')
        binding.update(model_sha256=fit['model_sha256'],fit_seal_sha256=data.sha(seal))
        common.update(model_path=str((folder/'model.npz').resolve()),model_sha256=fit['model_sha256'],fit_seal_path=str(seal.resolve()),fit_seal_sha256=data.sha(seal))
    elif (folder.parent/'failure.json').exists():binding['continuation_failure_sha256']=data.sha(folder.parent/'failure.json')
    else:raise ValueError('Duration checkpoint not complete or declared failed')
    if dest.exists() and not meta.exists():raise ValueError('Orphan forecast payload cannot be reinferred or reused')
    if meta.exists():
        saved=data.read_json(meta)
        if failure.exists() or saved['binding']!=binding or data.sha(dest)!=saved['sha256']:raise ValueError('Completed duration forecast changed')
        return dict(common,forecast_path=str(dest.resolve()),sha256=saved['sha256'])
    if failure.exists():
        if data.read_json(failure)['binding']!=binding:raise ValueError('Changed forecast failure')
        return dict(common,failure_path=str(failure.resolve()),sha256=data.sha(failure))
    try:
        if not seal.exists():raise FloatingPointError('Registered continuation failed before this duration')
        z=run.read_npz(folder/'model.npz');x=data.load_features(cache,[race]);X=(x['x'].astype(float)-z['mean'])/z['scale'];params={k:z[k] for k in PARAMS};start=time.monotonic();parts=[]
        for begin in range(0,len(X),2048):
            if time.monotonic()-start>120:raise TimeoutError('Registered120-second inference watchdog')
            parts.append(model.forward(X[begin:begin+2048],x['K'][begin:begin+2048],params,fit['head']))
        p=np.concatenate(parts) if parts else np.empty((0,129))
        if time.monotonic()-start>120:raise TimeoutError('Registered120-second inference watchdog')
        if not np.isfinite(p).all() or not np.allclose(p.sum(axis=1),1,rtol=0,atol=1e-12):raise FloatingPointError('Invalid forecast distribution')
        data._save_npz(dest,p=p,**{k:x[k] for k in ('key','observation_ref','K','L','N')},features_sha256=np.asarray(feature),model_sha256=np.asarray(fit['model_sha256']))
        immutable(meta,dict(binding=binding,sha256=data.sha(dest)))
        return dict(common,forecast_path=str(dest.resolve()),sha256=data.sha(dest))
    except (FloatingPointError,TimeoutError) as ex:
        immutable(failure,dict(binding=binding,reason=str(ex),failure_type=type(ex).__name__))
        return dict(common,failure_path=str(failure.resolve()),sha256=data.sha(failure))

def train_year(output=OUTPUT,cache=data.DEFAULT_CACHE,old=OLD,year=2024,arm=None):
    gate(output,cache,old)
    if year not in YEARS or arm is not None and arm not in ARMS:raise ValueError('Unregistered year/arm')
    if year==2025:verify_publication(output)
    races=run.fold_spec(cache,year)['validation']
    for a in ARMS if arm is None else (arm,):
        for seed in SEEDS:
            _continue(output,cache,old,year,a,seed)
            for epoch in DURATIONS:
                for race in races:forecast_entry(output,cache,old,year,a,seed,epoch,race)

def validate_year_seal(body,year,races,feature_hashes):
    if body.get('year')!=year or set(body.get('races',{}))!={data.require_race(r) for r in races}:raise ValueError('Year seal race population mismatch')
    expected={(a,s,e) for a in ARMS for s in SEEDS for e in DURATIONS}
    for race in races:
        rid=data.require_race(race);entries=body['races'][rid]
        if len(entries)!=72 or {(r['arm'],r['seed'],r['epoch']) for r in entries}!=expected:raise ValueError('All72 duration forecasts/failures required')
        for entry in entries:
            if entry.get('race_id')!=data.race_id(race) or entry.get('features_sha256')!=feature_hashes[rid]:raise ValueError('Duration forecast feature binding mismatch')
            for stem in ('model','fit_seal'):
                if stem+'_path' in entry and data.sha(entry[stem+'_path'])!=entry[stem+'_sha256']:raise ValueError('Duration forecast model identity changed')
            if 'forecast_path' in entry and any(k not in entry for k in ('model_path','model_sha256','fit_seal_path','fit_seal_sha256')):raise ValueError('Forecast lacks model binding')
            keys=[k for k in ('forecast_path','failure_path') if k in entry]
            if len(keys)!=1 or data.sha(entry[keys[0]])!=entry['sha256']:raise ValueError('Duration forecast/failure payload changed')
    return body

def seal_year(output,cache,old,year):
    f=gate(output,cache,old)
    if year not in YEARS:raise ValueError('Unregistered year')
    races=run.fold_spec(cache,year)['validation'];path=Path(output)/str(year)/'forecast-seal.json'
    if path.exists():
        validate_cached_read_seal(output,cache,year,path);return path
    body=dict(year=year,freeze_sha256=data.sha(Path(output)/'FREEZE.json'),races={})
    for race in races:
        body['races'][data.require_race(race)]=[forecast_entry(output,cache,old,year,a,s,e,race) for a in ARMS for s in SEEDS for e in DURATIONS]
    hashes={data.require_race(r):data.read_json(Path(cache)/data.require_race(r)/'features-seal.json')['features_sha256'] for r in races}
    validate_year_seal(body,year,races,hashes);path=Path(output)/str(year)/'forecast-seal.json';immutable(path,body);validate_cached_read_seal(output,cache,year,path);return path

_VALIDATED_PAYLOADS=set()
def validate_forecast_payload(entry,x):
    key=(entry['sha256'],entry['features_sha256'],entry['model_sha256'])
    if key in _VALIDATED_PAYLOADS:return
    fp=run.read_npz(entry['forecast_path'])
    if not np.array_equal(fp['key'],x['key']) or not np.array_equal(fp['observation_ref'],x['observation_ref']) or any(not np.array_equal(fp[k],x[k]) for k in ('K','L','N')):raise ValueError('Forecast checkpoint identity changed before outcomes')
    if str(fp['features_sha256'])!=entry['features_sha256'] or str(fp['model_sha256'])!=entry['model_sha256']:raise ValueError('Forecast embedded source/model identity changed before outcomes')
    p=fp['p'];K=x['K'];valid=np.arange(129)[None,:]<K[:,None];valid[:,128]=True
    if p.shape!=(len(K),129) or not np.isfinite(p).all() or not np.allclose(p.sum(axis=1),1,atol=1e-12,rtol=0) or np.any(p[~valid]!=0) or np.any(p[valid]<1e-6-1e-15) or np.any(p[valid]>1.):raise ValueError('Forecast floor/mask/probability invalid before outcomes')
    _VALIDATED_PAYLOADS.add(key)


def validate_cached_read_seal(output,cache,year,seal):
    path=Path(seal);body=data.read_json(path)
    if body.get('freeze_sha256')!=data.sha(Path(output)/'FREEZE.json'):raise ValueError('Year forecast freeze changed')
    races=run.fold_spec(cache,year)['validation']
    hashes={data.require_race(r):data.read_json(Path(cache)/data.require_race(r)/'features-seal.json')['features_sha256'] for r in races}
    validate_year_seal(body,year,races,hashes)
    for race in races:
        x=data.load_features(cache,[race])
        for entry in body['races'][data.require_race(race)]:
            if 'forecast_path' in entry:validate_forecast_payload(entry,x)
            else:
                failed=data.read_json(entry['failure_path']);binding=failed.get('binding',{})
                if not failed.get('reason') or any(binding.get(k)!=entry[k] for k in ('arm','seed','epoch','race_id','features_sha256')) or binding.get('freeze_sha256')!=body['freeze_sha256']:raise ValueError('Invalid declared forecast failure before outcomes')
    return body


def cached_labels(output,cache,year,race,seal,old=OLD):
    # Deliberately only the already-materialized, source-bound label cache.
    if year not in YEARS or race['season']!=year:raise ValueError('Outcome outside registered diagnostic year')
    gate(output,cache,old)
    if year==2025:verify_publication(output)
    validate_cached_read_seal(output,cache,year,seal)
    folder=Path(cache)/data.require_race(race);binding=data.read_json(folder/'labels-seal.json');fs=data.read_json(folder/'features-seal.json')
    frozen=data.read_json(Path(output)/'FREEZE.json')
    if data.sha(folder/'labels-seal.json')!=frozen['label_seals'][data.require_race(race)]:raise ValueError('Frozen existing label seal changed')
    if binding['features_sha256']!=fs['features_sha256'] or binding['raw_labels_sha256']!=fs['source']['raw_labels_sha256'] or data.sha(folder/'labels.npz')!=binding['labels_sha256']:raise ValueError('Existing outcome cache source binding changed')
    data.append_ledger(output,dict(operation='READ_CACHED_VALIDATION_LABELS',purpose='DURATION_VALIDATE',year=year,race=race,labels_sha256=binding['labels_sha256'],year_forecast_seal_sha256=data.sha(seal),selection_sha256=data.sha(Path(output)/'choices.json') if year==2025 else None))
    return run.read_npz(folder/'labels.npz')

def score_year(output=OUTPUT,cache=data.DEFAULT_CACHE,old=OLD,year=2024):
    output=Path(output);gate(output,cache,old)
    if year==2025:verify_publication(output)
    seal=seal_year(output,cache,old,year);body=data.read_json(seal);collections=defaultdict(list);files={}
    for race in run.fold_spec(cache,year)['validation']:
        x=data.load_features(cache,[race]);y=cached_labels(output,cache,year,race,seal,old)
        if not np.array_equal(x['key'],y['key']) or not np.array_equal(x['observation_ref'],y['observation_ref']):raise ValueError('Existing label row identity changed')
        for entry in body['races'][data.require_race(race)]:
            a,s,e=entry['arm'],entry['seed'],entry['epoch'];identity=f'{a}/{s}/{e}'
            if 'forecast_path' in entry:
                fp=run.read_npz(entry['forecast_path'])
                if not np.array_equal(fp['key'],x['key']) or not np.array_equal(fp['observation_ref'],x['observation_ref']) or any(not np.array_equal(fp[k],x[k]) for k in ('K','L','N')):raise ValueError('Forecast checkpoint identity changed')
                if str(fp['features_sha256'])!=entry['features_sha256'] or str(fp['model_sha256'])!=entry['model_sha256']:raise ValueError('Forecast embedded source/model identity changed')
                p=fp['p']
            else:p=np.full((len(x['K']),129),np.nan)
            rows=metrics.checkpoint_metrics(p,x,y);collections[identity].append(rows)
            dest=output/str(year)/'metrics'/a/str(s)/str(e)/(data.require_race(race)+'.npz');dest.parent.mkdir(parents=True,exist_ok=True)
            if dest.exists():
                previous=run.read_npz(dest)
                if set(previous)!=set(rows) or any(not np.array_equal(previous[k],v,equal_nan=True) if np.issubdtype(v.dtype,np.inexact) else not np.array_equal(previous[k],v) for k,v in rows.items()):raise ValueError('Completed duration metrics changed')
            else:data._save_npz(dest,**rows)
            files[str(dest.relative_to(output))]=data.sha(dest)
    summaries={k:metrics.summarize(metrics.concatenate(v)) for k,v in collections.items()}
    result=dict(year=year,freeze_sha256=data.sha(output/'FREEZE.json'),forecast_seal_sha256=data.sha(seal),models=summaries,files=files,selection_sha256=data.sha(output/'choices.json') if year==2025 else None)
    immutable(output/str(year)/'SUMMARY.json',result);return result

def choose_durations(models):
    choices={};values={}
    for a in ARMS:
        scores={}
        for e in DURATIONS:
            runs=[models[f'{a}/{s}/{e}'] for s in SEEDS]
            valid=all(r['forecasts']==r['eligible'] and r['scored']==r['exact_score_cohort'] and r['mean_log_loss'] is not None for r in runs)
            scores[str(e)]=float(np.mean([r['mean_log_loss'] for r in runs])) if valid else None
        eligible=[e for e in DURATIONS if scores[str(e)] is not None and np.isfinite(scores[str(e)])]
        if not eligible:raise ValueError('No complete three-seed duration for '+a)
        best=min(scores[str(e)] for e in eligible)
        choices[a]=min(e for e in eligible if scores[str(e)]<=best+1e-12);values[a]=scores
    return dict(choices=choices,three_seed_mean_log_loss=values,tie_break='shortest duration within absolute1e-12 of minimum')

def select2024(output=OUTPUT,cache=data.DEFAULT_CACHE,old=OLD):
    output=Path(output);gate(output,cache,old);summary=output/'2024/SUMMARY.json';r=data.read_json(summary)
    if r['freeze_sha256']!=data.sha(output/'FREEZE.json') or r['forecast_seal_sha256']!=data.sha(output/'2024/forecast-seal.json') or any(data.sha(output/p)!=h for p,h in r['files'].items()):raise ValueError('Inner result binding changed')
    result=dict(freeze_sha256=data.sha(output/'FREEZE.json'),inner_summary_sha256=data.sha(summary),**choose_durations(r['models']))
    return immutable(output/'choices.json',result)

def verify_selection(output):
    output=Path(output);s=data.read_json(output/'choices.json')
    if s['freeze_sha256']!=data.sha(output/'FREEZE.json') or s['inner_summary_sha256']!=data.sha(output/'2024/SUMMARY.json') or s['choices']!=choose_durations(data.read_json(output/'2024/SUMMARY.json')['models'])['choices']:raise ValueError('Frozen inner selection changed')
    return s

def verify_publication(output):
    output=Path(output);selection=verify_selection(output)
    public=data.read_json(output/'CHOICE_COMMITMENT.json');proof=data.read_json(output/'PUBLICATION_PROOF.json')
    expected=dict(choices_sha256=data.sha(output/'choices.json'),choices=selection['choices'])
    commit=proof.get('commit_sha','');branch='research/training-duration-2026-12-04';path='research/training-duration/CHOICE_COMMITMENT.json'
    if public!=expected or proof.get('choices_sha256')!=expected['choices_sha256'] or proof.get('commitment_sha256')!=data.sha(output/'CHOICE_COMMITMENT.json') or proof.get('branch')!=branch or proof.get('path')!=path or len(commit)!=40 or any(c not in '0123456789abcdef' for c in commit):raise ValueError('Published inner choice commitment missing or changed')
    def git(*args):return subprocess.run(['git','-C',str(ROOT.parents[1]),*args],check=True,capture_output=True,text=True).stdout.strip()
    head=git('rev-parse','refs/remotes/origin/'+branch)
    published=proof.get('branch_head_sha','')
    if len(published)!=40 or any(c not in '0123456789abcdef' for c in published):raise ValueError('Invalid published branch proof')
    git('merge-base','--is-ancestor',commit,published)
    git('merge-base','--is-ancestor',published,head)
    if json.loads(git('show',commit+':'+path))!=expected:raise ValueError('Committed public choice differs from frozen inner choice')
    return selection


def main():
    ap=argparse.ArgumentParser();ap.add_argument('command',choices=('freeze','train','score','select'));ap.add_argument('--year',type=int,choices=YEARS);ap.add_argument('--arm',choices=ARMS);ap.add_argument('--output',type=Path,default=OUTPUT);ap.add_argument('--cache',type=Path,default=data.DEFAULT_CACHE);ap.add_argument('--old',type=Path,default=OLD);a=ap.parse_args()
    if a.command=='freeze':freeze(a.output,a.cache,a.old)
    elif a.command=='train':train_year(a.output,a.cache,a.old,a.year,a.arm)
    elif a.command=='score':score_year(a.output,a.cache,a.old,a.year)
    else:select2024(a.output,a.cache,a.old)
if __name__=='__main__':main()
