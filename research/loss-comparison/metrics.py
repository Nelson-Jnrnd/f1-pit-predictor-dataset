"""Registered outcome-gated metrics; never fits or selects a warning threshold."""
from __future__ import annotations
from collections import defaultdict
import gzip
import hashlib
import json
import math
from pathlib import Path
import sys

import numpy as np
from sklearn.metrics import average_precision_score
import data
import loss_brier
import loss_distance

THRESHOLD = .23
REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
from pipeline.comparison import uncertainty


def _ratio(a, b):
    return float(a / b) if b else None


def _finite_mean(values):
    x = np.asarray(values, dtype=float)
    return float(x[np.isfinite(x)].mean()) if np.isfinite(x).any() else None


def _read_npz(path):
    with np.load(path, allow_pickle=False) as f:
        return {k: f[k].copy() for k in f.files}


def checkpoint_metrics(p, features, labels):
    """Bind canonical forecasts to their admitted outcomes without guessing gaps."""
    p = np.asarray(p, dtype=float)
    K = np.asarray(features['K'], dtype=int)
    n = len(K)
    if p.shape != (n, 129):
        raise ValueError('Forecast shape mismatch')
    valid = np.arange(129)[None, :] < K[:, None]
    valid[:, 128] = True
    finite = np.isfinite(p).all(axis=1)
    if np.any(finite & (~np.isclose(p.sum(axis=1), 1., atol=1e-12, rtol=0))):
        raise ValueError('Forecast probability sum mismatch')
    if np.any(np.where(valid & finite[:, None], p < 0, False)) or np.any(np.where(~valid & finite[:, None], p != 0, False)):
        raise ValueError('Invalid canonical probability or padding')
    j = np.asarray(labels['j'], dtype=int)
    y3 = np.asarray(labels['y3'], dtype=int)
    if j.shape != (n,) or y3.shape != (n,):
        raise ValueError('Outcome shape mismatch')
    known = np.asarray(labels['known'], dtype=bool)
    exact = np.asarray(labels['exact'], dtype=bool)
    loss = np.full(n, np.nan)
    full_brier = loss.copy(); distance = loss.copy(); noevent_brier = loss.copy()
    exact_scored = exact & finite
    if exact_scored.any():
        y = np.where(j[exact_scored] == -1, 128, j[exact_scored])
        loss[exact_scored] = -np.log(p[exact_scored, y])
        full_brier[exact_scored] = loss_brier.loss_and_grad(p[exact_scored], y, K[exact_scored])[0]
        distance[exact_scored] = loss_distance.loss_and_grad(p[exact_scored], y, K[exact_scored])[0]
    # A bounded observed timing set has a known likelihood, not a made-up point.
    for i in np.flatnonzero((j == -3) & finite):
        loss[i] = -math.log(float(p[i, int(labels['a'][i]):int(labels['b'][i])+1].sum()))
    noevent_brier[known & finite] = (p[known & finite, 128] - (j[known & finite] == -1)) ** 2
    psoon = np.where(np.arange(128)[None, :] < np.minimum(K, 3)[:, None], p[:, :128], 0.).sum(axis=1)
    near_brier = np.full(n, np.nan)
    binary = (y3 >= 0) & finite
    near_brier[binary] = (psoon[binary] - y3[binary]) ** 2
    in_lap = np.asarray(labels.get('in_lap', np.full(n, -1)), dtype=int)
    return dict(key=features['key'], K=K, L=np.asarray(features['L']), N=np.asarray(features['N']),
        j=j, known=known, exact=exact, y3=y3, event_ref=labels['event_ref'],
        in_lap=in_lap, group=labels['group'], forecast_available=finite,
        log_loss=loss, full_brier=full_brier, distance=distance, noevent_brier=noevent_brier,
        psoon=psoon, q=p[:, 128], stop_soon_brier=near_brier)


def probability_groups(probabilities, outcomes):
    p, y = np.asarray(probabilities), np.asarray(outcomes)
    use = np.isfinite(p) & np.isfinite(y) & (y >= 0)
    order = np.flatnonzero(use)[np.argsort(p[use], kind='stable')]
    return [dict(n=len(z), predicted=float(p[z].mean()), observed=float(y[z].mean()))
            for z in np.array_split(order, 10) if len(z)]


def warning_metrics(rows):
    """Checkpoint, distinct-event and consecutive-flag episode diagnostics."""
    p = rows['psoon']; y = rows['y3']; finite = np.isfinite(p)
    use = finite & (y >= 0); alert = finite & (p >= THRESHOLD)
    tp = int(np.sum(use & alert & (y == 1))); fp = int(np.sum(use & alert & (y == 0)))
    fn = int(np.sum(use & ~alert & (y == 1))); tn = int(np.sum(use & ~alert & (y == 0)))
    positive_events = defaultdict(list)
    for i in range(len(p)):
        if rows['event_ref'][i] and y[i] == 1:
            positive_events[str(rows['event_ref'][i])].append(i)
    detected = 0; repeated = 0; leads = []; unknown_lead = 0
    for indices in positive_events.values():
        hits = [i for i in indices if alert[i]]
        if hits:
            detected += 1; repeated += len(hits)-1
            available = [int(rows['in_lap'][i])-int(rows['L'][i]) for i in hits if rows['in_lap'][i] >= 0]
            if available: leads.append(max(available))
            else: unknown_lead += 1
    events = set(str(v) for v in rows['event_ref'] if v)
    episode_counts = dict(total=0, useful=0, false=0, unresolved=0, mixed=0)
    lengths = []
    # Every eligible driver-race remains in the denominator, even with no flag.
    driver_races = defaultdict(list)
    for i, key in enumerate(rows['key']): driver_races[(str(key[0]), str(key[1]))].append(i)
    def finish(indices):
        if not indices: return
        episode_counts['total'] += 1; lengths.append(len(indices))
        ys = y[indices]
        if np.any(ys == 1): episode_counts['useful'] += 1
        elif np.any(ys < 0): episode_counts['unresolved'] += 1
        else: episode_counts['false'] += 1
        if np.any(ys == 1) and np.any(ys == 0): episode_counts['mixed'] += 1
    for indices in driver_races.values():
        active = []; previous = None
        for i in sorted(indices, key=lambda z:int(rows['L'][z])):
            lap = int(rows['L'][i])
            if not alert[i] or (previous is not None and lap != previous+1):
                finish(active); active = []
            if alert[i]: active.append(i)
            previous = lap
        finish(active)
    episode_counts.update(false_per_eligible_driver_race=_ratio(episode_counts['false'], len(driver_races)),
        mean_length=float(np.mean(lengths)) if lengths else None, max_length=max(lengths) if lengths else 0)
    ap = float(average_precision_score(y[use], p[use])) if np.any(y[use] == 1) else None
    return dict(threshold=THRESHOLD, checkpoint=dict(n=int(use.sum()), TP=tp, FP=fp, FN=fn, TN=tn,
        precision=_ratio(tp,tp+fp), recall=_ratio(tp,tp+fn), f1=_ratio(2*tp,2*tp+fp+fn),
        unknown_outcomes=int(np.sum(y < 0)), missing_forecast_known=int(np.sum((y >= 0) & ~finite)),
        average_precision=ap), distinct_stops=dict(identified=len(events), with_known_horizon=len(positive_events),
        detected=detected, detection_rate=_ratio(detected,len(positive_events)), repeated_correct_flags=repeated,
        first_useful_lead_in_laps=dict(n=len(leads), unavailable=unknown_lead,
            median=float(np.median(leads)) if leads else None, mean=float(np.mean(leads)) if leads else None,
            min=min(leads) if leads else None, max=max(leads) if leads else None)),
        episodes=episode_counts, eligible_driver_races=len(driver_races))


def concatenate(rows):
    if not rows: raise ValueError('Empty metrics collection')
    return {k:np.concatenate([r[k] for r in rows]) for k in rows[0]}


def summarize(rows):
    result = dict(eligible=len(rows['K']), forecasts=int(rows['forecast_available'].sum()),
        known_timing=int(rows['known'].sum()), scored=int(np.isfinite(rows['log_loss']).sum()),
        exact_score_cohort=int(np.isfinite(rows['full_brier']).sum()),
        unknown_timing=int(np.sum(~rows['known'])), bounded_timing=int(np.sum(rows['j'] == -3)),
        mean_log_loss=_finite_mean(rows['log_loss']), full_brier=_finite_mean(rows['full_brier']),
        distance=_finite_mean(rows['distance']), stop_soon_brier=_finite_mean(rows['stop_soon_brier']),
        noevent_brier=_finite_mean(rows['noevent_brier']), warning=warning_metrics(rows),
        psoon_groups=probability_groups(rows['psoon'], rows['y3']),
        noevent_groups=probability_groups(rows['q'], np.where(rows['known'], rows['j'] == -1, -1)))
    driver = defaultdict(list); events = defaultdict(list); races = defaultdict(list)
    for i, key in enumerate(rows['key']):
        if np.isfinite(rows['log_loss'][i]):
            value = float(rows['log_loss'][i]); driver[(str(key[0]),str(key[1]))].append(value)
            events[str(rows['group'][i])].append(value); races[str(key[0])].append(value)
    result['driver_race_balanced_log_loss'] = float(np.mean([np.mean(z) for z in driver.values()])) if driver else None
    result['event_group_balanced_log_loss'] = float(np.mean([np.mean(z) for z in events.values()])) if events else None
    result['by_race_log_loss'] = {k:dict(n=len(v),mean=float(np.mean(v))) for k,v in races.items()}
    return result


def _read_reference(cache, year, race, features, labels):
    """Read exposed saved H1 forecasts, with source hashes and exact identities."""
    root = data.EVIDENCE/'unpacked/F1_Hypothesis_H1_Evidence_59/research/hypotheses/evaluation/H1_PERCENT'/str(year)
    complete = data.read_json(root/'complete.json')
    name = 'predictions-R'+str(race['round'])+'.json.gz'; path = root/name
    if data.sha(path) != complete['files'][name]: raise ValueError('H1 reference payload changed')
    data.append_ledger(cache, dict(operation='READ_EXPOSED_H1_REFERENCE', purpose='CLOSED_REFERENCE_DIAGNOSTIC',
        fold=year,race=race,predictions_sha256=data.sha(path),reference_complete_sha256=data.sha(root/'complete.json')))
    score_path=root/'scores.json.gz'
    if data.sha(score_path)!=complete['files']['scores.json.gz']:raise ValueError('H1 saved scores changed')
    with gzip.open(score_path,'rt') as f: scores=json.load(f)
    scores={tuple(str(v) for v in r['key']):r for r in scores}
    with gzip.open(path,'rt') as f: saved = json.load(f)
    by_key = {tuple(str(v) for v in r['key']):r for r in saved if 'snapshot' in r}
    expected = {tuple(str(v) for v in r) for r in features['key']}
    if set(by_key) != expected: raise ValueError('H1 eligible forecast cohort differs')
    p = np.zeros((len(expected),129))
    for i, key in enumerate(features['key']):
        r = by_key[tuple(str(v) for v in key)]; snap = r['snapshot']; d = snap['distribution']; g = d['region_grid']
        if (g['K_T'],g['L'],g['N_T']) != (int(features['K'][i]),int(features['L'][i]),int(features['N'][i])):
            raise ValueError('H1 grid differs from current feature grid')
        if any(r.get(a) != str(features[b][i]) for a,b in [('observation_ref','observation_ref'),('episode_ref','episode_ref'),('initialization_run_ref','initialization_ref')]):
            raise ValueError('H1 observation/episode/initialization mismatch')
        if snap['target_episode_key'] != [str(features['observation_ref'][i]),'tyre-service-entry/v1']:
            raise ValueError('H1 target identity mismatch')
        k=int(features['K'][i]);p[i,:k]=d['event_region_probabilities'];p[i,128]=d['terminal_no_event_probability']
        score=scores[tuple(str(v) for v in key)]
        for field in ('observation_ref','episode_ref','initialization_run_ref'):
            if score.get(field)!=r.get(field):raise ValueError('H1 score identity differs')
        if score.get('label_kind')!=str(labels['kind'][i]):raise ValueError('H1 target kind differs')
        known=int(labels['j'][i])!=-2
        if ('score' in score)!=known:raise ValueError('H1 known target cohort differs')
        if known:
            if (score.get('event_ref') or '')!=str(labels['event_ref'][i]):raise ValueError('H1 realized event identity differs')
            j=int(labels['j'][i])
            probability=p[i,128] if j==-1 else p[i,int(labels['a'][i]):int(labels['b'][i])+1].sum() if j==-3 else p[i,j]
            if not math.isclose(score['score'],-math.log(float(probability)),rel_tol=1e-11,abs_tol=1e-11):raise ValueError('H1 saved realized-region score differs')
            if int(score['y3'])!=int(labels['y3'][i]) or bool(score['ynone'])!=(j==-1):raise ValueError('H1 warning target differs')
    return p


def score_fold(output, cache, year):
    """Seal all arms for each race before admitting its outcomes, then score."""
    import run
    output, cache = Path(output), Path(cache)
    run.gate(output, cache); spec = run.fold_spec(cache, year)
    folder=output/str(year); dest=folder/'metrics'; dest.mkdir(exist_ok=True)
    final=dest/'complete.json'
    if final.exists():
        old=data.read_json(final)
        if old['freeze_sha256'] != data.sha(output/'FREEZE.json'): raise ValueError('Completed score freeze changed')
        for name,h in old['files'].items():
            if data.sha(dest/name) != h: raise ValueError('Completed score payload changed')
        return old
    collections=defaultdict(list); files={}; seals=[]; attempts=0
    for race in spec['validation']:
        seal=run.seal_race(output, cache, year, race); seals.append(data.sha(seal))
        features=data.load_features(cache,[race]); rid=data.require_race(race)
        attempts += data.read_json(cache/rid/'features-seal.json')['source']['attempts']
        sealed_entries={(e['arm'],int(e['seed'])):e for e in data.read_json(seal)['entries']}
        labels=data.load_labels(cache,race,purpose='VALIDATE',fold=year,cutoff=spec['cutoff'],
            forecast_seal=seal,arms=run.ARMS,seeds=run.SEEDS)
        for arm in run.ARMS:
            for seed in run.SEEDS:
                path=folder/arm/str(seed)/'forecasts'/f'{rid}.npz'
                entry=sealed_entries[(arm,seed)]
                if entry.get('status')!='FAILED':
                    if str(path.resolve())!=entry['forecast_path'] or data.sha(path)!=entry['sha256']:raise ValueError('Forecast differs from all-arm seal')
                    f=_read_npz(path)
                    if not np.array_equal(f['key'],features['key']) or not np.array_equal(f['observation_ref'],features['observation_ref']) or any(not np.array_equal(f[k],features[k]) for k in ('K','L','N')):
                        raise ValueError('Forecast feature identity mismatch')
                    if str(f['features_sha256']) != data.read_json(cache/rid/'features-seal.json')['features_sha256']:
                        raise ValueError('Forecast feature seal mismatch')
                    p=f['p']
                else:p=np.full((len(features['K']),129),np.nan)
                rows=checkpoint_metrics(p,features,labels);name=f'{arm}-{seed}-{rid}.npz'
                if (dest/name).exists():
                    existing=_read_npz(dest/name)
                    if set(existing)!=set(rows) or any(not np.array_equal(existing[k],v,equal_nan=True) if np.issubdtype(v.dtype,np.inexact) else not np.array_equal(existing[k],v) for k,v in rows.items()):
                        raise ValueError('Existing partial metric changed')
                else:data._save_npz(dest/name,**rows)
                files[name]=data.sha(dest/name);collections[(arm,seed)].append(rows)
        p=_read_reference(cache,year,race,features,labels);rows=checkpoint_metrics(p,features,labels)
        name=f'H1_REFERENCE-{rid}.npz'
        if (dest/name).exists():
            existing=_read_npz(dest/name)
            if set(existing)!=set(rows) or any(not np.array_equal(existing[k],v,equal_nan=True) if np.issubdtype(v.dtype,np.inexact) else not np.array_equal(existing[k],v) for k,v in rows.items()):raise ValueError('Existing H1 partial metric changed')
        else:data._save_npz(dest/name,**rows)
        files[name]=data.sha(dest/name);collections[('H1_REFERENCE',0)].append(rows)
    summaries={f'{arm}/{seed}':summarize(concatenate(rs)) for (arm,seed),rs in collections.items()}
    data.atomic_json(dest/'summary.json',dict(year=year,attempts=attempts,models=summaries))
    files['summary.json']=data.sha(dest/'summary.json')
    result=dict(year=year,freeze_sha256=data.sha(output/'FREEZE.json'),files=files,
        race_seals=seals,attempts=attempts,reference='single original saved H1 seed; descriptive, not three independent fits')
    data.atomic_json(final,result)
    return result


def aggregate(output, cache):
    """Natural-cohort summaries and race-cluster comparisons, never seed flattening."""
    import run
    output,cache=Path(output),Path(cache);run.gate(output,cache)
    collections=defaultdict(list);attempts=0
    for year in data.YEARS:
        folder=output/str(year)/'metrics';complete=data.read_json(folder/'complete.json')
        if complete['freeze_sha256']!=data.sha(output/'FREEZE.json'):raise ValueError('Fold freeze mismatch')
        attempts+=complete['attempts']
        for name,h in complete['files'].items():
            if data.sha(folder/name)!=h:raise ValueError('Fold score modified')
            if name.endswith('.npz'):
                stem=name[:-4]
                if stem.startswith('H1_REFERENCE-'):arm,seed='H1_REFERENCE',0
                else:
                    parts=stem.split('-');arm,seed=parts[0],int(parts[1])
                collections[(arm,seed)].append(_read_npz(folder/name))
    # Release per-race buffers as each combined model is assembled.
    combined={}
    for identity in list(collections):
        combined[identity]=concatenate(collections.pop(identity))
    del collections
    baseline=combined[('H1_REFERENCE',0)]
    if attempts!=130836 or len(baseline['K'])!=122816 or int(baseline['known'].sum())!=93650:
        raise ValueError('Global cohort differs from registered reference')
    if not math.isclose(_finite_mean(baseline['log_loss']),2.1614642550615435,rel_tol=1e-11,abs_tol=1e-11):raise ValueError('H1 saved overall log loss differs')
    order=np.lexsort((baseline['L'],baseline['key'][:,1],baseline['key'][:,0]))
    expected=baseline['key'][order]
    sorted_rows={}
    for identity in list(combined):
        rows=combined.pop(identity)
        idx=np.lexsort((rows['L'],rows['key'][:,1],rows['key'][:,0]));r={k:v[idx] for k,v in rows.items()}
        if not np.array_equal(r['key'],expected) or not np.array_equal(r['known'],baseline['known'][order]) or not np.array_equal(r['j'],baseline['j'][order]):
            raise ValueError('Aggregate model target/cohort mismatch')
        sorted_rows[identity]=r
    comparisons={}
    for arm in run.ARMS:
        if arm=='DIRECT_LOG':continue
        deltas=[]
        for seed in run.SEEDS:
            a=sorted_rows[('DIRECT_LOG',seed)]['log_loss'];b=sorted_rows[(arm,seed)]['log_loss']
            if not np.array_equal(np.isfinite(a),baseline['known'][order]) or not np.array_equal(np.isfinite(b),baseline['known'][order]):
                comparisons[arm]=dict(complete=False,reason='Missing/failed known forecast; no reduced-cohort winner');break
            deltas.append(a-b)
        else:
            delta=np.mean(deltas,axis=0);use=baseline['known'][order]
            vals=[(str(r),float(v)) for r,v in zip(expected[use,0],delta[use])]
            comparisons[arm]=dict(complete=True,positive_favors=arm,paired_log_loss=uncertainty(vals),
                seed_mean_differences=[float(d[use].mean()) for d in deltas],
                by_season={str(y):float(delta[use & np.char.startswith(expected[:,0],str(y)+'-')].mean()) for y in data.YEARS})
    summaries={f'{a}/{s}':summarize(r) for (a,s),r in sorted_rows.items()}
    # Average scalar diagnostics from three separate runs; do not average PMFs or thresholds.
    mean_metrics={}
    scalar_names=('mean_log_loss','full_brier','distance','stop_soon_brier','noevent_brier',
        'driver_race_balanced_log_loss','event_group_balanced_log_loss')
    for arm in run.ARMS:
        ss=[summaries[f'{arm}/{seed}'] for seed in run.SEEDS]
        mean_metrics[arm]={name:float(np.mean([z[name] for z in ss])) if all(z[name] is not None for z in ss) else None for name in scalar_names}
        mean_metrics[arm]['warning_precision']=float(np.mean([z['warning']['checkpoint']['precision'] for z in ss])) if all(z['warning']['checkpoint']['precision'] is not None for z in ss) else None
        mean_metrics[arm]['warning_recall']=float(np.mean([z['warning']['checkpoint']['recall'] for z in ss])) if all(z['warning']['checkpoint']['recall'] is not None for z in ss) else None
        mean_metrics[arm]['distinct_stops_detected']=float(np.mean([z['warning']['distinct_stops']['detected'] for z in ss]))
        mean_metrics[arm]['mean_false_episodes']=float(np.mean([z['warning']['episodes']['false'] for z in ss]))
    result=dict(attempts=attempts,eligible=122816,scored=93650,models=summaries,three_seed_mean_metrics=mean_metrics,comparisons=comparisons,

        reference='H1 descriptive single saved forest; not averaged predictions',
        comparison_qualifier='Exploratory race-cluster intervals, fixed settings/three seeds, no multiplicity correction or selection uncertainty',
        no_threshold_search=True,no_promotion=True)
    path=output/'SUMMARY.json'
    if path.exists() and data.read_json(path)!=result:raise ValueError('Completed aggregate changed')
    if not path.exists():data.atomic_json(path,result)
    return result
