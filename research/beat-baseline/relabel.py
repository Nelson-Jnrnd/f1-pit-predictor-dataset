"""What did the correction of the stops change? Every model is judged on the corrected stops.

Usage: relabel.py checkpoints.parquet DEV_OLD DEV_NEW OUT.json
DEV_OLD holds the forecasts trained before the correction, DEV_NEW those trained after it (2021-2025).
Both cover the same laps in the same order. B0 and H1 are refitted on the corrected stops.
"""
import json, sys
import numpy as np, pandas as pd
from sklearn.metrics import average_precision_score as ap
import models as M, score as S
from final import BLEND

IMMINENT, PROBABLE = .4, .5


def forecast(f, folder, names):
    out = []
    for y, g in f.groupby("season"):
        g = g.reset_index(drop=True); z = [np.load(f"{folder}/{n}-{y}.npz")["h"] for n in names]
        pmf = M.to_pmf(g, M.blend(z), float(np.load(f"{folder}/B0-{y}.npz")["q"])); ll, p3 = S.score(g, pmf)
        out.append(pd.DataFrame(dict(loss=ll, p3=p3, p8=[p[:min(8, len(p) - 1)].sum() for p in pmf])))
    return pd.concat(out, ignore_index=True)


def measures(f, s):
    t3, t8 = f.y.between(0, 2).to_numpy(), f.y.between(0, 7).to_numpy(); red, amber = s.p3.to_numpy() >= IMMINENT, s.p8.to_numpy() >= PROBABLE
    return dict(logloss=float(s.loss.mean()), ap3=ap(t3, s.p3), ap8=ap(t8, s.p8), brier3=float(np.mean((s.p3 - t3) ** 2)), brier8=float(np.mean((s.p8 - t8) ** 2)),
                imminent_right=float(t3[red].mean()) if red.any() else None, imminent_laps=int(red.sum()),
                probable_right=float(t8[amber].mean()) if amber.any() else None, probable_laps=int(amber.sum()))


if __name__ == "__main__":
    path, old, new, out = sys.argv[1:5]
    f = pd.read_parquet(path); f = f[f.season.between(2021, 2025)].sort_values("season", kind="stable").reset_index(drop=True)
    s = {"B0": forecast(f, new, ["B0"]), "H1": forecast(f, new, ["H1"]), "old blend": forecast(f, old, BLEND), "new blend": forecast(f, new, BLEND)}
    res = {}
    for tag, k in (("2021-2024", f.season < 2025), ("2025", f.season == 2025)):
        g = f[k].reset_index(drop=True); res[tag] = {n: measures(g, v[k].reset_index(drop=True)) for n, v in s.items()}
        for ref in ("B0", "H1", "old blend"):
            res[tag]["new blend"]["gain_over_" + ref] = S.race_interval(g, (s[ref].loss - s["new blend"].loss)[k].to_numpy())
        print(tag); print(pd.DataFrame({n: {a: b for a, b in v.items() if not isinstance(b, dict)} for n, v in res[tag].items()}).T.round(4).to_string())
        print({a: {x: round(y, 4) for x, y in b.items()} for a, b in res[tag]["new blend"].items() if isinstance(b, dict)})
    json.dump(res, open(out, "w"), indent=1, default=float)
