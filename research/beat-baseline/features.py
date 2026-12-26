"""One row per driver and completed lap, using only what was known when the car crossed the line.

Usage: features.py laps.parquet checkpoints.parquet
Other cars count only through laps they had finished by that instant.
Circuit history uses earlier races only.
"""
import sys
import numpy as np, pandas as pd
from concurrent.futures import ProcessPoolExecutor

DRY = ("SOFT", "MEDIUM", "HARD")
WET = ("INTERMEDIATE", "WET")
COMP = {c: i for i, c in enumerate(DRY + WET)}


def nanmed(x):
    x = np.asarray(x, float); x = x[np.isfinite(x)]
    return np.median(x) if len(x) else np.nan


def true_status(x):
    """A lap carries every status seen during it. Tell whether it still held at the line.

    It did not if another lap that covers this instant is free of that status.
    """
    out = {}
    for k in ("sc", "vsc", "red", "yellow"):
        free = x.loc[~x[k].astype(bool), ["t0", "t1"]].dropna().to_numpy()
        T = x.t1.to_numpy(float)
        off = ((free[:, 0][None] < T[:, None]) & (free[:, 1][None] > T[:, None])).any(1) if len(free) else np.zeros(len(x), bool)
        out[k + "_now"] = x[k].to_numpy(bool) & ~off
    return pd.DataFrame(out, index=x.index)


def race_features(x):
    x = x.sort_values(["driver", "lap"]).reset_index(drop=True)
    x = pd.concat([x, true_status(x)], axis=1)
    N = int(x.N.iloc[0])
    cars = {}
    for d, g in x.groupby("driver"):
        g = g[np.isfinite(g.t1)]
        if len(g):
            stops = np.cumsum(g.service.to_numpy(bool))
            cars[d] = dict(lap=g.lap.to_numpy(int), t=g.t1.to_numpy(float), lt=g.lap_time.to_numpy(float),
                           comp=g.compound.map(COMP).to_numpy(float), age=g.age.to_numpy(float), stops=stops,
                           serv=g.service.to_numpy(bool), g=g, team=g.team.iloc[0])
    ends = [c["t"][-1] for c in cars.values() if c["lap"][-1] == max(k["lap"][-1] for k in cars.values())]
    finish = min(ends)
    rows = []
    for d, c in cars.items():
        g = c["g"]
        sc, vsc, red, yel = (g[k + "_now"].to_numpy(bool) for k in ("sc", "vsc", "red", "yellow"))
        rain, ttemp = g.rain.to_numpy(float), g.track_temp.to_numpy(float)
        events = c["lap"][c["serv"]]
        ev_red = g.red.to_numpy(bool)[c["serv"]]
        used = [set() for _ in c["lap"]]
        acc = {COMP[v] for v in g.used_before.dropna().unique() if v in COMP}
        for i, v in enumerate(c["comp"]):
            if np.isfinite(v): acc = acc | {int(v)}
            used[i] = acc
        for i, L in enumerate(c["lap"]):
            T = c["t"][i]
            if L >= N or T >= finish:
                continue
            later = np.flatnonzero(events > L)
            r = dict(driver=d, team=c["team"], lap=L, T=T,
                     y=int(events[later[0]] - L - 1) if len(later) else -1,
                     y_red=bool(ev_red[later[0]]) if len(later) else False)
            # A car counts as running if it crossed the line about one lap ago or less.
            horizon = max(150., 1.3 * (T - g.t0.to_numpy(float)[i]) + 30.) if np.isfinite(g.t0.to_numpy(float)[i]) else 180.
            pit = c["serv"][i]
            # On an in-lap the new tyres are not known yet: age restarts, compound is unknown.
            r["just_pitted"] = float(pit)
            r["compound"] = -1. if pit or not np.isfinite(c["comp"][i]) else c["comp"][i]
            r["age"] = 0. if pit else c["age"][i]
            s = c["stops"][i]; r["stops"] = float(s)
            start = 0 if s == 0 else int(np.flatnonzero(c["serv"][:i + 1])[-1]) + 1
            r["stint_laps"] = float(i - start + 1)
            dry_used = len([u for u in used[i] if u < 3]); wet_used = any(u >= 3 for u in used[i])
            r["must_change"] = float(dry_used < 2 and not wet_used and not pit)
            # own pace
            lt = c["lt"]
            clean = np.isfinite(lt[start:i + 1]) & ~(sc | vsc | red)[start:i + 1]
            st = lt[start:i + 1][clean] if i >= start else np.array([])
            st = st[1:] if start > 0 and len(st) > 1 else st
            r["last_lap"] = lt[i]
            r["pace_vs_best"] = lt[i] - np.nanmin(lt[:i + 1]) if np.isfinite(lt[:i + 1]).any() else np.nan
            r["pace_vs_stint_best"] = lt[i] - st.min() if len(st) else np.nan
            r["pace_drop3"] = np.mean(st[-3:]) - np.median(st[:5]) if len(st) >= 6 else np.nan
            tail = st[-6:]
            r["pace_slope"] = np.polyfit(np.arange(len(tail)), tail, 1)[0] if len(tail) >= 4 else np.nan
            # other cars, as known at T
            ahead_same, run, pits = [], [], np.zeros(4)
            recent = comp_ages = None
            pos = 1; behind = []; laps_rel = []; seen_len = []; mate = None
            for o, k in cars.items():
                if o == d: continue
                m = int(np.searchsorted(k["t"], T, "right")) - 1
                if m < 0: continue
                alive = k["t"][m] > T - horizon
                sv = np.flatnonzero(k["serv"][:m + 1])
                for q in sv:
                    if k["comp"][q] == c["comp"][i]: seen_len.append(k["age"][q])
                if not alive: continue
                lo = k["lap"][m]
                at = np.flatnonzero(k["lap"] == L)
                in_front = lo >= L and len(at) and k["t"][at[0]] <= T
                pos += bool(in_front)
                since = (m - sv[-1]) if len(sv) else 99
                info = dict(stops=k["stops"][m], comp=k["comp"][m] if since else np.nan,
                            age=k["age"][m] if since else 0., since=since)
                run.append(info)
                laps_rel.append(k["lt"][m])
                if in_front:
                    ahead_same.append((T - k["t"][at[0]], info))
                else:
                    pr = np.flatnonzero(k["lap"] == L - 1); me = np.flatnonzero(c["lap"] == L - 1)
                    if len(pr) and len(me) and k["t"][pr[0]] <= T:
                        behind.append((k["t"][pr[0]] - c["t"][me[0]], info))
                if k["team"] == c["team"] and k["team"] is not None: mate = info
            r["position"] = pos
            r["running"] = len(run) + 1
            ahead_same.sort(key=lambda z: z[0]); behind = sorted([b for b in behind if b[0] > 0], key=lambda z: z[0])
            r["gap_ahead"] = ahead_same[0][0] if ahead_same else 0.
            r["gap_leader"] = ahead_same[-1][0] if ahead_same else 0.
            r["gap_behind"] = behind[0][0] if behind else np.nan
            r["_behind"] = [b[0] for b in behind]
            for nm, lst in (("ahead", ahead_same), ("behind", behind)):
                r[f"{nm}_since_stop"] = min(lst[0][1]["since"], 60) if lst else np.nan
                r[f"{nm}_age_diff"] = r["age"] - lst[0][1]["age"] if lst else np.nan
            n = max(len(run), 1)
            since = np.array([q["since"] for q in run] or [99])
            for w in (1, 3, 6): r[f"field_stopped_{w}"] = np.sum(since < w) / n
            ost = np.array([q["stops"] for q in run] or [0])
            r["field_more_stops"] = np.mean(ost > s); r["field_mean_stops"] = ost.mean()
            oc = np.array([q["comp"] for q in run] or [np.nan], float); oa = np.array([q["age"] for q in run] or [np.nan], float)
            same = oc == c["comp"][i]
            r["field_same_comp"] = same.mean()
            r["age_rank_same"] = np.mean(oa[same] < r["age"]) if same.any() else np.nan
            r["field_wet"] = np.nanmean(oc >= 3) if np.isfinite(oc).any() else 0.
            r["race_stint_len"] = np.median(seen_len) if seen_len else np.nan
            r["age_vs_race_stint"] = r["age"] - r["race_stint_len"]
            r["pace_vs_field"] = lt[i] - nanmed(laps_rel)
            r["mate_since_stop"] = min(mate["since"], 60) if mate else np.nan
            r["mate_stop_diff"] = mate["stops"] - s if mate else np.nan
            # track and weather
            for nm, a in (("sc", sc), ("vsc", vsc), ("red", red), ("yellow", yel)): r[nm] = float(a[i])
            neutral = sc | vsc
            j = i
            while j >= 0 and neutral[j]: j -= 1
            r["neutral_laps"] = float(i - j)
            r["neutral_so_far"] = float(neutral[:i + 1].sum())
            r["rain"] = rain[i]; r["rain_10"] = np.nanmean(rain[max(0, i - 9):i + 1])
            r["track_temp"] = ttemp[i]; r["temp_change"] = ttemp[i] - ttemp[0]
            r["on_wet"] = float(r["compound"] >= 3)
            r["wet_mismatch"] = r["field_wet"] - r["on_wet"] if not pit else 0.
            rows.append(r)
    out = pd.DataFrame(rows)
    for k in ("season", "round", "date", "circuit", "N"): out[k] = x[k].iloc[0]
    return out


def race_summary(x):
    """What a finished race teaches about its circuit."""
    n = x.N.iloc[0]
    wet = x.compound.isin(WET).mean() > .1
    full = x.groupby("driver").lap.max() > .9 * x.lap.max()
    m = x[x.driver.isin(full.index[full])]
    med = x[~(x.sc | x.vsc | x.red)].groupby("driver").lap_time.median()
    a = x.sort_values(["driver", "lap"]); nxt = a.groupby("driver").lap_time.shift(-1)
    ok = a.service & ~(a.sc | a.vsc | a.red)
    loss = (a.lap_time + nxt - 2 * a.driver.map(med))[ok]
    green = a[a.service & ~a.red]
    r = dict(date=x.date.iloc[0], circuit=x.circuit.iloc[0], season=x.season.iloc[0], wet=wet,
             stops=m.groupby("driver").service.sum().mean(), pit_loss=loss.median(),
             neutral=float((x.sc | x.vsc).mean()), first_stop=(green.groupby("driver").lap.min() / n).median())
    for c in DRY: r["len_" + c] = (green[green.compound == c].age / n).median() if (green.compound == c).sum() >= 4 else np.nan
    return r


def add_history(f, summ):
    summ = summ.copy()
    cols = ["stops", "pit_loss", "neutral", "first_stop"] + ["len_" + c for c in DRY]
    summ.loc[summ.wet, ["stops", "first_stop"] + ["len_" + c for c in DRY]] = np.nan
    keys = f[["date", "circuit"]].drop_duplicates()
    hist = []
    for k in keys.itertuples():
        past = summ[summ.date < k.date].sort_values("date")
        base = past.tail(40)[cols].mean()
        here = past[past.circuit == k.circuit].tail(4)
        n = here[cols].notna().sum()
        shrunk = (here[cols].sum() + 1. * base) / (n + 1.)
        hist.append(dict(date=k.date, circuit=k.circuit, hist_races=len(here), **{"hist_" + c: shrunk[c] for c in cols}))
    f = f.merge(pd.DataFrame(hist), on=["date", "circuit"], how="left")
    tl = np.select([f.compound == i for i in range(3)], [f["hist_len_" + c] for c in DRY], np.nan)
    f["hist_len"] = tl * f.N
    f["age_vs_hist"] = f.age - f.hist_len
    f = f.drop(columns=["hist_len_" + c for c in DRY])
    loss = f.hist_pit_loss.fillna(22.)
    f["cars_in_pit_window"] = [sum(b < q for b in bs) for bs, q in zip(f["_behind"], loss)]
    f["clear_after_stop"] = [min([abs(b - q) for b in bs] or [30.]) for bs, q in zip(f["_behind"], loss)]
    f["mandatory_left"] = np.maximum(f.must_change, ((f.season == 2025) & (f.circuit == "monaco")) * np.maximum(2 - f.stops, 0))
    return f.drop(columns="_behind")


if __name__ == "__main__":
    laps = pd.read_parquet(sys.argv[1])
    races = [g for _, g in laps.groupby(["season", "round"])]
    with ProcessPoolExecutor(4) as pool:
        parts = list(pool.map(race_features, races))
    f = add_history(pd.concat(parts, ignore_index=True), pd.DataFrame([race_summary(r) for r in races]))
    f.to_parquet(sys.argv[2])
    print(f.shape); print(f.groupby("season").agg(races=("round", "nunique"), n=("y", "size"), none=("y", lambda v: (v < 0).mean()),
                                                   soon=("y", lambda v: v.between(0, 2).mean())))
