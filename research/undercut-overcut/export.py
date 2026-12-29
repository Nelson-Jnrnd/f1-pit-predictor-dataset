"""Write the estimates the race page reads. Usage: export.py events.parquet laps.parquet OUT_DIR

One file per season, one record per race. Chances are in thousandths, seconds in tenths.
A pair that cannot be estimated has no row.
"""
import json, sys
from multiprocessing import Pool
from pathlib import Path
import numpy as np, pandas as pd
from estimate import Estimate, add_inputs, add_left, attempts, estimable
from pairs import MAX_GAP, MAX_WAIT, car_states, grids, load, pair, pit_losses, priors

HERE = Path(__file__).resolve().parent
FIELDS = ["lap", "behind", "ahead", "undercut", "overcut", "undercut_gain", "undercut_low", "undercut_high",
          "overcut_gain", "overcut_low", "overcut_high"]


def all_pairs(job):
    (season, rnd), race, prior = job
    g = grids(race); losses = pit_losses(g); rows = []
    team = race.groupby("driver").team.first(); n = int(race.N.iloc[0])
    for lap in g["t1"].index[1:]:
        if g["neutral_lap"].loc[lap - 1:lap].any():
            continue
        states, common = car_states(g, lap, losses, prior)
        on_track = states[~g["service"].loc[lap, states.index]]     # a car entering the pits now has already chosen
        for ahead, a in on_track.t.items():
            for behind in on_track.index[(on_track.t > a) & (on_track.t - a < MAX_GAP)]:
                rows.append(dict(pair(states, common, behind, ahead), behind=behind, ahead=ahead, teammates=team[behind] == team[ahead]))
    e = pd.DataFrame(rows).assign(season=season, round=rnd, green_before=True, left=lambda x: n - x.lap)
    e = add_inputs(e)
    # Shown on the page only: slick-to-slick stops of the whole race. A stop from wet to slick tyres looks too cheap.
    slick = [lost for known, car, lost in zip(losses.known, losses.driver, losses.lost)
             if g["comp"][car].loc[known - 1:known].notna().all()]
    return rnd, e[estimable(e)], np.median(slick) if len(slick) >= 5 else None


def familiar(e, past):
    """Leave out pairs unlike any real attempt, such as a damaged car. The model would only guess there."""
    ok = pd.Series(True, index=e.index)
    for k in ("pace_diff", "fade_a", "fade_b", "age_a", "age_b"):
        low, high = past[k].quantile([.005, .995])
        ok &= e[k].isna() | e[k].between(low, high)
    return e[ok]


if __name__ == "__main__":
    laps, out = load(sys.argv[2]), Path(sys.argv[3]); out.mkdir(parents=True, exist_ok=True)
    past = attempts(add_left(pd.read_parquet(sys.argv[1]), laps)); prior, _ = priors(laps)
    trust = {"wait": MAX_WAIT, "max_gap": MAX_GAP, "seasons": {}}
    for season in (2024, 2025):
        models = {k: Estimate(k).fit(past[past.season < season]) for k in ("undercut", "overcut")}
        with Pool() as pool:
            races = pool.map(all_pairs, [(k, r, prior[k]) for k, r in laps[laps.season == season].groupby(["season", "round"])])
        lines = []
        for rnd, e, pit in races:
            e = familiar(e, past[past.season < season])
            t = e[["lap", "behind", "ahead"]].copy()
            for k, m in models.items():
                t[k] = (m.chance(e) * 1000).round() if len(e) else []
                gains = (m.gain(e) * 10).round() if len(e) else np.empty((0, 3))
                for i, name in enumerate(("low", "gain", "high")):
                    t[f"{k}_{name}"] = gains[:, i]
            rows = t.sort_values(["lap", "ahead", "behind"])[FIELDS].astype(int).to_numpy().tolist()
            lines.append(json.dumps(dict(round=int(rnd), pit_loss=None if pit is None else round(pit * 10), fields=FIELDS, rows=rows), separators=(",", ":")))
        (out / f"undercut-{season}.json").write_text("[\n" + ",\n".join(lines) + "\n]\n")
        trust["seasons"][season] = json.loads((HERE / f"results-{season}.json").read_text())
        print(season, len(races), "races", sum(len(e) for _, e, _ in races), "pairs")
    (out / "undercut-fiabilite.json").write_text(json.dumps(trust, indent=1) + "\n")
