"""Checks on the forecasts and on the exported page data. Usage: test_forecasts.py FORECASTS.parquet OUT_DIR FORECASTS_2026.parquet"""
import json, sys
import numpy as np, pandas as pd

f = pd.read_parquet(sys.argv[1])
assert set(f.season) == {2021, 2022, 2023, 2024, 2025}, "the cuts and reliability work must not include 2026"
f = pd.concat([f, pd.read_parquet(sys.argv[3])[f.columns]], ignore_index=True)
assert f[["p3", "p8", "none"]].apply(lambda c: c.between(0, 1).all()).all()
assert (f.p3 <= f.p8 + 1e-9).all() and (f.p8 + f.none <= 1 + 1e-9).all()
assert not f.duplicated(["season", "round", "driver", "lap"]).any()
n = 0
for season in (2024, 2025, 2026):
    g = f[f.season == season].set_index(["round", "driver", "lap"]).sort_index()
    for r in json.load(open(f"{sys.argv[2]}/races-{season}.json", encoding="utf-8")):
        assert r["fields"][:4] == ["lap", "position", "p3", "p8"] and r["fields"][-1] == "next_stop"
        for car, c in r["cars"].items():
            a = np.array(c["rows"]); x = g.loc[(r["round"], int(car))]
            assert (a[:, 0] == x.index).all() and (abs(a[:, 2] / 1000 - x.p3) < 6e-4).all() and (abs(a[:, 3] / 1000 - x.p8) < 6e-4).all()
            assert (np.where(a[:, -1] > 0, a[:, -1] - a[:, 0] - 1, -1) == np.where(x.y >= 0, x.y, -1)).all(); n += len(a)
assert n == f.season.isin((2024, 2025, 2026)).sum()
print("ok:", len(f), "forecasts,", n, "rows on the page")
