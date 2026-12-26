"""Where do the blend's alerts go wrong? Uses the 2021-2024 forecasts saved by compare.py.

Usage: errors.py checkpoints.parquet laps.parquet DEV_DIR OUT.json
An alert is a chance of a stop within three laps above the cut that catches half of the positives.
"""
import json, sys
import numpy as np, pandas as pd
import models as M, score as S
from compare import FOLDS
from final import BLEND


def load(path, laps, dev, names=BLEND):
    """Forecasts with the outcome, and whether the next stop came in a neutralised lap."""
    f = pd.read_parquet(path); f = f[f.season.isin(FOLDS)]
    l = pd.read_parquet(laps); l["neutral"] = l.sc | l.vsc | l.red
    parts = []
    for y in FOLDS:
        va = f[f.season == y].reset_index(drop=True)
        z = {n: np.load(f"{dev}/{n}-{y}.npz") for n in names}
        ll, soon = S.score(va, M.to_pmf(va, M.blend([v["h"] for v in z.values()]), float(z[names[0]]["q"])))
        parts.append(va.assign(loss=ll, p=soon))
    d = pd.concat(parts, ignore_index=True)
    d["stop_lap"] = np.where(d.y >= 0, d.lap + 1 + d.y, -1)
    key = l.loc[l.neutral, ["season", "round", "driver", "lap"]].rename(columns=dict(lap="stop_lap")).assign(neutral_stop=True)
    d = d.merge(key, on=["season", "round", "driver", "stop_lap"], how="left")
    d["neutral_stop"] = d.neutral_stop.eq(True)
    return d


def cut_at_recall(t, p, recall=.5):
    s = np.sort(p[t])[::-1]
    return s[int(np.ceil(recall * len(s))) - 1]


if __name__ == "__main__":
    d = load(*sys.argv[1:4]); d["t"] = S.soon_label(d); cut = cut_at_recall(d.t.to_numpy(), d.p.to_numpy())
    d["a"] = d.p >= cut
    fa, out = d[d.a & ~d.t], {}
    print(f"cut {cut:.3f}, alerts {d.a.sum()}, precision {d.t[d.a].mean():.3f}, false {len(fa)}")
    gap = pd.cut(fa.y, [-2, -1, 4, 7, 12, 99], labels=["never stops again", "4-5 laps", "6-8 laps", "9-13 laps", "14+ laps"])
    out["false_alerts_by_next_stop"] = gap.value_counts(sort=False).to_dict()
    out["recall_by_kind"] = {k: [float(g.a.mean()), len(g)] for k, g in d[d.t].groupby(np.where(d[d.t].neutral_stop, "neutralised", "green"))}
    d["part"] = pd.cut(d.lap / d.N, [0, .2, .4, .6, .8, 1], labels=["0-20%", "20-40%", "40-60%", "60-80%", "80-100%"])
    d["tyre"] = d["compound"].map({-1: "in the pits", 0: "soft", 1: "medium", 2: "hard", 3: "inter", 4: "wet"})
    d["status"] = np.select([d.red > 0, d.sc > 0, d.vsc > 0], ["red", "sc", "vsc"], "green")
    d["change"] = np.where(d.must_change > 0, "tyre change still due", "no change due")
    d["stops_made"] = d.stops.clip(upper=3).astype(int).astype(str)
    d["race"] = d.season.astype(str) + " " + d.circuit
    for c in ("season", "part", "tyre", "status", "change", "stops_made", "circuit", "race"):
        g = d.groupby(c, observed=True).agg(n=("t", "size"), stop_rate=("t", "mean"), mean_p=("p", "mean"), alerts=("a", "sum"),
              false=("a", lambda a: int((a & ~d.loc[a.index, "t"]).sum())), recall=("t", lambda t: d.loc[t.index, "a"][t].mean()), loss=("loss", "mean"))
        g["precision"] = 1 - g.false / g.alerts; g["share_false"] = g.false / len(fa)
        out[c] = g.reset_index().astype({c: str}).to_dict("records")
        print(g.sort_values("share_false", ascending=False).head(10).round(3).to_string() if c in ("circuit", "race") else g.round(3).to_string())
    # one stop can raise an alert on several laps: count runs of consecutive alerts instead
    a = d[d.a].sort_values(["season", "round", "driver", "lap"])
    new = (a.groupby(["season", "round", "driver"]).lap.diff() != 1)
    runs = a.groupby(new.cumsum()).agg(hit=("t", "any"), size=("t", "size"))
    out["alert_runs"] = dict(runs=len(runs), useful=float(runs.hit.mean()), mean_length=float(runs["size"].mean()))
    print({k: out[k] for k in ("false_alerts_by_next_stop", "recall_by_kind", "alert_runs")})
    # the same number of alerts, for the blend and for H1, judged on wider windows
    h1 = load(*sys.argv[1:4], names=("H1",)).p.to_numpy()
    out["windows"] = {}
    for n, p in (("blend", d.p.to_numpy()), ("H1", h1)):
        a = p >= np.sort(p)[::-1][int(d.a.sum()) - 1]
        x = d[a].sort_values(["season", "round", "driver", "lap"]); first = x.groupby(["season", "round", "driver"]).lap.diff() != 1
        r = x.groupby(first.cumsum()).agg(hit=("t", "any"), start=("y", "first"))
        out["windows"][n] = {f"within_{w}": float(d.y[a].between(0, w - 1).mean()) for w in (3, 5, 8)} | dict(
            runs=len(r), run_ends_in_stop=float(r.hit.mean()), first_alert_laps_before_stop=float(r.start[r.start >= 0].median() + 1),
            first_alert_never=float((r.start < 0).mean()))
    out["windows"]["any lap"] = {f"within_{w}": float(d.y.between(0, w - 1).mean()) for w in (3, 5, 8)}
    print(pd.DataFrame(out["windows"]).round(3).to_string())
    json.dump(out, open(sys.argv[4], "w"), indent=1, default=float)
