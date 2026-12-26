"""Score the frozen choice once on 2025. Training stops at the end of 2024.

Usage: final.py checkpoints.parquet DEV_DIR OUT.json
Alert thresholds come from the 2021-2024 forecasts saved by compare.py.
"""
import json, sys
from concurrent.futures import ProcessPoolExecutor
import numpy as np, pandas as pd
import models as M, score as S
from compare import CANDIDATES, FOLDS

BLEND = ("H1", "logit", "forest", "boost", "boost_xt", "net")  # equal weights, frozen before 2025 was read


def fit(job):
    name, path = job
    import torch; torch.set_num_threads(1)
    f = pd.read_parquet(path)
    m = CANDIDATES[name]().fit(f[f.season < 2025].reset_index(drop=True))
    return name, m.hazard(f[f.season == 2025].reset_index(drop=True)), m.q


def scores(va, hz, q):
    hz = hz | {"blend": M.blend([hz[n] for n in BLEND])}
    return {n: S.score(va, M.to_pmf(va, h, q)) for n, h in hz.items()}


if __name__ == "__main__":
    path, dev, out = sys.argv[1:4]
    f = pd.read_parquet(path)
    parts = []
    for y in FOLDS:
        z = {n: np.load(f"{dev}/{n}-{y}.npz") for n in CANDIDATES}
        parts.append(scores(f[f.season == y].reset_index(drop=True), {n: v["h"] for n, v in z.items()}, float(z["B0"]["q"])))
    dv = pd.concat([f[f.season == y] for y in FOLDS], ignore_index=True)
    dev_s = {n: [np.concatenate([p[n][i] for p in parts]) for i in (0, 1)] for n in parts[0]}
    with ProcessPoolExecutor(4) as pool:
        res = {n: (h, q) for n, h, q in pool.map(fit, [(n, path) for n in sorted(CANDIDATES, key=lambda n: n != "boost_xt")])}
    te = f[f.season == 2025].reset_index(drop=True)
    test_s = scores(te, {n: h for n, (h, _) in res.items()}, res["B0"][1])
    te[["season", "round", "driver", "lap", "y"]].assign(
        **{f"soon_{n}": v[1] for n, v in test_s.items()}, **{f"loss_{n}": v[0] for n, v in test_s.items()}
    ).to_parquet(out.replace(".json", "-2025.parquet"))
    report = {}
    for n in dev_s:
        cut = S.best_threshold(S.soon_label(dv), dev_s[n][1]); report[n] = {}
        for tag, va, s in (("dev", dv, dev_s), ("2025", te, test_s)):
            report[n][tag] = S.summary(va, *s[n]) | {"alerts": S.alerts(va, s[n][1], cut)} | {
                "vs_" + r: S.race_interval(va, s[r][0] - s[n][0]) for r in ("B0", "H1")}
        keep = ~te.y_red.to_numpy(bool)
        report[n]["2025"]["logloss_without_red_flag_stops"] = test_s[n][0][keep].mean()
    # reliability of the three-lap probability, and score by race, for the blend
    t, p = S.soon_label(te), test_s["blend"][1]
    bins = pd.cut(p, [0, .02, .05, .1, .2, .3, .4, .6, 1])
    report["reliability"] = [[str(k), float(g.p.mean()), float(g.t.mean()), len(g)] for k, g in
                             pd.DataFrame(dict(p=p, t=t)).groupby(bins, observed=True)]
    r = te.assign(H1=test_s["H1"][0], blend=test_s["blend"][0], B0=test_s["B0"][0]).groupby(["round", "circuit"])[["B0", "H1", "blend"]].mean()
    report["races"] = r.reset_index().to_dict("records")
    json.dump(report, open(out, "w"), indent=1, default=float)
    for n in sorted(dev_s, key=lambda n: report[n]["2025"]["logloss"]):
        v = report[n]["2025"]; a, h, b = v["alerts"], v["vs_H1"], v["vs_B0"]
        print(f"{n:9s} ll {v['logloss']:.4f} (no red {v['logloss_without_red_flag_stops']:.4f}) brier {v['brier3']:.4f} ap {v['ap3']:.3f} | cut {a['cut']:.2f} P {a['precision']:.3f} R {a['recall']:.3f} "
              f"F1 {a['f1']:.3f} FA {a['false_alerts']} stops {a['stops_found']}/{a['stops']} | vs H1 {h['gain']:+.4f} [{h['low']:+.4f},{h['high']:+.4f}] {h['races_better']}/{h['races']} | vs B0 {b['gain']:+.4f} [{b['low']:+.4f},{b['high']:+.4f}]")
