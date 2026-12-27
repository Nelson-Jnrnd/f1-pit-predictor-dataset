"""Write when each car crossed the line at the end of each lap, so the page can show gaps in seconds.

Usage: gaps.py laps.parquet OUT_DIR
Times are tenths of a second since the first car started lap 1. A missing lap is null.
"""
import json, sys
from pathlib import Path
import pandas as pd

laps = pd.read_parquet(sys.argv[1]); out = Path(sys.argv[2])
for season in (2024, 2025):
    races = []
    for number, g in laps[laps.season == season].groupby("round"):
        start = g.t0[g.lap == 1].min(); cars = {}
        for driver, x in g.groupby("driver"):
            t = ((x.set_index("lap").t1 - start) * 10).round().reindex(range(1, int(x.lap.max()) + 1))
            cars[str(driver)] = [None if pd.isna(v) else int(v) for v in t]
        races.append(dict(round=int(number), cars=cars))
    lines = ",\n".join(json.dumps(r, separators=(",", ":")) for r in races)
    (out / f"gaps-{season}.json").write_text(f"[\n{lines}\n]\n", encoding="utf-8")
