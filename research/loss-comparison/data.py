"""Hash-bound, outcome-separated data access for the registered loss comparison.

Only pre-2026 canonical races are admitted. Building features never reads labels.
Training and validation label access are explicit, ledgered operations. Validation
requires a race seal covering all registered arms and seeds before any target read.
"""
from __future__ import annotations
import argparse
import datetime as dt
import fcntl
import gzip
import hashlib
import io
import json
import os
from pathlib import Path
import tempfile
import zipfile
import numpy as np

REPO = Path(__file__).resolve().parents[2]
WORKSPACE = REPO.parent
DEFAULT_CACHE = WORKSPACE / 'loss-comparison-data'
EVIDENCE = WORKSPACE / 'evidence'
CANONICAL = 'F1_Expanded_Canonical_Dataset_53.zip'
FEATURES = 'F1_Race_Context_Feature_Evidence_57.zip'
REFERENCE = 'F1_Hypothesis_H1_Evidence_59.zip'
FIELDS = ('last_lap', 'best_lap', 'pace_delta', 'position', 'gap', 'interval')
COMPOUNDS = ('SOFT', 'MEDIUM', 'HARD', 'INTERMEDIATE', 'WET', 'OTHER')
MAX_REGIONS = 128
NONE_INDEX = 128
FEATURE_NAMES = ('progress', 'future_offset_at_checkpoint', 'candidate_position_at_checkpoint',
    'inverse_scheduled_laps', 'tyre_age_fraction', 'tyre_missing') + tuple('tyre_'+c for c in COMPOUNDS) + tuple(v for f in FIELDS for v in (f, f+'_missing'))
YEARS = (2019, 2020, 2021, 2023, 2024, 2025)
ARMS = ('DIRECT_LOG','BRIER','DISTANCE','BLEND','CONDITIONAL_LOG','EVENT_WEIGHT_LOG')
SEEDS = (5702026,5702027,5702028)


def sha(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as f:
        for block in iter(lambda: f.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def digest_bytes(payload):
    return hashlib.sha256(payload).hexdigest()


def read_json(path):
    return json.loads(Path(path).read_text())


def atomic_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=path.name+'.')
    with os.fdopen(fd, 'w') as f:
        json.dump(value, f, sort_keys=True, separators=(',', ':'))
        f.flush(); os.fsync(f.fileno())
    os.replace(tmp, path)


def require_race(race):
    if not isinstance(race, dict) or race.get('season', 2026) >= 2026:
        raise ValueError('Only explicitly admitted pre-2026 race metadata may be read')
    if race['season'] < 2018 or not 1 <= race['round'] <= 30:
        raise ValueError('Invalid admitted race')
    if not str(race.get('date', '')).startswith(str(race['season'])+'-'):
        raise ValueError('Race date mismatch')
    return f"{race['season']}-{race['round']:02d}"


def race_id(race):
    require_race(race)
    return f"{race['season']}-R{race['round']}-R"


def resolve_race(cache, race):
    partition = read_json(Path(cache)/'partition.json')['partition']
    if isinstance(race, str):
        matches = [r for r in partition if require_race(r) == race or race_id(r) == race]
        if len(matches) != 1: raise ValueError('Unknown or protected race identifier')
        return matches[0]
    require_race(race)
    if race not in partition: raise ValueError('Race outside frozen admitted partition')
    return race


def append_ledger(cache, record):
    path = Path(cache)/'actual-reads.jsonl'
    record = dict(record, timestamp=dt.datetime.now(dt.timezone.utc).isoformat())
    with path.open('a') as f:
        fcntl.flock(f.fileno(), fcntl.LOCK_EX)
        f.write(json.dumps(record, sort_keys=True, separators=(',', ':'))+'\n')
        f.flush(); os.fsync(f.fileno())
        fcntl.flock(f.fileno(), fcntl.LOCK_UN)


def archive_json(z, name, expected=None):
    payload = z.read(name)
    if expected is not None and digest_bytes(payload) != expected:
        raise ValueError('Saved archive member hash mismatch: '+name)
    if name.endswith('.gz'):
        with gzip.GzipFile(fileobj=io.BytesIO(payload)) as f:
            value = json.load(f)
    else:
        value = json.loads(payload)
    return value, digest_bytes(payload)


def verify_archive(path, expected):
    got = sha(path)
    if got != expected: raise ValueError('Parent archive hash mismatch: '+path.name)
    return got


def encode_h1_at_checkpoint(cp, feature):
    """Exactly H1_PERCENT design(row, h=0), without target access."""
    g = cp['grid']; lap, n = g['L'], g['N_T']
    if n <= 0 or not 1 <= g['K_T'] <= MAX_REGIONS:
        raise ValueError('Unsupported canonical grid')
    if g['K_T'] != max(1, n-lap): raise ValueError('Canonical grid mismatch')
    tyre = cp['tyre']; missing = 'fallback' in tyre
    values = [lap/n, 0., lap/n, 1/n,
        -1. if missing else tyre['age']/n, float(missing)]
    values += [float(not missing and tyre['compound'] == c) for c in COMPOUNDS]
    for field in FIELDS:
        v = feature['values'][field]
        values += [-1. if v is None else v, float(v is None)]
    if len(values) != 24 or not np.isfinite(values).all(): raise ValueError('Invalid feature encoding')
    return values


def _save_npz(path, **arrays):
    # Write through a handle so numpy does not silently append another suffix.
    path = Path(path); fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=path.name+'.')
    with os.fdopen(fd, 'wb') as f:
        np.savez_compressed(f, **arrays)
        f.flush(); os.fsync(f.fileno())
    os.replace(tmp, path)


def build_features(cache=DEFAULT_CACHE, evidence=EVIDENCE):
    cache, evidence = Path(cache), Path(evidence)
    index = read_json(WORKSPACE/'F1_Stint_Yellow_65_Evidence_Index.json')
    expected = {r['name']: r['sha256'] for r in index['parents']['original_archives']}
    hashes = {name: verify_archive(evidence/name, expected[name]) for name in (CANONICAL, FEATURES)}
    cache.mkdir(parents=True, exist_ok=True)
    code_hash = sha(__file__)
    with zipfile.ZipFile(evidence/FEATURES) as fz, zipfile.ZipFile(evidence/CANONICAL) as cz:
        audit, audit_hash = archive_json(fz, 'research/race-context/features/audit.json')
        partition = [r['race'] for r in audit['results']]
        for race in partition: require_race(race)
        if len(partition) != 133 or partition != sorted(partition, key=lambda r:r['date']):
            raise ValueError('Unexpected admitted partition')
        results = []
        for evidence_row in audit['results']:
            race = evidence_row['race']; rid = require_race(race)
            folder = cache/rid; folder.mkdir(exist_ok=True)
            manifest_path = REPO/'research/expanded-pre2026/dataset'/rid/'manifest.json'
            manifest_hash = sha(manifest_path)
            if manifest_hash != evidence_row['parent_manifest_hash']:
                raise ValueError('Feature parent manifest mismatch: '+rid)
            manifest = read_json(manifest_path)
            if {k:manifest['race'].get(k) for k in race} != race: raise ValueError('Manifest core race identity mismatch')
            if manifest['hashes']['observations.json.xz'] != evidence_row['observations_hash'] or manifest['hashes']['source.json.gz'] != evidence_row['source_hash']:
                raise ValueError('Feature source binding mismatch')
            features, feature_hash = archive_json(fz, f'research/race-context/features/{rid}.json.gz', evidence_row['features_hash'])
            checkpoints, cp_hash = archive_json(cz, f'research/expanded-pre2026/dataset/{rid}/checkpoints.json.gz', manifest['hashes']['checkpoints.json.gz'])
            by_key = {tuple(f['key']): f for f in features}
            if len(by_key) != len(features): raise ValueError('Duplicate feature key')
            attempted = []; eligible = []
            seen = set()
            for cp in checkpoints:
                key = tuple(cp['key'])
                if key in seen or key[0] != race_id(race): raise ValueError('Checkpoint key mismatch')
                seen.add(key)
                for required in ('key', 'observation_ref'): 
                    if required not in cp: raise ValueError('Incomplete checkpoint')
                feature = by_key.get(key)
                if cp['observation_ref'] is not None:
                    if feature is None or feature['observation_ref'] != cp['observation_ref']:
                        raise ValueError('Feature/observation mismatch')
                ok = cp.get('eligibility') == 'ELIGIBLE' and 'episode_ref' in cp and 'grid' in cp and cp['observation_ref'] is not None
                record = {k: cp.get(k) for k in ('key','observation_ref','attempt_status','eligibility','reason_codes','grid_failure')}
                record['feature_row'] = len(eligible) if ok else -1
                if ok:
                    eligible.append((cp, encode_h1_at_checkpoint(cp, feature)))
                attempted.append(record)
            arrays = dict(
                x=np.asarray([v for _,v in eligible], dtype=np.float32),
                K=np.asarray([c['grid']['K_T'] for c,_ in eligible], dtype=np.int16),
                L=np.asarray([c['grid']['L'] for c,_ in eligible], dtype=np.int16),
                N=np.asarray([c['grid']['N_T'] for c,_ in eligible], dtype=np.int16),
                key=np.asarray([c['key'] for c,_ in eligible], dtype='U32'),
                observation_ref=np.asarray([c['observation_ref'] for c,_ in eligible], dtype='U64'),
                episode_ref=np.asarray([c['episode_ref'] for c,_ in eligible], dtype='U64'),
                initialization_ref=np.asarray([c['initialization_run_ref'] for c,_ in eligible], dtype='U64'),
                compound=np.asarray([c['tyre'].get('compound','UNKNOWN') for c,_ in eligible], dtype='U16'),
                age=np.asarray([c['tyre'].get('age',np.nan) for c,_ in eligible], dtype=np.float32),
            )
            summary = dict(race=race, attempts=len(attempted), eligible=len(eligible), max_K=int(arrays['K'].max()) if eligible else 0,
                parent_archive_hashes=hashes, manifest_sha256=manifest_hash, checkpoints_sha256=cp_hash,
                features_sha256=feature_hash, raw_labels_sha256=manifest['hashes']['labels.json.gz'],
                code_sha256=code_hash, feature_names=list(FEATURE_NAMES), target_episode_version='tyre-service-entry/v1')
            seal_path = folder/'features-seal.json'
            if seal_path.exists():
                old = read_json(seal_path)
                if old['source'] != summary or sha(folder/'features.npz') != old['features_sha256'] or sha(folder/'attempts.json.gz') != old['attempts_sha256']:
                    raise ValueError('Changed completed feature cache: '+rid)
            else:
                _save_npz(folder/'features.npz', **arrays)
                with gzip.open(folder/'attempts.json.gz', 'wt') as f: json.dump(attempted, f, sort_keys=True, separators=(',',':'))
                atomic_json(seal_path, dict(source=summary, features_sha256=sha(folder/'features.npz'), attempts_sha256=sha(folder/'attempts.json.gz')))
            results.append(summary)
            print(f'Features {len(results)}/133 {rid}: {len(eligible)}/{len(attempted)}', flush=True)
        val = [r for r in results if r['race']['season'] in YEARS]
        total = dict(attempts=sum(r['attempts'] for r in val), eligible=sum(r['eligible'] for r in val), max_K=max(r['max_K'] for r in results))
        if total['attempts'] != 130836 or total['eligible'] != 122816:
            raise ValueError('Reference forecast population mismatch: '+str(total))
        identity = dict(partition=partition, sources=hashes, feature_audit_sha256=audit_hash, code_sha256=code_hash, totals=total, results=results)
        dest = cache/'partition.json'
        if dest.exists() and read_json(dest) != identity: raise ValueError('Dataset identity changed')
        if not dest.exists(): atomic_json(dest, identity)
        atomic_json(cache/'feature-build-complete.json', dict(partition_sha256=sha(dest), features_seals={require_race(r):sha(cache/require_race(r)/'features-seal.json') for r in partition}, target_payloads_opened=False))
        return identity


def require_complete_features(cache):
    """Verify the final all-race feature seal before any target access."""
    cache = Path(cache)
    complete = read_json(cache/'feature-build-complete.json')
    partition_path = cache/'partition.json'
    if complete.get('partition_sha256') != sha(partition_path) or complete.get('target_payloads_opened') is not False:
        raise ValueError('Incomplete or changed global feature build')
    partition = read_json(partition_path)['partition']
    names = [require_race(r) for r in partition]
    if len(names) != 133 or len(set(names)) != 133 or set(complete.get('features_seals',{})) != set(names):
        raise ValueError('Global feature build must cover all 133 admitted races')
    for rid in names:
        if sha(cache/rid/'features-seal.json') != complete['features_seals'][rid]:
            raise ValueError('Global feature seal changed: '+rid)
    return complete


def load_features(cache, races):
    cache = Path(cache); outputs = []
    for arg in races:
        race = resolve_race(cache, arg); folder = cache/require_race(race)
        seal = read_json(folder/'features-seal.json')
        if sha(folder/'features.npz') != seal['features_sha256']: raise ValueError('Feature cache modified')
        with np.load(folder/'features.npz', allow_pickle=False) as f:
            outputs.append({k:f[k].copy() for k in f.files})
    if not outputs: raise ValueError('Empty race selection')
    return {k:np.concatenate([v[k] for v in outputs]) for k in outputs[0]}


def _validate_forecast_seal(cache, race, path, arms, seeds):
    if path is None: raise ValueError('Validation labels require the all-arm forecast seal')
    path = Path(path)
    seal = read_json(path)
    if seal.get('race_id') != race_id(race): raise ValueError('Forecast seal race mismatch')
    if set(arms) != set(ARMS) or set(seeds) != set(SEEDS):
        raise ValueError('Unregistered validation arm or seed set')
    expected = {(str(a),int(s)) for a in ARMS for s in SEEDS}
    feature_seal = read_json(Path(cache)/require_race(race)/'features-seal.json')
    if seal.get('features_sha256') != feature_seal['features_sha256']:
        raise ValueError('Forecast seal feature binding mismatch')
    records = seal.get('entries', [])
    if len(expected) != 18 or len(records) != len(expected) or {(str(r['arm']),int(r['seed'])) for r in records} != expected:
        raise ValueError('All 18 registered arm/seed forecasts must be sealed before labels')
    refs = []
    for r in records:
        paths = [k for k in ('forecast_path', 'failure_path') if k in r]
        if len(paths) != 1: raise ValueError('Require exactly one forecast or declared failure path')
        source_key = paths[0]
        f = Path(r[source_key])
        if not f.is_absolute(): f = path.parent/f
        if sha(f) != r['sha256']: raise ValueError('Forecast seal payload mismatch')
        refs.append(dict(arm=str(r['arm']),seed=int(r['seed']),kind=source_key,path=str(f.resolve()),sha256=r['sha256']))
    return dict(path=str(path.resolve()),sha256=sha(path),features_sha256=seal['features_sha256'],entries=refs)



def load_labels(cache, race, *, purpose, fold, cutoff, forecast_seal=None, arms=None, seeds=None, evidence=EVIDENCE):
    """Ledgered target access; TRAIN needs an earlier race, VALIDATE all forecasts."""
    cache = Path(cache)
    require_complete_features(cache)
    race = resolve_race(cache, race); rid = require_race(race)
    if int(fold) not in YEARS or not str(cutoff).startswith(str(fold)+'-'):
        raise ValueError('Unregistered chronological fold')
    expected_cutoff = min(r['date'] for r in read_json(cache/'partition.json')['partition'] if r['season']==int(fold))
    if cutoff != expected_cutoff: raise ValueError('Cutoff must equal the first admitted validation race date')
    seal_ref = None
    if purpose == 'TRAIN':
        if not race['date'] < cutoff: raise ValueError('Training outcome is not earlier than cutoff')
    elif purpose == 'VALIDATE':
        if race['season'] != int(fold) or race['date'] < cutoff: raise ValueError('Validation race outside fold')
        if arms is None or seeds is None: raise ValueError('Registered arms/seeds required')
        seal_ref = _validate_forecast_seal(cache, race, forecast_seal, arms, seeds)
    else: raise ValueError('Unknown target opening purpose')
    folder = cache/rid; feature_seal = read_json(folder/'features-seal.json')
    f = load_features(cache, [race]); dest = folder/'labels.npz'; meta = folder/'labels-seal.json'
    with (folder/'labels.lock').open('a') as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        materialized = meta.exists()
        append_ledger(cache, dict(operation='LOAD_CACHED_LABELS' if materialized else 'OPEN_RAW_LABELS',race=race,purpose=purpose,fold=int(fold),cutoff=cutoff,
            features_seal_sha256=sha(folder/'features-seal.json'),forecast_seal=seal_ref))
        if not materialized:
            with zipfile.ZipFile(Path(evidence)/CANONICAL) as z:
                labels, raw_hash = archive_json(z, f'research/expanded-pre2026/dataset/{rid}/labels.json.gz', feature_seal['source']['raw_labels_sha256'])
            lookup = {tuple(l['key']): l for l in labels}
            if len(lookup) != len(labels): raise ValueError('Duplicate target keys')
            js=[]; kinds=[]; y3=[]; events=[]; groups=[]; lo=[]; hi=[]; in_laps=[]
            for i,key_arr in enumerate(f['key']):
                key=(str(key_arr[0]),str(key_arr[1]),int(key_arr[2])); label=lookup.get(key)
                if label is None: raise ValueError('Eligible checkpoint lacks a target record')
                if label['observation_ref'] != f['observation_ref'][i] or label.get('episode_ref') != f['episode_ref'][i] or label.get('initialization_run_ref') != f['initialization_ref'][i] or label.get('target_episode_key') != [str(f['observation_ref'][i]),'tyre-service-entry/v1']:
                    raise ValueError('Target/observation identity mismatch')
                out=label['outcome']; kind=out['kind']; k=int(f['K'][i]); event=label.get('event_ref') or ''
                a=b=-1
                if kind == 'REALIZED_REGION':
                    j=int(out['j']); a=b=j
                    if not 0<=j<k: raise ValueError('Target outside canonical region grid')
                    y=int(j<min(3,k))
                elif kind == 'REALIZED_NO_EVENT': j=-1; y=0
                elif kind == 'REALIZED_REGION_SET':
                    a,b=int(out['a']),int(out['b']);j=-3
                    if not 0<=a<=b<k: raise ValueError('Invalid bounded target set')
                    y=1 if b<min(3,k) else 0 if a>=min(3,k) else -1
                else: j=-2; y=-1
                js.append(j); kinds.append(kind); y3.append(y); events.append(event)
                groups.append(event if event else ('NOEVENT|'+key[0]+'|'+key[1] if j==-1 else 'UNKNOWN|'+str(f['observation_ref'][i])))
                lo.append(a);hi.append(b);in_laps.append(int(out['in_lap']) if out.get('in_lap') is not None else -1)
            j=np.asarray(js,dtype=np.int16)
            _save_npz(dest,index=np.arange(len(j),dtype=np.int32),key=f['key'],observation_ref=f['observation_ref'],in_lap=np.asarray(in_laps,dtype=np.int16),j=j,known=(j!=-2),exact=(j>=-1),y3=np.asarray(y3,dtype=np.int8),event_ref=np.asarray(events,dtype='U64'),group=np.asarray(groups,dtype='U160'),kind=np.asarray(kinds,dtype='U40'),a=np.asarray(lo,dtype=np.int16),b=np.asarray(hi,dtype=np.int16))
            atomic_json(meta,dict(raw_labels_sha256=raw_hash,features_sha256=feature_seal['features_sha256'],labels_sha256=sha(dest),eligible=len(j),known=int((j!=-2).sum()),exact=int((j>=-1).sum()),interval=int((j==-3).sum())))
        binding=read_json(meta)
        if binding['features_sha256']!=feature_seal['features_sha256'] or sha(dest)!=binding['labels_sha256']:
            raise ValueError('Target cache changed')
        with np.load(dest,allow_pickle=False) as z: result={k:z[k].copy() for k in z.files}
        fcntl.flock(lock.fileno(),fcntl.LOCK_UN)
    return result


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--cache',type=Path,default=DEFAULT_CACHE);parser.add_argument('--evidence',type=Path,default=EVIDENCE)
    args=parser.parse_args();build_features(args.cache,args.evidence)

if __name__=='__main__': main()
