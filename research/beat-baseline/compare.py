"""Train every candidate on earlier seasons and save its hazards for 2021 to 2024.

Usage: compare.py checkpoints.parquet OUT_DIR [season ...]   (2025 is dropped on load)
"""
import sys, time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import numpy as np, pandas as pd
import models as M, score as S

FOLDS = (2021, 2022, 2023, 2024)
CANDIDATES = {
    "B0": lambda: M.B0(), "H1": lambda: M.H1(), "logit": lambda: M.Logit(), "forest": lambda: M.Forest(),
    "boost": lambda: M.Boost(M.RICH, 300, 2, 300000, feature_fraction=.3, **M.CALM),
    "boost_xt": lambda: M.Boost(M.SLIM, 600, 2, 300000, feature_fraction=.3, extra_trees=True, **M.CALM),
    "net": lambda: M.Net(),
}


def run(job):
    name, year, path, out = job
    import torch; torch.set_num_threads(1)
    f = pd.read_parquet(path); f = f[f.season < 2025]
    tr, va = f[f.season < year].reset_index(drop=True), f[f.season == year].reset_index(drop=True)
    t = time.time(); m = CANDIDATES[name]().fit(tr); h = m.hazard(va)
    np.savez(Path(out) / f"{name}-{year}.npz", h=h, q=m.q)
    ll, soon = S.score(va, M.to_pmf(va, h, m.q)); s = S.summary(va, ll, soon)
    return f"{name:9s} {year} ll {s['logloss']:.4f} brier {s['brier3']:.4f} ap {s['ap3']:.3f} {time.time() - t:.0f}s"


if __name__ == "__main__":
    path, out = sys.argv[1:3]; Path(out).mkdir(exist_ok=True, parents=True)
    todo = [(n, y, path, out) for n in CANDIDATES for y in ([int(v) for v in sys.argv[3:]] or FOLDS)]
    with ProcessPoolExecutor(4) as pool:
        for line in pool.map(run, todo):
            print(line, flush=True)
