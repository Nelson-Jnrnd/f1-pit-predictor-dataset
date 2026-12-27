"""Write the data the page reads: one record per race, one file per season, plus the reliability table.

Usage: export.py FORECASTS.parquet laps.parquet calibration.json OUT_DIR
"""
import csv, json, shutil, sys
from pathlib import Path
import pandas as pd
from calibrate import doubtful_stops

HERE = Path(__file__).resolve().parent
CODES = {1: "VER", 2: "SAR", 3: "RIC", 4: "NOR", 5: "BOR", 6: "HAD", 7: "DOO", 10: "GAS", 11: "PER", 12: "ANT", 14: "ALO", 16: "LEC",
         18: "STR", 20: "MAG", 22: "TSU", 23: "ALB", 24: "ZHO", 27: "HUL", 30: "LAW", 31: "OCO", 38: "BEA", 43: "COL", 44: "HAM",
         50: "BEA", 55: "SAI", 61: "DOO", 63: "RUS", 77: "BOT", 81: "PIA", 87: "BEA"}
FIELDS = ["lap", "position", "p3", "p8", "none", "compound", "age", "stops", "must_change", "track", "next_stop"]


def race(g, name, doubtful):
    """Rows in lap order for each driver. Chances are in tenths of a percent, as whole numbers."""
    g = g.sort_values(["driver", "lap"]); d = pd.DataFrame(index=g.index)
    d["lap"], d["position"] = g.lap, g.position.astype(int)
    for k in ("p3", "p8", "none"): d[k] = (g[k] * 1000).round().astype(int)
    d["compound"], d["age"], d["stops"], d["must_change"] = (g[k].astype(int) for k in ("compound", "age", "stops", "must_change"))
    d["track"] = (g.red > 0) * 3 + ((g.red == 0) & (g.sc > 0)) * 2 + ((g.red == 0) & (g.sc == 0) & (g.vsc > 0)) * 1
    d["next_stop"] = (g.lap + 1 + g.y).where(g.y >= 0, 0)
    cars = {str(n): dict(code=CODES[n], team=x.team.iloc[-1], rows=d.loc[x.index, FIELDS].astype(int).to_numpy().tolist()) for n, x in g.groupby("driver")}
    return dict(round=int(g["round"].iloc[0]), name=name, date=str(g.date.iloc[0])[:10], laps=int(g.N.iloc[0]), doubtful=doubtful, fields=FIELDS, cars=cars)


if __name__ == "__main__":
    f = pd.read_parquet(sys.argv[1]); out = Path(sys.argv[4]); out.mkdir(parents=True, exist_ok=True)
    names = {(int(r[0]), int(r[1])): r[3] for r in csv.reader(open(HERE.parent / "beat-baseline" / "calendar.csv", encoding="utf-8"), delimiter=";") if r[0].isdigit()}
    bad = doubtful_stops(pd.read_parquet(sys.argv[2])).set_index(["season", "round"]).doubtful
    for season in (2024, 2025):
        races = [race(g, names[season, r], int(bad[season, r])) for r, g in f[f.season == season].groupby("round")]
        lines = ",\n".join(json.dumps(r, ensure_ascii=False, separators=(",", ":")) for r in races)
        (out / f"races-{season}.json").write_text(f"[\n{lines}\n]\n", encoding="utf-8")
    shutil.copy(sys.argv[3], out / "calibration.json"); shutil.copy(HERE / "index.html", out / "index.html")
