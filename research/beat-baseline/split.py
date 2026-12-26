"""Two separate models: stops in green running, and stops under safety car, VSC or red flag.

Usage: split.py checkpoints.parquet laps.parquet OUT_DIR [season ...]
Each candidate is trained twice on earlier seasons. `green` learns only the strategic stops.
`neutral` learns only the others, in two ways:
  direct    the chance of such a stop on each future lap
  factored  the chance that the lap is neutralised, times the chance of stopping if it is
"""
import sys, time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import numpy as np, pandas as pd
import lightgbm as lgb
import models as M, score as S
from compare import CANDIDATES, FOLDS

RACE = ["sc", "vsc", "red", "yellow", "neutral_laps", "neutral_so_far", "hist_neutral", "rain", "field_wet", "running"]
CHOICE = ["compound", "stops", "just_pitted", "must_change", "position", "neutral_laps", "sc", "vsc", "red", "stint_laps",
          "field_mean_stops", "age_vs_hist", "hist_len", "cars_in_pit_window", "gap_ahead", "gap_behind", "field_stopped_3"]
SMALL = dict(objective="binary", learning_rate=.03, num_leaves=8, min_data_in_leaf=3000, lambda_l2=20., feature_fraction=.5,
             bagging_fraction=.6, bagging_freq=1, extra_trees=True, verbose=-1, num_threads=1, max_bin=127, seed=M.SEED)


def neutral_laps(laps):
    """(season, round, driver, lap) of every lap with a safety car, VSC or red flag."""
    l = laps[laps.sc | laps.vsc | laps.red]
    return set(zip(l.season, l["round"], l.driver, l.lap))


def add_kind(f, laps):
    keys = neutral_laps(laps)
    k = zip(f.season, f["round"], f.driver, f.lap + 1 + f.y)
    return f.assign(neutral_stop=[y >= 0 and v in keys for y, v in zip(f.y, k)])


class Factored:
    def fit(self, f, laps):
        rng = np.random.default_rng(M.SEED)
        idx, h, y = M.expand(f.drop(columns="counts", errors="ignore"), True)
        keys = neutral_laps(laps)
        s, r, d, lap = (f[c].to_numpy() for c in ("season", "round", "driver", "lap"))
        on = np.fromiter(((a, b, c, e) in keys for a, b, c, e in zip(s[idx], r[idx], d[idx], lap[idx] + 1 + h)), bool, len(idx))
        take = rng.choice(len(idx), min(400000, len(idx)), replace=False)
        self.a = lgb.train(SMALL, lgb.Dataset(self._x(f, idx[take], h[take], RACE), on[take]), 200)
        n = np.flatnonzero(on)
        self.b = lgb.train(SMALL, lgb.Dataset(self._x(f, idx[n], h[n], CHOICE), y[n]), 250)
        return self
    def _x(self, f, idx, h, cols):
        return M.rich_design(f, idx, h, cols)
    def hazard(self, f):
        idx, h, _ = M.expand(f, False)
        return self.a.predict(self._x(f, idx, h, RACE)) * self.b.predict(self._x(f, idx, h, CHOICE))


def run(job):
    name, kind, year, path, lpath, out = job
    import torch; torch.set_num_threads(1)
    t = time.time(); laps = pd.read_parquet(lpath)
    f = pd.read_parquet(path); f = f[f.season <= year]
    f = add_kind(f, laps)
    tr, va = f[f.season < year].reset_index(drop=True), f[f.season == year].reset_index(drop=True)
    if kind == "factored":
        h = Factored().fit(tr, laps[laps.season < year]).hazard(va)
    else:
        tr["counts"] = ~tr.neutral_stop if kind == "green" else tr.neutral_stop
        h = CANDIDATES[name]().fit(tr.drop(columns="neutral_stop")).hazard(va)
    np.savez(Path(out) / f"{name}-{kind}-{year}.npz", h=h)
    return f"{name} {kind} {year} {time.time() - t:.0f}s"


GREEN = ("H1", "logit", "forest", "boost", "boost_xt", "net")
if __name__ == "__main__":
    path, lpath, out = sys.argv[1:4]; Path(out).mkdir(exist_ok=True, parents=True)
    years = [int(v) for v in sys.argv[4:]] or FOLDS
    jobs = [(n, "green") for n in GREEN] + [("boost_xt", "direct"), ("lgb", "factored")]
    todo = [(n, k, y, path, lpath, out) for n, k in jobs for y in years if not (Path(out) / f"{n}-{k}-{y}.npz").exists()]
    with ProcessPoolExecutor(4) as pool:
        for line in pool.map(run, todo):
            print(line, flush=True)
