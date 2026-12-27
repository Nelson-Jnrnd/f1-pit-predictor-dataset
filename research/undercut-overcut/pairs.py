"""Find past undercuts and overcuts, and describe each pair of cars with what was known at the time.

A pair is two cars less than MAX_GAP seconds apart when they finish lap L. The first car stops at
the end of lap L+1. The other one stops 1 to MAX_WAIT laps later.
- undercut: the car behind stops first.  - overcut: the car ahead stops first.
Success means the same thing for both: the car behind is ahead once the second car has finished its out-lap.
"""
import sys
from multiprocessing import Pool
import numpy as np, pandas as pd

MAX_GAP, MAX_WAIT = 8.0, 5
DRY = {"SOFT": 0, "MEDIUM": 1, "HARD": 2}
PIT_DEFAULT = 22.0


def grids(race):
    """One table per quantity: laps in rows, drivers in columns."""
    race = race.assign(neutral=race.sc | race.vsc | race.red, comp=race.compound.map(DRY))
    g = {k: race.pivot(index="lap", columns="driver", values=k).sort_index()
         for k in ("t1", "comp", "age", "stint", "service", "neutral", "rain")}
    laps = range(1, int(race.lap.max()) + 1)
    g = {k: v.reindex(laps) for k, v in g.items()}
    g["time"] = g["t1"].diff()                       # line to line, so it exists even where lap_time is missing
    g["service"] = g["service"].fillna(False).astype(bool)
    after_stop = g["service"].shift(1, fill_value=False)
    g["neutral_lap"] = (g["neutral"] == True).any(axis=1)
    ok = ~(g["service"] | after_stop) & ~g["neutral_lap"].to_numpy()[:, None]
    ok.iloc[0] = False
    g["clean"] = g["time"].where(ok)
    return g


def pit_losses(g):
    """Seconds lost by each green stop: in-lap plus out-lap, against the driver's laps just before."""
    out = []
    for car in g["t1"].columns:
        for lap in g["service"].index[g["service"][car]]:
            if lap + 1 not in g["time"].index or g["neutral_lap"].loc[lap:lap + 1].any():
                continue
            ref = g["clean"][car].loc[max(1, lap - 4):lap - 1].median()
            lost = g["time"][car].loc[lap:lap + 1].sum(min_count=2) - 2 * ref
            if 8 < lost < 45:
                fresh = ref - g["clean"][car].get(lap + 2, np.nan)   # pace gained on the first full lap on new tyres
                out.append((lap + 1, car, lost, fresh))              # the loss is known once the out-lap is finished
    return pd.DataFrame(out, columns=["known", "driver", "lost", "fresh"])


def car_states(g, lap, losses, prior):
    """What is known about every car at the end of `lap`, from laps up to `lap` only."""
    t = g["t1"].loc[lap].dropna()
    known = losses[losses.known <= lap]
    pit = (known.lost.sum() + 3 * prior) / (len(known) + 3)
    fresh = losses.fresh[losses.known < lap].dropna()   # the first full lap after the out-lap must be over too
    clean = g["clean"].loc[:lap, t.index]
    pace = clean.iloc[-4:].median()
    here = clean.where(g["stint"].loc[:lap, t.index] == g["stint"].loc[lap, t.index])
    s = pd.DataFrame(dict(t=t, pace=pace, comp=g["comp"].loc[lap], age=g["age"].loc[lap],
                          stops=g["stint"].loc[lap] - 1)).loc[t.index]
    # Recent pace against the best laps of the stint: how much the tyres have faded.
    s["fade"] = (pace - here.quantile(.2)).where(here.count() >= 5)
    ordered = np.sort(t.to_numpy())
    # Where the car would leave the pits, and its room ahead now: distance to the next car up the road.
    back = np.searchsorted(ordered, s.t + pit, side="right") - 1
    s["traffic"] = np.where(ordered[back] > s.t, np.minimum(s.t + pit - ordered[back], 20), 20)
    place = np.searchsorted(ordered, s.t, side="left"); s["place"] = place
    s["room"] = np.where(place > 0, np.minimum(s.t - ordered[np.maximum(place - 1, 0)], 20), 20)
    return s, dict(pit_loss=pit, stops_seen=len(known), lap=lap, fresh_gain=fresh.median() if len(fresh) >= 3 else np.nan,
                   rain=float(g["rain"].loc[lap].max()))


def pair(states, common, behind, ahead):
    b, a = states.loc[behind], states.loc[ahead]
    row = dict(common, gap=b.t - a.t, pace_diff=b.pace - a.pace, between=b.place - a.place - 1)
    for k in ("comp", "age", "stops", "fade", "traffic", "room"):
        row[k + "_b"], row[k + "_a"] = b[k], a[k]
    return row


def race_events(race, prior):
    """All pairs in one race that ended with an undercut or an overcut, with their outcome."""
    g = grids(race); t = g["t1"]; losses = pit_losses(g); out = []
    stops = {c: list(g["service"].index[g["service"][c]]) for c in t.columns}
    for first in t.columns:
        for s in stops[first]:
            lap = s - 1
            if lap < 2 or lap not in t.index or np.isnan(t.at[lap, first]):
                continue
            near = t.loc[lap].drop(first)
            states, common = car_states(g, lap, losses, prior)
            for second in near.index[(near - t.at[lap, first]).abs() < MAX_GAP]:
                gap = t.at[lap, second] - t.at[lap, first]
                nxt = next((x for x in stops[second] if x >= s), None)
                if gap == 0 or nxt is None or not 1 <= nxt - s <= MAX_WAIT:
                    continue
                kind = "undercut" if gap < 0 else "overcut"
                behind, ahead = (first, second) if gap < 0 else (second, first)
                row = pair(states, common, behind, ahead)
                end = nxt + 1
                again = any(s < x <= end for x in stops[first])
                after = t.at[end, behind] - t.at[end, ahead] if end in t.index else np.nan
                later = t.at[end + 2, behind] - t.at[end + 2, ahead] if end + 2 in t.index else np.nan
                fitted = [g["comp"].at[x + 1, c] if x + 1 in t.index else np.nan for x, c in ((s, first), (nxt, second))]
                row.update(kind=kind, behind=behind, ahead=ahead, wait=nxt - s, after=after, later=later, again=again,
                           dry=not np.isnan([row["comp_b"], row["comp_a"], *fitted]).any(),
                           green_before=not g["neutral_lap"].loc[max(1, lap - 1):lap].any(),
                           green=not g["neutral_lap"].loc[max(1, lap - 1):end].any())
                out.append(row)
    return pd.DataFrame(out), losses


def priors(d):
    """Usual time lost at each circuit, from earlier races there only."""
    table, seen, rows = {}, {}, []
    for (season, rnd), race in d.groupby(["season", "round"]):
        circuit = race.circuit.iloc[0]
        everything = [x for v in seen.values() for x in v]
        table[season, rnd] = np.median(seen[circuit]) if len(seen.get(circuit, [])) >= 5 else (
            np.median(everything) if everything else PIT_DEFAULT)
        lost = pit_losses(grids(race)).lost.tolist()
        seen.setdefault(circuit, []).extend(lost)
        rows.append((season, rnd, circuit, len(lost), np.median(lost) if lost else np.nan))
    return table, pd.DataFrame(rows, columns=["season", "round", "circuit", "n", "median"])


def load(path):
    d = pd.read_parquet(path)
    assert d.season.max() < 2026, "2026 is reserved for the final test of the stop model"
    return d


def one_race(job):
    (season, rnd), race, prior = job
    e, _ = race_events(race, prior)
    team = race.groupby("driver").team.first()
    return e if e.empty else e.assign(season=season, round=rnd, circuit=race.circuit.iloc[0],
                                      teammates=e.behind.map(team).to_numpy() == e.ahead.map(team).to_numpy())


if __name__ == "__main__":
    d = load(sys.argv[1]); table, _ = priors(d)
    with Pool() as pool:
        e = pd.concat(pool.map(one_race, [(k, r, table[k]) for k, r in d.groupby(["season", "round"])]), ignore_index=True)
    e.to_parquet(sys.argv[2]); print(e.groupby(["season", "kind"]).size().unstack())
