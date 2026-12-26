"""Cut a race at a random instant and rebuild the inputs: the last row of each car must not change.

Usage: test_no_future.py laps.parquet [RAW_DIR]
"""
import sys
import numpy as np, pandas as pd
import features as F

SKIP = {"y", "y_red"}


def check(laps, season, rnd, cuts=12):
    x = laps[(laps.season == season) & (laps["round"] == rnd)]
    full = F.race_features(x).drop(columns=["_behind", *SKIP])
    rng = np.random.default_rng(season * 100 + rnd); bad = {}; rows = 0
    for i in rng.choice(len(full), cuts, replace=False):
        r = full.iloc[i]
        cut = x[x.t1 <= r["T"]].copy()
        # The marker of a lap in progress keeps the car from looking like the race winner.
        extra = x[(x.t0 <= r["T"]) & (x.t1 > r["T"])].copy()
        extra[["service"]] = False; extra[["lap_time", "age"]] = np.nan; extra["compound"] = None
        extra["t1"] = r["T"] + 1e4
        # Laps in progress keep their status flags: they only tell whether a status still holds at T.
        # `status_check` below compares that reading with the race-control clock.
        part = F.race_features(pd.concat([cut, extra]))
        part = part[(part.driver == r.driver) & (part.lap == r.lap)]
        if part.empty: continue
        rows += 1
        for c in full.columns:
            a, b = r[c], part.iloc[0].get(c)
            if isinstance(a, (float, np.floating)) and not (np.isclose(a, b, equal_nan=True)): bad[c] = bad.get(c, 0) + 1
            elif isinstance(a, str) and a != b: bad[c] = bad.get(c, 0) + 1
    return rows, bad


def status_check(laps, raw):
    """Safety-car flags against race-control timestamps, for the OpenF1 seasons."""
    import build as B
    from pathlib import Path
    raw = Path(raw); rc = pd.read_json(raw / "race_control.json"); rc["date"] = pd.to_datetime(rc.date, format="ISO8601")
    day = rc.groupby("session_key").date.max().dt.strftime("%Y-%m-%d")
    n = wrong = early = 0
    for (_, _, d), x in laps[laps.source == "openf1"].groupby(["season", "round", "date"]):
        keys = day.index[(pd.to_datetime(day) - pd.Timestamp(d)).abs() <= pd.Timedelta(days=1)]
        iv = B.intervals(rc[rc.session_key == keys[0]]); st = F.true_status(x)
        for k in ("sc", "vsc", "red"):
            truth = np.zeros(len(x), bool); before = np.zeros(len(x), bool)
            for a, b in iv[k]:
                truth |= (x.t1 >= a) & (x.t1 < b); before |= (x.t0 <= b) & (x.t1 >= a)
            f = st[k + "_now"].to_numpy(); n += len(x); wrong += int((f != truth).sum()); early += int((f & ~before).sum())
    return n, wrong, early


if __name__ == "__main__":
    laps = pd.read_parquet(sys.argv[1]); total, bad = 0, {}
    for s, r in [(2019, 5), (2020, 9), (2021, 7), (2022, 10), (2022, 15), (2023, 13), (2024, 9), (2024, 21)]:
        n, b = check(laps, s, r); total += n
        for k, v in b.items(): bad[k] = bad.get(k, 0) + v
    print(total, "rows checked, differences:", bad or "none")
    if len(sys.argv) > 2:
        print("status flags checked %d, different from race control %d, raised before the message %d" % status_check(laps, sys.argv[2]))
