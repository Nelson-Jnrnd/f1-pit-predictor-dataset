"""Does an announced 60% come true about 60% of the time? And does a correction help?

Usage: calibrate.py FORECASTS.parquet laps.parquet calibration.json
Intervals resample whole races, because the laps of one race are not independent.
Correction rule, set before 2025 was read here: keep one only if it lowers the log loss on later seasons.
"""
import json, sys
import numpy as np, pandas as pd
from sklearn.linear_model import LogisticRegression

IMMINENT, PROBABLE = .4, .5  # chosen on 2021-2024: chance within 3 laps, chance within 8 laps


def logit(p):
    p = np.clip(p, 1e-6, 1 - 1e-6); return np.log(p / (1 - p))


def log_loss(t, p):
    p = np.clip(p, 1e-6, 1 - 1e-6); return float(-np.mean(np.where(t, np.log(p), np.log(1 - p))))


def doubtful_stops(laps):
    """Recorded stops after which the car keeps the same compound and the tyre age simply goes on.

    The car probably crossed the pit lane, or waited under a red flag, on the same tyres.
    """
    l = laps.sort_values(["season", "round", "driver", "lap"]); nxt = l.groupby(["season", "round", "driver"])[["lap", "compound", "age"]].shift(-1)
    same = l.service & (nxt.lap == l.lap + 1) & (nxt.compound == l.compound) & (nxt.age == l.age + 1)
    return l.assign(same=same).groupby(["season", "round"]).agg(doubtful=("same", "sum"), stops=("service", "sum")).reset_index()


def table(d, w, draws=2000):
    """Announced chance against what happened, in ten bands."""
    rng, rows = np.random.default_rng(5302026), []
    for lo in range(10):
        g = d[(d.p >= lo / 10) & (d.p < (lo + 1) / 10 + (lo == 9))]
        if len(g) < 30: continue
        r = g.groupby(["season", "round"]).t.agg(["sum", "size"]).to_numpy(); i = rng.integers(0, len(r), (draws, len(r)))
        b = r[i, 0].sum(1) / r[i, 1].sum(1)
        rows.append(dict(band=f"{10 * lo}-{10 * lo + 10}%", laps=len(g), races=len(r), announced=float(g.p.mean()), seen=float(g.t.mean()),
                         low=float(np.quantile(b, .025)), high=float(np.quantile(b, .975))))
    return rows


def level(d, on, w):
    """How often a colour is right, how often its first lap is right, and the share of stops it flags."""
    t = d.y.between(0, w - 1); x = d[on].sort_values(["season", "round", "driver", "lap"])
    first = x.groupby(["season", "round", "driver"]).lap.diff() != 1
    stop = d.season.astype(str) + "-" + d["round"].astype(str) + "-" + d.driver.astype(str) + "-" + (d.lap + 1 + d.y).astype(str)
    return dict(laps=int(on.sum()), right=float(t[on].mean()), first_lap_right=float(t[x.index][first].mean()), chance_level=float(t.mean()),
                stops_flagged=stop[on & t].nunique() / stop[t].nunique())


if __name__ == "__main__":
    f = pd.read_parquet(sys.argv[1]); f["neutral"] = f[["sc", "vsc", "red"]].max(axis=1) > 0
    out = {}
    for w in (3, 8):
        f["p"], f["t"] = f[f"p{w}"], f.y.between(0, w - 1); o = out[f"within_{w}"] = {}
        for tag, d in (("2021-2024", f[f.season < 2025]), ("2025", f[f.season == 2025])):
            o[tag] = table(d, w); print(f"\nwithin {w} laps, {tag}\n", pd.DataFrame(o[tag]).round(3).to_string())
        o["by_season"] = [dict(season=int(s), announced=float(g.p.mean()), seen=float(g.t.mean())) for s, g in f.groupby("season")]
        o["track"] = [dict(neutralised=bool(k), period="2025" if s else "2021-2024", laps=len(g), announced=float(g.p.mean()), seen=float(g.t.mean()))
                      for (s, k), g in f.groupby([f.season == 2025, "neutral"])]
        o["correction"] = []
        for s in range(2022, 2026):
            a, b = f[f.season < s], f[f.season == s]
            q = LogisticRegression(C=1e6).fit(logit(a.p).to_numpy()[:, None], a.t)
            o["correction"].append(dict(season=s, raw=log_loss(b.t, b.p), corrected=log_loss(b.t, q.predict_proba(logit(b.p).to_numpy()[:, None])[:, 1])))
        for k in ("by_season", "track", "correction"): print(pd.DataFrame(o[k]).round(4).to_string())
    for tag, d in (("2021-2024", f[f.season < 2025]), ("2025", f[f.season == 2025])):
        out.setdefault("levels", {})[tag] = dict(imminent=level(d, d.p3 >= IMMINENT, 3), probable=level(d, d.p8 >= PROBABLE, 8))
        print(tag, pd.DataFrame(out["levels"][tag]).round(3).to_string())
    # the same check without the races where at least five recorded stops look doubtful
    b = doubtful_stops(pd.read_parquet(sys.argv[2])); b = b[b.season.isin(f.season.unique())]
    clean = f.merge(b[b.doubtful < 5][["season", "round"]], on=["season", "round"])
    out["doubtful_stops"] = dict(by_season=b.groupby("season")[["doubtful", "stops"]].sum().reset_index().to_dict("records"),
                                 races=b[b.doubtful >= 5].to_dict("records"), without_them={})
    for tag, d in (("2021-2024", clean[clean.season < 2025]), ("2025", clean[clean.season == 2025])):
        out["doubtful_stops"]["without_them"][tag] = {f"within_{w}": table(d.assign(p=d[f"p{w}"], t=d.y.between(0, w - 1)), w) for w in (3, 8)} | dict(
            imminent=level(d, d.p3 >= IMMINENT, 3), probable=level(d, d.p8 >= PROBABLE, 8))
    print(b.groupby("season")[["doubtful", "stops"]].sum())
    json.dump(out, open(sys.argv[3], "w"), indent=1, default=int)
