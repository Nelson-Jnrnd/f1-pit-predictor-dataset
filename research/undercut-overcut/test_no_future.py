"""The inputs of a pair must not change when every later lap is removed. Usage: test_no_future.py laps.parquet"""
import sys
import numpy as np, pandas as pd
from pairs import car_states, grids, load, pit_losses

d = load(sys.argv[1]); d = d[d.season >= 2022]
rng = np.random.default_rng(1); keys = sorted(set(zip(d.season, d["round"]))); checked = 0
for k in rng.choice(len(keys), 12, replace=False):
    race = d[(d.season == keys[k][0]) & (d["round"] == keys[k][1])]
    full = grids(race); every = pit_losses(full)
    for lap in rng.integers(5, race.lap.max() - 2, 6):
        cut = grids(race[race.lap <= lap])
        a, ca = car_states(full, lap, every, 22.); b, cb = car_states(cut, lap, pit_losses(cut), 22.)
        pd.testing.assert_frame_equal(a, b, check_dtype=False)
        assert all(np.isclose(ca[x], cb[x], equal_nan=True) for x in ca), (keys[k], lap, ca, cb)
        checked += len(a)
print("unchanged:", checked, "car states")
