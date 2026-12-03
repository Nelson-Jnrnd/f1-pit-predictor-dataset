from pathlib import Path
import json,csv,sys,hashlib
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import data
D=Path('/workspace/scratch/ec8a6744a06b/loss-comparison-delivery');O=Path('/workspace/scratch/ec8a6744a06b/loss-comparison-run');C=data.DEFAULT_CACHE
read=lambda p:json.loads(p.read_text())
S=read(O/'SUMMARY.json');V=read(D/'display.json');st=V['story'];co=st['context'];assert co['completed_lap']==14 and co['K']==43 and co['scheduled_laps']==57
with np.load(C/'2024-01/features.npz') as z:f={k:z[k] for k in z.files}
mask=f['key'][:,1]=='1';ix=np.flatnonzero(mask);i=next(i for i in ix if f['L'][i]==14)
assert co['compound']==str(f['compound'][i]);assert co['reported_tyre_age']==float(f['age'][i]);assert co['position']==1.;assert abs(co['last_lap_seconds']-97.028)<1e-4
assert f['x'][i,data.FEATURE_NAMES.index('gap_missing')]==1 and f['x'][i,data.FEATURE_NAMES.index('interval_missing')]==1
assert st['future_labels']==[str(x) for x in range(15,57)]+['57+','No further stop'];assert st['laps']==list(f['L'][ix]);assert st['unavailable_checkpoints']==[57]
with np.load(C/'2024-01/labels.npz') as z:y={k:z[k] for k in z.files}
assert sorted(set(int(v) for v in y['in_lap'][ix] if v>=0))==st['observed_entries']==[17,37]
assert np.array_equal(st['known_y3'],y['y3'][ix]);assert np.array_equal(st['observed_in_lap'],y['in_lap'][ix])
for row in V['rows']:
 arm=row['arm'];seeds=[5702026,5702027,5702028] if arm!='H1_REFERENCE' else [0];runs=[S['models'][f'{arm}/{seed}'] for seed in seeds]
 for name,field in [('log_loss','mean_log_loss'),('full_brier','full_brier'),('distance','distance'),('noevent_brier','noevent_brier'),('soon_brier','stop_soon_brier')]:assert np.isclose(row[name],np.mean([r[field] for r in runs]),rtol=0,atol=1e-12)
 for name,kind,field in [('precision','checkpoint','precision'),('recall','checkpoint','recall'),('TP','checkpoint','TP'),('FP','checkpoint','FP'),('FN','checkpoint','FN'),('TN','checkpoint','TN'),('stops','distinct_stops','detected'),('stop_rate','distinct_stops','detection_rate'),('false_episodes','episodes','false'),('unresolved_episodes','episodes','unresolved'),('useful_episodes','episodes','useful'),('mixed_episodes','episodes','mixed'),('AP','checkpoint','average_precision')]:assert np.isclose(row[name],np.mean([r['warning'][kind][field] for r in runs]),rtol=0,atol=1e-12)
 if arm!='H1_REFERENCE':
  with np.load(O/f'2024/{arm}/5702026/forecasts/2024-01.npz') as z:p=z['p']
  np.testing.assert_allclose(st['full'][arm],list(p[i,:43])+[p[i,128]],rtol=0,atol=1e-15)
  np.testing.assert_allclose(st['traces'][arm],[p[j,:min(3,int(f['K'][j]))].sum() for j in ix],rtol=0,atol=1e-15)
 else:
  with np.load(O/'2024/metrics/H1_REFERENCE-2024-01.npz') as z:np.testing.assert_allclose(st['traces'][arm],z['psoon'][ix],rtol=0,atol=1e-15)
 assert abs(sum(st['full'][arm])-1)<1e-12
assert V['comparisons']==S['comparisons']
for year,rows in V['seasonal'].items():
 a=read(O/year/'metrics/summary.json')['models']
 for arm,value in rows.items():
  seeds=[5702026,5702027,5702028] if arm!='H1_REFERENCE' else [0]
  assert abs(value-np.mean([a[f'{arm}/{s}']['mean_log_loss'] for s in seeds]))<1e-12
with (D/'displayed_forecast_lap14.csv').open() as z:
 rows=list(csv.DictReader(z));assert len(rows)==7*44
 for r in rows:assert float(r['probability'])==st['full'][r['model']][st['future_labels'].index(r['future_outcome_display_label'])]
with (D/'displayed_warning_traces.csv').open() as z:
 rows=list(csv.DictReader(z));print('Warning CSV columns',rows[0].keys())
 for r in rows:
  # Field names are authored; verify every displayed stop-soon probability.
  lap=int(r['checkpoint_completed_lap']);model=r['model'];probkey=next(k for k in r if k in ('psoon','stop_soon_probability'))
  assert float(r[probkey])==st['traces'][model][st['laps'].index(lap)]
result={'outcome':'DISPLAY_DATA_PASS_PENDING_VISUAL_REVIEW','complete_distributions':7,'outcomes_per_distribution':44,'warning_trace_rows':len(rows),'race':'2024-R1-R','driver':'1','checkpoint':14,'observed_entries':[17,37],'input_context_verified_against_original_archived_rows':True,'summary_sha256':hashlib.sha256((O/'SUMMARY.json').read_bytes()).hexdigest()}
Path(__file__).with_name('RESULT_DISPLAY_AUDIT.json').write_text(json.dumps(result,indent=2)+'\n');print(result)
