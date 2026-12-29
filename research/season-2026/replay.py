"""Replay 2026 lap by lap with the frozen models. PLAN.md says what is measured and was written first.

Usage: replay.py laps.parquet MODELS_DIR RAW OUT_DIR [SEASON checkpoints.parquet]
checkpoints.parquet is the training table, needed for 2026 to check the freeze.
SEASON is 2026. Another value is a rehearsal of the code: its scores mean nothing and stay in OUT_DIR.
laps.parquet is the corrected 2018-2025 table: it only feeds the circuit history.
"""
import json, sys, urllib.request
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
HERE = Path(__file__).resolve().parent; BASE = HERE.parent / "beat-baseline"
sys.path[:0] = [str(BASE), str(HERE.parent / "stop-probabilities")]
import joblib, numpy as np, pandas as pd
import build, features as F, fetch, models as M, relabel, score as S, test_no_future
from calibrate import IMMINENT, PROBABLE, level, table
from final import BLEND
from freeze import CODE, sha

SEASON = int(sys.argv[5]) if len(sys.argv) > 5 else 2026
MIN_SHARE = .9  # a race is left out if OpenF1 lacks more than a tenth of the laps in the official result


def calendar(raw):
    """Official rounds and distances. A race cut short by two laps or more keeps its latest full distance."""
    path = raw / "results.json"
    if not path.exists():
        rows, offset = [], 0
        while True:
            with urllib.request.urlopen(f"https://api.jolpi.ca/ergast/f1/{SEASON}/results.json?limit=100&offset={offset}", timeout=60) as r: d = json.load(r)["MRData"]
            rows += [dict(round=int(x["round"]), date=x["date"], name=x["raceName"], circuit=x["Circuit"]["circuitId"], driver=int(c["number"]), laps=int(c["laps"]))
                     for x in d["RaceTable"]["Races"] for c in x["Results"]]
            offset += 100
            if offset >= int(d["total"]): break
        path.write_text(json.dumps(rows))
    r = pd.DataFrame(json.loads(path.read_text()))
    c = r.groupby("round").agg(date=("date", "first"), name=("name", "first"), circuit=("circuit", "first"), laps=("laps", "max")).reset_index()
    past = build.calendar(BASE / "calendar.csv"); past = past[past.season < SEASON].sort_values("date").groupby("circuit").N.last()
    before = c.circuit.map(past); c["N"] = np.where(before - c.laps >= 2, before, c.laps).astype(int); c["season"] = SEASON
    return c, r


if __name__ == "__main__":
    old, models, raw, out = sys.argv[1], sys.argv[2], Path(sys.argv[3]), Path(sys.argv[4]); out.mkdir(parents=True, exist_ok=True)
    if SEASON == 2026:  # refuse to run if the models, the data or the code moved after the freeze
        frozen = json.loads((HERE / "frozen.json").read_text())
        assert frozen["data"] == sha(sys.argv[6]) and frozen["models"] == {n: sha(f"{models}/{n}.joblib") for n in frozen["models"]}
        assert frozen["code"] == {p.name: sha(p) for p in CODE}
    if not (raw / "drivers.json").exists(): fetch.main(raw, (SEASON,))
    cal, official = calendar(raw)
    laps = build.drop_same_tyre_visits(build.from_openf1(raw, cal))
    have = laps[laps.compound.notna()].groupby("round").size(); want = official.groupby("round").laps.sum()
    cal["share"] = (have.reindex(want.index).fillna(0) / want).reindex(cal["round"]).to_numpy(); print(cal.to_string())
    laps = laps[laps["round"].isin(cal["round"][cal.share >= MIN_SHARE])]; laps.to_parquet(out / f"laps-{SEASON}.parquet")
    past = pd.read_parquet(old); past = past[past.season < SEASON]
    races = [g for _, g in pd.concat([past, laps], ignore_index=True).groupby(["season", "round"])]
    new = [g for g in races if g.season.iloc[0] == SEASON]
    with ProcessPoolExecutor(4) as pool: parts = list(pool.map(F.race_features, new))
    f = F.add_history(pd.concat(parts, ignore_index=True), pd.DataFrame([F.race_summary(r) for r in races])); f.to_parquet(out / f"checkpoints-{SEASON}.parquet")
    # rebuild each race cut at random instants: the inputs must not move
    checks = [test_no_future.check(laps, SEASON, r) for r in sorted(laps["round"].unique())]
    moved = {}; [moved.update({k: moved.get(k, 0) + v}) for _, b in checks for k, v in b.items()]
    m = {n: joblib.load(f"{models}/{n}.joblib") for n in (*BLEND, "B0")}; h = {n: x.hazard(f) for n, x in m.items()}; q = m["B0"].q
    s = {}
    for n, z in {"B0": h["B0"], "H1": h["H1"], "blend": M.blend([h[k] for k in BLEND])}.items():
        pmf = M.to_pmf(f, z, q); ll, p3 = S.score(f, pmf)
        s[n] = pd.DataFrame(dict(loss=ll, p3=p3, p8=[p[:min(8, len(p) - 1)].sum() for p in pmf], none=[p[-1] for p in pmf]))
    b = s["blend"]; d = f.assign(p3=b.p3, p8=b.p8, none=b.none, loss=b.loss, loss_H1=s["H1"].loss, loss_B0=s["B0"].loss); d.to_parquet(out / f"forecasts-{SEASON}.parquet")
    neutral = d[["sc", "vsc", "red"]].max(axis=1) > 0
    res = dict(races=cal.assign(used=cal.share >= MIN_SHARE).drop(columns="season").to_dict("records"), laps=len(f), rows_rechecked=sum(n for n, _ in checks), inputs_that_moved=moved,
               models={n: relabel.measures(f, v) for n, v in s.items()}, gain={r: S.race_interval(f, (s[r].loss - b.loss).to_numpy()) for r in ("B0", "H1")},
               levels=dict(imminent=level(d, d.p3 >= IMMINENT, 3), probable=level(d, d.p8 >= PROBABLE, 8)),
               reliability={f"within_{w}": table(d.assign(p=d[f"p{w}"], t=d.y.between(0, w - 1)), w) for w in (3, 8)},
               track=[dict(neutralised=bool(k), laps=len(g), announced3=float(g.p3.mean()), seen3=float(g.y.between(0, 2).mean()), announced8=float(g.p8.mean()), seen8=float(g.y.between(0, 7).mean())) for k, g in d.groupby(neutral)],
               by_race=d.groupby(["round", "circuit"])[["loss_B0", "loss_H1", "loss"]].mean().reset_index().to_dict("records"))
    json.dump(res, open((HERE if SEASON == 2026 else out) / "results.json", "w"), indent=1, default=float)
    print(pd.DataFrame(res["models"]).T.round(4).to_string()); print(res["gain"], res["levels"], res["track"], "moved:", moved, sep="\n")
    for w in (3, 8): print(pd.DataFrame(res["reliability"][f"within_{w}"]).round(3).to_string())
    print(pd.DataFrame(res["by_race"]).round(3).to_string())
