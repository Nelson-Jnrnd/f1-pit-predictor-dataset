"""Independent model/sample parity, train-only preprocessing, and comparison audit."""
from pathlib import Path
import sys,json,math
import numpy as np
from scipy.stats import t
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import run,data
OUT=Path('/workspace/scratch/ec8a6744a06b/loss-comparison-run');CACHE=Path('/workspace/scratch/ec8a6744a06b/loss-comparison-data')
def load(p):
 with np.load(p,allow_pickle=False) as z:return {k:z[k].copy() for k in z.files}
def js(p):return json.loads(Path(p).read_text())
def close(a,b):assert np.allclose(a,b,rtol=2e-10,atol=2e-11,equal_nan=True),(a,b)
def manual(x,K,z,conditional):
 v=np.tanh(((x-z['mean'])/z['scale'])@z['W1']+z['b1'])@z['W2']+z['b2'];out=np.zeros((len(K),129))
 for i,k in enumerate(K):
  k=int(k);v1=v[i];raw=np.zeros(129)
  if conditional:
   rates=1/(1+np.exp(-(v1[:k-1]+math.log(.03/.97))));q=1/(1+math.exp(-(v1[128]+math.log(.95/.05))))
   survive=1.
   for j,r in enumerate(rates):raw[j]=survive*r;survive*=1-r
   raw[k-1]=survive*(1-q);raw[128]=survive*q
  else:
   ids=list(range(k))+[128];offset=np.array([math.log(.03)+j*math.log(.97) for j in range(k)]+[(k-1)*math.log(.97)+math.log(.95)])
   offset[k-1]=(k-1)*math.log(.97)+math.log(.05)
   logits=v1[ids]+offset;probs=np.exp(logits-logits.max());raw[ids]=probs/probs.sum()
  ids=list(range(k))+[128];out[i,ids]=raw[ids]*(1-(k+1)*1e-6)+1e-6
 return out

def main():
 summary=js(OUT/'SUMMARY.json');run.gate(OUT,CACHE);models={};samples=0;preprocess=[]
 for year in data.YEARS:
  spec=run.fold_spec(CACHE,year);xs=[];keys=[];groups=[]
  for race in spec['training']:
   rid=data.require_race(race);x=load(CACHE/rid/'features.npz');y=load(CACHE/rid/'labels.npz');use=y['exact']
   assert race['date']<spec['cutoff'];xs.append(x['x'][use].astype(float));keys.append(x['key'][use]);groups.append(y['group'][use])
  x=np.concatenate(xs);key=np.concatenate(keys);group=np.concatenate(groups);z=load(OUT/str(year)/'training.npz')
  mean=x.mean(0);scale=x.std(0);scale=np.where(scale==0,1,scale);_,inverse,count=np.unique(group,return_inverse=True,return_counts=True)
  close(mean,z['mean']);close(scale,z['scale']);close((x-mean)/scale,z['X']);assert np.array_equal(key,z['key']);close(len(group)/(len(count)*count[inverse]),z['event_weights'])
  preprocess.append(dict(year=year,training_rows=len(x),training_groups=len(count),earliest_validation_date=spec['cutoff']))
  for arm in run.ARMS:
   for seed in run.SEEDS:models[(year,arm,seed)]=load(OUT/str(year)/arm/str(seed)/'model.npz')
  for race in spec['validation']:
   rid=data.require_race(race);x=load(CACHE/rid/'features.npz');ix=np.unique([0,len(x['K'])//2,len(x['K'])-1])
   for arm in run.ARMS:
    for seed in run.SEEDS:
     z=models[(year,arm,seed)];p=load(OUT/str(year)/arm/str(seed)/'forecasts'/f'{rid}.npz')['p'];close(manual(x['x'][ix].astype(float),x['K'][ix],z,arm=='CONDITIONAL_LOG'),p[ix]);samples+=len(ix)
 # Independently calculate paired mean, cluster SE/interval, Webb interval and leave-one-out.
 comparisons={}
 def rows(arm,seed):
  parts=[load(p) for year in data.YEARS for p in sorted((OUT/str(year)/'metrics').glob(f'{arm}-{seed}-*.npz'))]
  key=np.concatenate([p['key'] for p in parts]);loss=np.concatenate([p['log_loss'] for p in parts]);ix=np.lexsort((key[:,2].astype(int),key[:,1],key[:,0]));return key[ix],loss[ix]
 control=[rows('DIRECT_LOG',s) for s in run.SEEDS]
 for arm in run.ARMS:
  if arm=='DIRECT_LOG':continue
  deltas=[]
  for i,seed in enumerate(run.SEEDS):
   key,b=rows(arm,seed);assert np.array_equal(key,control[i][0]);deltas.append(control[i][1]-b)
  d=np.mean(deltas,0);known=np.isfinite(d);race=key[known,0];v=d[known];names,inv,ns=np.unique(race,return_inverse=True,return_counts=True);meansum=np.bincount(inv,weights=v);N=len(v);mu=v.mean();res=meansum-ns*mu;G=len(names)
  se=math.sqrt(np.sum(res**2/(1-ns/N)))/N;critical=t.ppf(.975,G-1);rng=np.random.default_rng(5302026);webb=np.array([-math.sqrt(1.5),-1,-math.sqrt(.5),math.sqrt(.5),1,math.sqrt(1.5)])
  boot=mu+(webb[rng.integers(0,6,size=(9999,G))]@res)/N;deleted=(N*mu-meansum)/(N-ns)
  observed=summary['comparisons'][arm];a=observed['paired_log_loss'];close(mu,a['mean']);close(se,a['se']);close([mu-critical*se,mu+critical*se],a['cr2_95']);close(np.quantile(boot,[.025,.975]),a['webb_95']);close(np.max(abs(deleted-mu)),a['largest_leave_one_out_change']);assert str(names[np.argmax(abs(deleted-mu))])==a['most_influential_race'];assert G==115
  close([np.nanmean(d) for d in deltas],observed['seed_mean_differences'])
  for year in data.YEARS:close(v[np.char.startswith(race,str(year)+'-')].mean(),observed['by_season'][str(year)])
  comparisons[arm]=dict(mean=float(mu),se=se,races=G,confidence_intervals_verified=True,leave_one_out_verified=True)
 result=dict(outcome='SUPPLEMENT_PASS_PENDING_CLAIMS',prediction_checkpoints_independently_reproduced=samples,training_preprocessing=preprocess,comparisons=comparisons)
 Path(__file__).with_name('RESULT_SUPPLEMENT_AUDIT.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result,indent=2))
if __name__=='__main__':main()
