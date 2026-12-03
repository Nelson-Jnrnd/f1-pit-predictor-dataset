"""Independent, read-only saved-result audit. Never fits, tunes or opens raw races."""
from pathlib import Path
import json,hashlib,datetime,math,gzip
from collections import defaultdict
import numpy as np
import run,data
OUT=Path('/workspace/scratch/ec8a6744a06b/loss-comparison-run')
CACHE=Path('/workspace/scratch/ec8a6744a06b/loss-comparison-data')
REV=Path(__file__).resolve().parent

def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def js(p):return json.loads(Path(p).read_text())
def npz(p):
 with np.load(p,allow_pickle=False) as z:return {k:z[k].copy() for k in z.files}
def same(a,b):
 if isinstance(a,(float,np.floating)):assert math.isclose(float(a),float(b),rel_tol=2e-10,abs_tol=2e-11),(a,b)
 else:assert a==b,(a,b)
def arr(a,b):
 assert a.shape==b.shape
 if np.issubdtype(a.dtype,np.inexact):assert np.allclose(a,b,rtol=2e-10,atol=2e-11,equal_nan=True)
 else:assert np.array_equal(a,b)

def warning(r):
 p,y=r['psoon'],r['y3'];finite=np.isfinite(p);use=finite&(y>=0);flag=finite&(p>=.23)
 tp=int(np.sum(use&flag&(y==1)));fp=int(np.sum(use&flag&(y==0)));fn=int(np.sum(use&~flag&(y==1)));tn=int(np.sum(use&~flag&(y==0)))
 events=defaultdict(list);drivers=defaultdict(list)
 for i,key in enumerate(r['key']):
  drivers[tuple(key[:2])].append(i)
  if r['event_ref'][i] and y[i]==1:events[str(r['event_ref'][i])].append(i)
 detected=0;repeated=0;leads=[];unknownlead=0
 for ix in events.values():
  hits=[i for i in ix if flag[i]]
  if hits:
   detected+=1;repeated+=len(hits)-1
   available=[int(r['in_lap'][i])-int(r['L'][i]) for i in hits if r['in_lap'][i]>=0]
   if available:leads.append(max(available))
   else:unknownlead+=1
 episodes=dict(total=0,useful=0,false=0,unresolved=0,mixed=0);lengths=[]
 def add(ix):
  if not ix:return
  yy=y[ix];episodes['total']+=1;lengths.append(len(ix))
  if (yy==1).any():episodes['useful']+=1
  elif (yy<0).any():episodes['unresolved']+=1
  else:episodes['false']+=1
  if (yy==1).any() and (yy==0).any():episodes['mixed']+=1
 for ix in drivers.values():
  active=[];last=None
  for i in sorted(ix,key=lambda i:int(r['L'][i])):
   lap=int(r['L'][i])
   if not flag[i] or (last is not None and lap!=last+1):add(active);active=[]
   if flag[i]:active.append(i)
   last=lap
  add(active)
 episodes.update(false_per_eligible_driver_race=episodes['false']/len(drivers),mean_length=float(np.mean(lengths)) if lengths else None,max_length=max(lengths) if lengths else 0)
 ratio=lambda a,b:a/b if b else None
 return dict(checkpoint=dict(n=int(use.sum()),TP=tp,FP=fp,FN=fn,TN=tn,precision=ratio(tp,tp+fp),recall=ratio(tp,tp+fn),f1=ratio(2*tp,2*tp+fp+fn),unknown_outcomes=int((y<0).sum()),missing_forecast_known=int(((y>=0)&~finite).sum())),distinct_stops=dict(identified=len(set(str(x) for x in r['event_ref'] if x)),with_known_horizon=len(events),detected=detected,detection_rate=ratio(detected,len(events)),repeated_correct_flags=repeated,first_useful_lead_in_laps=dict(n=len(leads),unavailable=unknownlead,median=float(np.median(leads)) if leads else None,mean=float(np.mean(leads)) if leads else None,min=min(leads) if leads else None,max=max(leads) if leads else None)),episodes=episodes,eligible_driver_races=len(drivers))
def recurse(a,b):
 for k,v in a.items():
  if isinstance(v,dict):recurse(v,b[k])
  elif v is None:assert b[k] is None
  else:same(v,b[k])

def main():
 assert (OUT/'SUMMARY.json').exists(),'Wait for final aggregation'
 frozen=run.gate(OUT,CACHE);summary=js(OUT/'SUMMARY.json');freezehash=sha(OUT/'FREEZE.json')
 assert frozen['source_hashes']==run.source_hashes()
 ids=js(OUT/'SOURCE_COMMIT.json');assert ids['registered_source_hashes']==run.source_hashes()
 expected={(year,arm,seed) for year in data.YEARS for arm in run.ARMS for seed in run.SEEDS}
 fits=list(OUT.glob('*/*/*/fit-seal.json'));failures=list(OUT.glob('*/*/*/failure.json'))
 assert len(fits)+len(failures)==108
 assert not failures,'Audit currently expects all successful; explicitly extend if actual failures exist'
 fit_times=[];registered=set()
 for p in fits:
  f=js(p);c=f['config'];identity=(c['year'],c['arm'],c['seed']);registered.add(identity)
  assert c['freeze_sha256']==freezehash;assert sha(p.parent/'model.npz')==f['model_sha256']
  assert c['training_seal_sha256']==sha(OUT/str(c['year'])/'training-seal.json')
  assert f['epochs']==30 and [x['epoch'] for x in f['curves']]==list(range(1,31))
  assert f['optimizer_steps']==30*math.ceil(f['rows']/512)
  assert f['elapsed_seconds']<=600;fit_times.append(f['elapsed_seconds'])
 assert registered==expected
 ledger=[json.loads(x) for x in (CACHE/'actual-reads.jsonl').read_text().splitlines()]
 validated={};newraw=0
 for e in ledger:
  if 'race' in e:assert e['race']['season']<2026
  if e.get('purpose')=='TRAIN' and 'race' in e:assert e['race']['date']<e['cutoff']
  if e.get('purpose')=='VALIDATE':
   seal=e['forecast_seal'];assert seal and len(seal['entries'])==18
   assert sha(seal['path'])==seal['sha256']
   assert {(x['arm'],x['seed']) for x in seal['entries']}=={(a,s) for a in run.ARMS for s in run.SEEDS}
   for x in seal['entries']:
    assert sha(x['path'])==x['sha256'];meta=js(Path(x['path']).with_suffix('.json'))
    assert meta['created_at']<e['timestamp'];assert meta['sha256']==x['sha256']
   rid=f"{e['race']['season']}-{e['race']['round']:02d}";validated[rid]=e
  if e['operation']=='OPEN_RAW_LABELS':newraw+=1
 # Labels opened as earlier training races may precede their own later validation role;
 # each VALIDATE access still requires all18 predictions first, including cached labels.
 identities=[(a,s) for a in run.ARMS for s in run.SEEDS]+[('H1_REFERENCE',0)];attempts=0;checked=0;h1rows=0;reads=[]
 for year in data.YEARS:
  spec=run.fold_spec(CACHE,year);folder=OUT/str(year)/'metrics';complete=js(folder/'complete.json')
  assert complete['freeze_sha256']==freezehash
  for name,h in complete['files'].items():assert sha(folder/name)==h
  attempts+=complete['attempts']
  for race in spec['validation']:
   rid=data.require_race(race);assert rid in validated
   x=npz(CACHE/rid/'features.npz');y=npz(CACHE/rid/'labels.npz')
   reads.append(dict(race=rid,labels_sha256=sha(CACHE/rid/'labels.npz'),existing_validation_ledger_timestamp=validated[rid]['timestamp']))
   for name in ('key','observation_ref'):arr(x[name],y[name])
   for arm in run.ARMS:
    for seed in run.SEEDS:
     ppath=OUT/str(year)/arm/str(seed)/'forecasts'/f'{rid}.npz';z=npz(ppath);p=z['p'];n,k=p.shape
     assert k==129 and np.isfinite(p).all();assert np.all(p>=0);assert np.max(abs(p.sum(1)-1))<1e-12
     valid=np.arange(129)[None,:]<x['K'][:,None];valid[:,128]=True;assert (p[~valid]==0).all();assert (p[valid]>=1e-6-1e-15).all()
     for key in ('key','K','L','N','observation_ref'):arr(z[key],x[key])
     r=npz(folder/f'{arm}-{seed}-{rid}.npz')
     for key in ('j','known','exact','y3','in_lap','group','event_ref'):arr(r[key],y[key])
     known=y['known'];assert np.array_equal(known,y['exact']);assert not (y['j']==-3).any()
     target=np.where(y['j']==-1,128,y['j']);ix=np.flatnonzero(known)
     ll=np.full(n,np.nan);ll[ix]=-np.log(p[ix,target[ix]])
     bs=np.full(n,np.nan);bs[ix]=(p[ix]**2).sum(1)-2*p[ix,target[ix]]+1
     ds=np.full(n,np.nan);ds[ix]=(p[ix,128]-(target[ix]==128))**2
     for i in ix:
      K=int(x['K'][i]);j=int(target[i])
      if j!=128 and K>1:
       cdf=np.cumsum(p[i,:K]/(1-p[i,128]))[:-1]
       ds[i]+=np.mean((cdf-(np.arange(K-1)>=j))**2)
     ps=np.array([p[i,:min(3,int(x['K'][i]))].sum() for i in range(n)])
     arr(ll,r['log_loss']);arr(bs,r['full_brier']);arr(ds,r['distance']);arr(ps,r['psoon']);arr(p[:,128],r['q'])
     near=np.full(n,np.nan);use=y['y3']>=0;near[use]=(ps[use]-y['y3'][use])**2;arr(near,r['stop_soon_brier'])
     ne=np.full(n,np.nan);ne[known]=(p[known,128]-(y['j'][known]==-1))**2;arr(ne,r['noevent_brier'])
     checked+=n
   # Independently reproduce saved H1 forecast vectors and original outcome scores.
   root=data.EVIDENCE/'unpacked/F1_Hypothesis_H1_Evidence_59/research/hypotheses/evaluation/H1_PERCENT'/str(year)
   manifest=js(root/'complete.json');name=f"predictions-R{race['round']}.json.gz";assert sha(root/name)==manifest['files'][name]
   with gzip.open(root/name,'rt') as f:original=json.load(f)
   bykey={tuple(str(q) for q in z['key']):z for z in original if 'snapshot'in z}
   r=npz(folder/f'H1_REFERENCE-{rid}.npz');arr(r['key'],x['key'])
   pl=np.zeros((len(x['K']),129))
   for i,key in enumerate(x['key']):
    old=bykey[tuple(key)];d=old['snapshot']['distribution'];K=int(x['K'][i]);pl[i,:K]=d['event_region_probabilities'];pl[i,128]=d['terminal_no_event_probability']
   ix=np.flatnonzero(y['known']);target=np.where(y['j']==-1,128,y['j']);ll=np.full(len(pl),np.nan);ll[ix]=-np.log(pl[ix,target[ix]])
   arr(ll,r['log_loss']);arr(np.array([pl[i,:min(3,int(K))].sum() for i,K in enumerate(x['K'])]),r['psoon']);arr(pl[:,128],r['q'])
   h1rows+=len(pl)
 results={}
 for identity in identities:
  pattern=f'{identity[0]}-{identity[1]}-*.npz' if identity[0]!='H1_REFERENCE' else 'H1_REFERENCE-*.npz'
  parts=[npz(p) for year in data.YEARS for p in sorted((OUT/str(year)/'metrics').glob(pattern))]
  r={k:np.concatenate([a[k] for a in parts]) for k in parts[0]};del parts
  key=f'{identity[0]}/{identity[1]}';s=summary['models'][key]
  same(len(r['K']),122816);same(int(r['known'].sum()),93650);same(int((~r['known']).sum()),29166)
  for col,out in [('log_loss','mean_log_loss'),('full_brier','full_brier'),('distance','distance'),('noevent_brier','noevent_brier'),('stop_soon_brier','stop_soon_brier')]:same(float(np.nanmean(r[col])),s[out])
  w=warning(r);recurse(w,s['warning']);results[key]=dict(mean_log_loss=float(np.nanmean(r['log_loss'])),warning=w)
 same(attempts,130836);same(h1rows,122816);same(results['H1_REFERENCE/0']['mean_log_loss'],2.1614642550615435)
 report=dict(status='ARTIFACT_AUDIT_PASS_NOT_FINAL_CLAIMS_REVIEW',date=datetime.datetime.now(datetime.timezone.utc).isoformat(),source_hashes=run.source_hashes(),freeze_sha256=freezehash,summary_sha256=sha(OUT/'SUMMARY.json'),fit_count=len(fits),failures=len(failures),fit_seconds_min=min(fit_times),fit_seconds_max=max(fit_times),validation_races=len(validated),new_raw_label_reads=newraw,forecast_rows_independently_recomputed=checked,h1_reference_rows_reproduced=h1rows,eligible=122816,known_timing=93650,unknown_timing=29166,attempts=attempts,models=results,review_read_label_cache_bindings=reads,claims_review='Pending final report and visuals; no final result PASS issued.')
 (REV/'RESULT_ARTIFACT_AUDIT.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps({k:v for k,v in report.items() if k not in ('models','review_read_label_cache_bindings','source_hashes')},indent=2))
if __name__=='__main__':main()
