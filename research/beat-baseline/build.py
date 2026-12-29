"""Build one lap table from two sources: repository CSVs (2018-2022) and OpenF1 (2023-2025).

Usage: build.py RAW_DIR CALENDAR_CSV OUT.parquet [--csv2023]
Each row is one completed lap. `service` marks a lap that ends with a pit entry
in which the tyres were changed. That is the event the models predict.
"""
import json, sys
from pathlib import Path
import numpy as np, pandas as pd

ROOT = Path(__file__).resolve().parents[2]
# Distance known at the start, where the winner's lap count is shorter.
SCHEDULED = {(2018, 7): 70, (2020, 1): 71, (2021, 12): 44, (2022, 7): 78, (2022, 17): 61, (2022, 18): 53}
# (2020,1): the CSV stops at lap 67 of 71. (2021,12): three laps behind the safety car.
# (2022,11): 13 of 42 pit visits have no tyre change in the CSV. (2025,6): OpenF1 lacks laps 2 to 25.
EXCLUDED = {(2020, 1), (2021, 12), (2022, 11), (2025, 6)}
COLS = ["season", "round", "date", "circuit", "N", "driver", "team", "lap", "t0", "t1", "lap_time", "compound",
        "age", "stint", "service", "red", "sc", "vsc", "yellow", "rain", "track_temp", "source", "used_before"]


def calendar(path):
    c = pd.read_csv(path, sep=";", header=None, names=["season", "round", "date", "name", "_", "circuit", "laps"])
    c["N"] = [SCHEDULED.get((s, r), n) for s, r, n in zip(c.season, c["round"], c.laps)]
    c["slug"] = c["name"].str.lower().str.replace(" ", "_")
    return c


def dry_names(d):
    """2018 used up to seven names. Rank the race's dry tyres: softest, middle, hardest."""
    order = ["HYPERSOFT", "ULTRASOFT", "SUPERSOFT", "SOFT", "MEDIUM", "HARD"]
    seen = [c for c in order if c in set(d.compound)]
    if len(seen) > 3:
        raise ValueError(seen)
    target = {1: ["SOFT"], 2: ["SOFT", "MEDIUM"], 3: ["SOFT", "MEDIUM", "HARD"]}[len(seen)]
    return d.compound.replace(dict(zip(seen, target)))


def from_csv(cal, years):
    out = []
    for f in sorted((ROOT / "data").glob("20*/*.csv")):
        season, slug = int(f.parent.name), f.stem
        row = cal[(cal.season == season) & (cal.slug == slug)]
        if slug == "season" or season not in years or row.empty or f.stat().st_size < 5000:
            continue
        row = row.iloc[0]
        d = pd.read_csv(f)
        d = pd.DataFrame(dict(driver=d.DriverNumber, team=d.get("Team"), lap=d.LapNumber.astype(int), t0=d.LapStartTime,
                              lap_time=d.LapTime, compound=d.Compound, age=d.TyreLife, stint=d.Stint,
                              pit=d.PitStatus, status=d.TrackStatus.astype(str), rain=d.Rainfall.astype(float),
                              track_temp=d.TrackTemp))
        if season == 2018:
            d["compound"] = dry_names(d)
        d = d.sort_values(["driver", "lap"]).reset_index(drop=True)
        g = d.groupby("driver")
        d["t1"] = g.t0.shift(-1).where(g.lap.shift(-1) == d.lap + 1).fillna(d.t0 + d.lap_time)
        nxt = g.stint.shift(-1)
        d["service"] = nxt.notna() & (nxt > d.stint)
        for name, code in dict(yellow="2", sc="4", red="5", vsc="6").items():
            d[name] = d.status.str.contains(code)
        d["season"], d["round"], d["date"], d["circuit"], d["N"] = season, row["round"], row.date, row.circuit, row.N
        d["source"], d["used_before"] = "csv", None
        out.append(d)
    return pd.concat(out)[COLS]


def intervals(rc):
    """Safety-car, virtual safety-car, red-flag and sector-yellow periods from race control."""
    out = {k: [] for k in ("sc", "vsc", "red", "yellow")}
    start = {}
    for r in rc.sort_values("date").itertuples():
        m, t = str(r.message).upper(), r.date.timestamp()
        begin = ("vsc" if m.startswith("VIRTUAL SAFETY CAR DEPLOYED") else "sc" if m.startswith("SAFETY CAR DEPLOYED")
                 else "red" if r.flag == "RED" else "yellow" if r.flag in ("YELLOW", "DOUBLE YELLOW") else None)
        track_clear = (r.scope == "Track" and r.flag in ("CLEAR", "GREEN"))
        if track_clear or r.flag == "RED":
            for k in list(start):
                if k != begin:
                    out[k].append((start.pop(k), t))
        elif r.flag == "CLEAR" and "yellow" in start:
            out["yellow"].append((start.pop("yellow"), t))
        if begin:
            start.setdefault(begin, t)
    for k, t in start.items():
        out[k].append((t, t + 600))
    return out


def attach_stints(d, stints, pits, visits):
    """Give every lap its tyres. OpenF1 sometimes dates a tyre change a lap early or late.

    Each change is matched to the nearest pit visit within two laps. A visit shows as a pit
    record, a pit-exit lap, or a slow in-lap plus out-lap. A red flag also allows a change.
    A change with none of these is not a stop: both parts are kept as one stint.
    """
    d["compound"], d["age"], d["stint"], d["service"] = None, np.nan, np.nan, False
    typical = d.groupby("lap").lap_time.median()
    moved = dropped = 0
    for driver, x in d.groupby("driver"):
        x = x.set_index("lap")
        slow = x.lap_time - typical.reindex(x.index)
        visit = set(pits[pits.driver_number == driver].lap_number.dropna().astype(int))
        visit |= set(visits[visits.driver_number == driver].lap_number)
        visit |= set((x.index[x.out_lap == True] - 1).astype(int))
        lost = slow.fillna(0) + slow.shift(-1).fillna(0)
        if not visit:
            visit = set(x.index[(lost > 12) & (slow.shift(-1) > 5) & ~x.sc & ~x.red])
        reds = set(x.index[x.red])
        rows = list(stints[stints.driver_number == driver].itertuples())
        if not rows:
            continue
        # [first lap, compound, age on the first lap]
        kept, used = [[1, rows[0].compound, rows[0].tyre_age_at_start + 1]], set()
        for r in rows[1:]:
            k = r.lap_start - 1  # last lap on the old tyres
            near = [v for v in sorted(range(k - 2, k + 3), key=lambda v: (abs(v - k), -v)) if v >= 1 and v not in used]
            hit = next((v for v in near if v in visit), None) or next((v for v in near if v in reds), None)
            if hit is None or hit < kept[-1][0]:
                dropped += 1
                continue
            moved += hit != k
            used.add(hit)
            kept.append([hit + 1, r.compound, r.tyre_age_at_start + 1])
        for i, (first, compound, age) in enumerate(kept):
            last = kept[i + 1][0] - 1 if i + 1 < len(kept) else 10 ** 6
            m = (d.driver == driver) & d.lap.between(first, last)
            d.loc[m, "compound"], d.loc[m, "stint"] = compound, i + 1
            d.loc[m, "age"] = age + d.lap[m] - first
            if i + 1 < len(kept):
                d.loc[m & (d.lap == last), "service"] = bool((x.index > last).any())
    return d, moved, dropped


def from_openf1(raw, cal):
    load = lambda n: pd.DataFrame(json.loads((raw / f"{n}.json").read_text()))
    ses, laps, st, rc, we, dr = (load(n) for n in ("sessions", "laps", "stints", "race_control", "weather", "drivers"))
    for d in (rc, we):
        d["date"] = pd.to_datetime(d.date, format="ISO8601")
    laps["t0"] = pd.to_datetime(laps.date_start, format="ISO8601").map(lambda x: x.timestamp() if pd.notna(x) else np.nan)
    ses["day"] = ses.date_start.str[:10]
    out, counts = [], np.zeros(2, int)
    pit, visits = load("pit"), load("visits")
    for s in ses.itertuples():
        d = laps[laps.session_key == s.session_key]
        if d.empty:
            continue
        near = cal[cal.season == s.year].copy()
        near = near.iloc[(pd.to_datetime(near.date) - pd.Timestamp(s.day)).abs().argsort().iloc[:1]].iloc[0]
        assert abs(pd.Timestamp(near.date) - pd.Timestamp(s.day)).days <= 1, (s.day, near.date)
        d = d[["driver_number", "lap_number", "t0", "lap_duration", "is_pit_out_lap"]].copy()
        d.columns = ["driver", "lap", "t0", "lap_time", "out_lap"]
        d = d.sort_values(["driver", "lap"]).reset_index(drop=True)
        # The start time of lap 1 is sometimes missing: use the other cars, or the pit exit opening.
        first = d.t0[d.lap == 1].median()
        if np.isnan(first):
            r = rc[(rc.session_key == s.session_key) & (rc.message.str.upper() == "GREEN LIGHT - PIT EXIT OPEN")]
            r = r.date.map(lambda v: v.timestamp())
            first = r[r < d.t0[d.lap == 2].min()].max()
        d.loc[(d.lap == 1) & d.t0.isna(), "t0"] = first
        g = d.groupby("driver")
        d["t1"] = g.t0.shift(-1).where(g.lap.shift(-1) == d.lap + 1).fillna(d.t0 + d.lap_time)
        d = d[d.lap <= near.N].reset_index(drop=True)
        iv = intervals(rc[rc.session_key == s.session_key])
        for k, periods in iv.items():
            d[k] = False
            for a, b in periods:
                d[k] |= (d.t0 < b) & (d.t1 > a)
        # A red flag on lap 1 can leave a stint of zero laps. Its compound still counts as used.
        zero = st[(st.session_key == s.session_key) & (st.lap_end < st.lap_start) & (st.lap_start <= 2)]
        early = zero.drop_duplicates("driver_number").set_index("driver_number").compound
        t = st[(st.session_key == s.session_key) & (st.lap_end >= st.lap_start)].sort_values(["driver_number", "stint_number"])
        d, moved, unconfirmed = attach_stints(d, t, pit[pit.session_key == s.session_key],
                                             visits[(visits.season == s.year) & (visits["round"] == near["round"])])
        counts += [moved, unconfirmed]
        d["used_before"] = d.driver.map(early) if any(a < d.t1[d.lap == 1].median() for a, _ in iv["red"]) else None
        w = we[we.session_key == s.session_key].sort_values("date")
        wt = w.date.map(lambda x: x.timestamp()).to_numpy()
        i = np.clip(np.searchsorted(wt, d.t0.fillna(0)) - 1, 0, len(w) - 1)
        d["rain"], d["track_temp"] = w.rainfall.to_numpy()[i].astype(float), w.track_temperature.to_numpy()[i]
        d["team"] = d.driver.map(dr[dr.session_key == s.session_key].set_index("driver_number").team_name)
        d["season"], d["round"], d["date"], d["circuit"], d["N"] = s.year, near["round"], near.date, near.circuit, near.N
        d["source"] = "openf1"
        out.append(d)
    d = pd.concat(out)
    print("OpenF1 tyre changes moved by one or two laps: %d, dropped for lack of evidence: %d" % tuple(counts))
    return d[COLS]


def drop_same_tyre_visits(d):
    """A pit visit is a stop only if the tyres changed.

    Drive-through penalties, laps behind the safety car through the pit lane, and red flags can
    split a stint although the car keeps its tyres. The mark: the next lap has the same compound
    and the tyre age simply goes on. `check_visits.py` compares this rule with measured stop times.
    """
    d = d.sort_values(["season", "round", "driver", "lap"]).reset_index(drop=True)
    car = ["season", "round", "driver"]; nxt = d.groupby(car)[["lap", "compound", "age"]].shift(-1)
    same = d.service & (nxt.lap == d.lap + 1) & (nxt.compound == d.compound) & (nxt.age == d.age + 1)
    d["service"] &= ~same
    d["stint"] = 1. + d.groupby(car).service.transform(lambda v: v.shift(fill_value=False).cumsum())
    print("Pit visits on the same tyres, no longer counted as stops:", int(same.sum()))
    return d


if __name__ == "__main__":
    raw, cal, dest = Path(sys.argv[1]), calendar(sys.argv[2]), sys.argv[3]
    if "--csv2023" in sys.argv:
        d = from_csv(cal, {2023})
    else:
        d = pd.concat([from_csv(cal, set(range(2018, 2023))), from_openf1(raw, cal)], ignore_index=True)
        d = d[[(s, r) not in EXCLUDED for s, r in zip(d.season, d["round"])]]
    d = drop_same_tyre_visits(d)
    d.to_parquet(dest)
    print(d.groupby("season").agg(races=("round", "nunique"), laps=("lap", "size"), stops=("service", "sum")))
