"""Write when each car crossed the line at the end of each lap, so the page can show gaps in seconds.

Usage: gaps.py OUT_DIR laps.parquet [laps-2026.parquet]
Times are tenths of a second since the first car started lap 1. A missing lap is null.
"""
import json, sys
from pathlib import Path
import pandas as pd

out = Path(sys.argv[1]); laps = pd.concat([pd.read_parquet(p) for p in sys.argv[2:]])
for season in sorted(s for s in laps.season.unique() if s >= 2024):
    races = []
    for number, g in laps[laps.season == season].groupby("round"):
        start = g.t0[g.lap == 1].min(); cars = {}
        for driver, x in g.groupby("driver"):
            t = ((x.set_index("lap").t1 - start) * 10).round().reindex(range(1, int(x.lap.max()) + 1))
            cars[str(driver)] = [None if pd.isna(v) else int(v) for v in t]
        races.append(dict(round=int(number), cars=cars))
    lines = ",\n".join(json.dumps(r, separators=(",", ":")) for r in races)
    (out / f"gaps-{season}.json").write_text(f"[\n{lines}\n]\n", encoding="utf-8")
