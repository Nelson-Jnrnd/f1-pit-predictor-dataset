"""Chance of a tyre stop within 3 and 8 laps, for every car and lap, from the frozen blend.

Usage: forecast.py checkpoints.parquet DEV_DIR FORECASTS.parquet
DEV_DIR holds the 2021-2024 hazards written by ../beat-baseline/compare.py. Each season is
forecast by models trained on earlier seasons only. The 2025 models are fitted here and cached.
"""
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "beat-baseline"))
import numpy as np, pandas as pd
import models as M
from compare import FOLDS
from final import BLEND, fit

KEEP = ["season", "round", "circuit", "date", "N", "driver", "team", "lap", "y", "position", "compound", "age", "stops",
        "just_pitted", "must_change", "sc", "vsc", "red"]


def hazards(path, dev, season):
    """The six models' hazards for one season, and the shared share of open endings."""
    missing = [n for n in (*BLEND, "B0") if not Path(f"{dev}/{n}-{season}.npz").exists()]
    if missing and season != 2025:
        sys.exit(f"{season}: run compare.py first, missing {missing}")
    with ProcessPoolExecutor(4) as pool:
        for n, h, q in pool.map(fit, [(n, path) for n in missing]):
            np.savez(f"{dev}/{n}-{season}.npz", h=h, q=q)
    return [np.load(f"{dev}/{n}-{season}.npz")["h"] for n in BLEND], float(np.load(f"{dev}/B0-{season}.npz")["q"])


if __name__ == "__main__":
    path, dev, out = sys.argv[1:4]
    f = pd.read_parquet(path); parts = []
    for season in (*FOLDS, 2025):
        g = f[f.season == season].reset_index(drop=True); h, q = hazards(path, dev, season)
        pmf = M.to_pmf(g, M.blend(h), q)
        within = lambda w: np.array([p[:min(w, len(p) - 1)].sum() for p in pmf])
        parts.append(g[KEEP].assign(p3=within(3), p8=within(8), none=[p[-1] for p in pmf]))
    pd.concat(parts, ignore_index=True).to_parquet(out)
