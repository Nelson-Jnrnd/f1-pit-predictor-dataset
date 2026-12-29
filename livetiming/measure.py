"""How much do the chances lose when they are computed live, instead of from the tables published after the race?

Usage: python -m livetiming.measure MODELS OUT.json LAPS.parquet[,LAPS...] SEASON:ROUND=RACE [...]
RACE is anything sources.load accepts. Every STEP-th lap end, the race is frozen, the chances of the car that
just crossed the line are computed from the messages received so far, and compared with the after-race ones.
"""
import json, sys
from concurrent.futures import ProcessPoolExecutor
import numpy as np, pandas as pd
from . import sources
from .forecast import F, Forecaster
from .race import Race

STEP = 6


def one(job):
    models, tables, name, source = job
    fc = Forecaster(models)
    race, live, k = Race(), [], 0
    for t, topic, d in sources.load(source):
        crossed = [int(c) for c, x in d.get("Lines", {}).items() if "NumberOfLaps" in x] if topic == "TimingData" else []
        race.apply(topic, d, t)
        k += len(crossed)
        if crossed and race.started and k % STEP < len(crossed):
            table = fc.table(race)
            f = None if table is None else fc.inputs(table)
            if f is not None:
                f = f[f.driver.isin(crossed)]
                live.append(f[[race.cars[c].done == n for c, n in zip(f.driver, f.lap)]])
    live = pd.concat(live, ignore_index=True)
    live, pmf = fc.chances(live)
    season, rnd = map(int, name.split(":"))
    laps = pd.concat([x for p in tables for x in [pd.read_parquet(p)]], ignore_index=True)
    after = F.add_history(F.race_features(laps[(laps.season == season) & (laps["round"] == rnd)]), fc.history)
    after, pmf2 = fc.chances(after)
    loss = lambda p, y: -np.log(p[int(y)] if y >= 0 else p[-1])
    after["loss"] = [loss(p, y) for p, y in zip(pmf2, after.y)]
    m = live.assign(i=range(len(live))).merge(after, on=["driver", "lap"], suffixes=("", "_after"))
    # Score the live forecast against what really happened, which only the after-race table knows.
    m["loss_live"] = [loss(pmf[i], y) if (y < len(pmf[i]) - 1) else np.nan for i, y in zip(m.i, m.y_after)]
    cols = [c for c in F_COLS if c in live]
    out = m[["driver", "lap", "p3", "p8", "p3_after", "p8_after", "y_after", "loss", "loss_live"]].assign(race=name)
    for c in cols:
        a, b = m[c].to_numpy(float), m[c + "_after"].to_numpy(float)
        out["diff_" + c] = ~(np.isclose(a, b, atol=.35) | (np.isnan(a) & np.isnan(b)))
    return out, len(live)


F_COLS = ["compound", "age", "stops", "just_pitted", "must_change", "position", "running", "last_lap", "gap_ahead", "gap_leader", "gap_behind",
          "sc", "vsc", "red", "yellow", "rain", "track_temp", "field_stopped_3", "race_stint_len", "ahead_since_stop", "mate_since_stop"]


def summary(d):
    d = d.dropna(subset=["loss_live"])
    gap3, gap8 = (d.p3 - d.p3_after).abs(), (d.p8 - d.p8_after).abs()
    return dict(checked=len(d), log_loss_after=round(d.loss.mean(), 4), log_loss_live=round(d.loss_live.mean(), 4),
                p8_mean_gap=round(gap8.mean(), 4), p3_mean_gap=round(gap3.mean(), 4), p8_moved_over_10_points=round((gap8 > .1).mean(), 4),
                p3_moved_over_10_points=round((gap3 > .1).mean(), 4),
                same_imminent=round(((d.p3 >= .4) == (d.p3_after >= .4)).mean(), 4), same_probable=round(((d.p8 >= .5) == (d.p8_after >= .5)).mean(), 4),
                inputs_that_differ={c[5:]: round(d[c].mean(), 4) for c in d if c.startswith("diff_") and d[c].mean() > 0})


if __name__ == "__main__":
    models, out, tables, *races = sys.argv[1:]
    jobs = [(models, tables.split(","), *r.split("=", 1)) for r in races]
    with ProcessPoolExecutor(4) as pool:
        parts = [p for p, _ in pool.map(one, jobs)]
    d = pd.concat(parts, ignore_index=True)
    res = dict(all=summary(d), races={r: summary(g) for r, g in d.groupby("race")})
    json.dump(res, open(out, "w"), indent=1)
    d.to_parquet(out.replace(".json", ".parquet"))
    print(json.dumps(res, indent=1))
