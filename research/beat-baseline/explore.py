"""Which families of inputs carry signal? Trained on earlier seasons, scored on 2021 to 2024.

2025 is never read here. Usage: explore.py checkpoints.parquet OUT.json
"""
import json, sys
from concurrent.futures import ProcessPoolExecutor
import numpy as np, pandas as pd
import models as M, score as S

FOLDS = (2021, 2022, 2023, 2024)
LIGHT = dict(num_leaves=15, min_data_in_leaf=2000, learning_rate=.05, feature_fraction=.4, num_threads=1)
f = pd.read_parquet(sys.argv[1]); f = f[f.season < 2025]
SETS = {"time": [], "full": M.RICH}
SETS |= {"time+" + g: c for g, c in M.GROUPS.items()}
SETS |= {"full-" + g: [c for c in M.RICH if c not in v] for g, v in M.GROUPS.items()}


def run(job):
    name, year = job
    tr, va = f[f.season < year].reset_index(drop=True), f[f.season == year].reset_index(drop=True)
    m = M.Boost(SETS[name], rounds=170, n_neg=250000, **LIGHT).fit(tr)
    ll, soon = S.score(va, M.to_pmf(va, m.hazard(va), m.q))
    return name, year, ll, soon


if __name__ == "__main__":
    with ProcessPoolExecutor(4) as pool:
        res = {(n, y): (ll, s) for n, y, ll, s in pool.map(run, [(n, y) for n in SETS for y in FOLDS])}
    va = pd.concat([f[f.season == y] for y in FOLDS], ignore_index=True)
    joined = {n: [np.concatenate([res[n, y][i] for y in FOLDS]) for i in (0, 1)] for n in SETS}
    out = {}
    for n, (ll, soon) in joined.items():
        ref = "time" if n.startswith("time") else "full"
        sign = 1 if ref == "time" else -1
        out[n] = S.summary(va, ll, soon) | {"vs_" + ref: S.race_interval(va, sign * (joined[ref][0] - ll))}
    json.dump(out, open(sys.argv[2], "w"), indent=1, default=float)
    for n, v in out.items():
        g = v.get("vs_time") or v.get("vs_full")
        print(f"{n:14s} ll {v['logloss']:.4f} ap {v['ap3']:.3f} diff {g['gain']:+.4f} [{g['low']:+.4f},{g['high']:+.4f}] {g['races_better']}/{g['races']}")
